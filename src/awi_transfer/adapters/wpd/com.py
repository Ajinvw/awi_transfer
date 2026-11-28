"""Thin comtypes bridge to Windows Portable Devices.

Several WPD signatures are described imprecisely by the type library (arrays,
in/out parameters), so those are invoked through the raw vtable methods with
explicit ctypes buffers. Strings returned by COM are freed with CoTaskMemFree.
"""

from __future__ import annotations

import ctypes
import threading
from datetime import datetime, timedelta
from typing import Any

import comtypes
import comtypes.client

from . import constants as c

comtypes.client.GetModule("portabledeviceapi.dll")
comtypes.client.GetModule("portabledevicetypes.dll")

from comtypes.gen import PortableDeviceApiLib as api  # noqa: E402
from comtypes.gen import PortableDeviceTypesLib as types  # noqa: E402

_thread = threading.local()
_ole32 = ctypes.OleDLL("ole32")
_ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
_ole32.CoTaskMemFree.restype = None
_ole32.PropVariantClear.argtypes = [ctypes.c_void_p]

ComFailure = (comtypes.COMError, OSError)


def ensure_com() -> None:
    """Initialise COM once on the calling thread."""
    if getattr(_thread, "ready", False):
        return
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except OSError:
        pass  # already initialised with another apartment model (e.g. the GUI thread)
    _thread.ready = True


def hresult_of(exc: BaseException) -> int:
    value = getattr(exc, "hresult", None)
    if value is None:
        value = getattr(exc, "winerror", None) or 0
    return value & 0xFFFFFFFF


def _argument_type(interface: Any, method: str, index: int) -> Any:
    """The exact ctypes type comtypes expects for a method argument."""
    for entry in interface._methods_:
        if entry[1] == method:
            return entry[2][index]
    raise AttributeError(method)


# The two type libraries each declare their own (identical) PROPERTYKEY structure.
_ValuesKey = _argument_type(types.IPortableDeviceValues, "SetStringValue", 0)._type_
_ResourceKey = _argument_type(api.IPortableDeviceResources, "GetStream", 1)._type_


def key(definition: tuple[str, int], structure: Any = _ValuesKey) -> Any:
    value = structure()
    value.fmtid = comtypes.GUID(definition[0])
    value.pid = definition[1]
    return value


def create(clsid: Any, interface: Any) -> Any:
    ensure_com()
    return comtypes.client.CreateObject(clsid, clsctx=comtypes.CLSCTX_INPROC_SERVER, interface=interface)


def _take_string(pointer: int | None) -> str:
    if not pointer:
        return ""
    try:
        return ctypes.wstring_at(pointer)
    finally:
        _ole32.CoTaskMemFree(pointer)


# -- device manager -------------------------------------------------------
class DeviceManager:
    def __init__(self) -> None:
        self._manager = create(api.PortableDeviceManager, api.IPortableDeviceManager)

    def device_ids(self) -> list[str]:
        self._manager.RefreshDeviceList()
        call = self._manager._IPortableDeviceManager__com_GetDevices
        count = ctypes.c_ulong(0)
        call(None, ctypes.byref(count))
        if not count.value:
            return []
        array = (ctypes.c_void_p * count.value)()
        call(ctypes.cast(array, ctypes.POINTER(ctypes.c_wchar_p)), ctypes.byref(count))
        return [_take_string(array[i]) for i in range(count.value)]

    def _text(self, method: str, device_id: str) -> str:
        call = getattr(self._manager, f"_IPortableDeviceManager__com_{method}")
        length = ctypes.c_ulong(0)
        try:
            call(device_id, None, ctypes.byref(length))
            if not length.value:
                return ""
            buffer = (ctypes.c_ushort * length.value)()
            call(device_id, buffer, ctypes.byref(length))
        except ComFailure:
            return ""
        return ctypes.wstring_at(ctypes.addressof(buffer))

    def friendly_name(self, device_id: str) -> str:
        return self._text("GetDeviceFriendlyName", device_id)

    def manufacturer(self, device_id: str) -> str:
        return self._text("GetDeviceManufacturer", device_id)

    def description(self, device_id: str) -> str:
        return self._text("GetDeviceDescription", device_id)


# -- property values ------------------------------------------------------
class Values:
    """Typed, forgiving access to IPortableDeviceValues. Missing values are None."""

    def __init__(self, pointer: Any) -> None:
        self.pointer = pointer
        # Each type library declares its own IPortableDeviceValues and PROPERTYKEY. Objects created
        # by us and objects returned by a device differ, so ask the pointer which ones it expects.
        self.interface = type(pointer).__com_interface__
        self._key_type = _argument_type(self.interface, "GetStringValue", 0)._type_

    def _key(self, definition: tuple[str, int]) -> Any:
        return ctypes.byref(key(definition, self._key_type))

    def _call(self, method: str) -> Any:
        """The raw vtable method, whichever interface class declared it."""
        return getattr(self.pointer, f"_IPortableDeviceValues__com_{method}")

    def string(self, definition: tuple[str, int]) -> str | None:
        out = ctypes.c_void_p()
        try:
            self._call("GetStringValue")(
                self._key(definition), ctypes.cast(ctypes.byref(out), ctypes.POINTER(ctypes.c_wchar_p))
            )
        except ComFailure:
            return None
        return _take_string(out.value)

    def unsigned(self, definition: tuple[str, int]) -> int | None:
        try:
            return self.pointer.GetUnsignedIntegerValue(self._key(definition))
        except ComFailure:
            return None

    def large(self, definition: tuple[str, int]) -> int | None:
        try:
            return self.pointer.GetUnsignedLargeIntegerValue(self._key(definition))
        except ComFailure:
            return None

    def guid(self, definition: tuple[str, int]) -> str | None:
        try:
            return str(self.pointer.GetGuidValue(self._key(definition))).upper()
        except ComFailure:
            return None

    def timestamp(self, definition: tuple[str, int]) -> float | None:
        buffer = (ctypes.c_ubyte * 32)()  # larger than any PROPVARIANT
        pointer_type = _argument_type(self.interface, "GetValue", 1)
        try:
            self._call("GetValue")(self._key(definition), ctypes.cast(buffer, pointer_type))
        except ComFailure:
            return None
        address = ctypes.addressof(buffer)
        kind = ctypes.c_ushort.from_address(address).value
        try:
            if kind == 7:  # VT_DATE: days since 1899-12-30, device local time
                days = ctypes.c_double.from_address(address + 8).value
                return (datetime(1899, 12, 30) + timedelta(days=days)).timestamp() if days > 0 else None
            if kind == 31:  # VT_LPWSTR "YYYY/MM/DD:HH:MM:SS.mmm"
                text = ctypes.wstring_at(ctypes.c_void_p.from_address(address + 8).value or 0)
                return datetime.strptime(text[:19], "%Y/%m/%d:%H:%M:%S").timestamp()
            return None
        except (ValueError, OverflowError, OSError):
            return None
        finally:
            _ole32.PropVariantClear(address)


def client_info() -> Any:
    values = create(types.PortableDeviceValues, types.IPortableDeviceValues)
    values.SetStringValue(ctypes.byref(key(c.CLIENT_NAME)), "AWI Transfer")
    values.SetUnsignedIntegerValue(ctypes.byref(key(c.CLIENT_MAJOR_VERSION)), 0)
    values.SetUnsignedIntegerValue(ctypes.byref(key(c.CLIENT_MINOR_VERSION)), 1)
    values.SetUnsignedIntegerValue(ctypes.byref(key(c.CLIENT_REVISION)), 0)
    values.SetUnsignedIntegerValue(ctypes.byref(key(c.CLIENT_SECURITY_QUALITY_OF_SERVICE)), c.SECURITY_IMPERSONATION)
    # Ask Windows for read access only: the source device must never be modified.
    values.SetUnsignedIntegerValue(ctypes.byref(key(c.CLIENT_DESIRED_ACCESS)), c.GENERIC_READ)
    return values


OBJECT_KEYS = (
    c.OBJECT_PARENT_ID, c.OBJECT_NAME, c.OBJECT_ORIGINAL_FILE_NAME, c.OBJECT_CONTENT_TYPE, c.OBJECT_SIZE,
    c.OBJECT_DATE_CREATED, c.OBJECT_DATE_MODIFIED,
)  # fmt: skip


class Device:
    """One open IPortableDevice, used from the thread that created it."""

    def __init__(self, device_id: str) -> None:
        self._device = create(api.PortableDeviceFTM, api.IPortableDevice)
        info = client_info()
        self._device.Open(device_id, info)
        self._content = self._device.Content()
        self._properties = self._content.Properties()
        self._resources: Any = None
        self._object_keys = self._key_collection(OBJECT_KEYS)

    @staticmethod
    def _key_collection(definitions: tuple[tuple[str, int], ...]) -> Any:
        collection = create(types.PortableDeviceKeyCollection, types.IPortableDeviceKeyCollection)
        structure = _argument_type(types.IPortableDeviceKeyCollection, "Add", 0)._type_
        for definition in definitions:
            collection.Add(ctypes.byref(key(definition, structure)))
        return collection

    def close(self) -> None:
        try:
            self._device.Close()
        except ComFailure:
            pass

    def child_ids(self, parent_id: str) -> list[str]:
        enumerator = self._content.EnumObjects(0, parent_id, None)
        call = enumerator._IEnumPortableDeviceObjectIDs__com_Next
        result: list[str] = []
        while True:
            array = (ctypes.c_void_p * 128)()
            fetched = ctypes.c_ulong(0)
            call(len(array), ctypes.cast(array, ctypes.POINTER(ctypes.c_wchar_p)), ctypes.byref(fetched))
            if not fetched.value:
                return result
            result.extend(_take_string(array[i]) for i in range(fetched.value))

    def object_values(self, object_id: str) -> Values:
        return Values(self._properties.GetValues(object_id, self._object_keys))

    def all_values(self, object_id: str, definitions: tuple[tuple[str, int], ...]) -> Values:
        return Values(self._properties.GetValues(object_id, self._key_collection(definitions)))

    def open_stream(self, object_id: str) -> tuple[Any, int]:
        if self._resources is None:
            self._resources = self._content.Transfer()
        optimal = ctypes.c_ulong(0)
        pointer_type = _argument_type(api.IPortableDeviceResources, "GetStream", 4)
        stream = pointer_type._type_()
        self._resources._IPortableDeviceResources__com_GetStream(
            object_id,
            ctypes.byref(key(c.RESOURCE_DEFAULT, _ResourceKey)),
            c.STGM_READ,
            ctypes.byref(optimal),
            ctypes.byref(stream),
        )
        return stream, optimal.value


def stream_read(stream: Any, size: int) -> bytes:
    buffer = (ctypes.c_ubyte * size)()
    read = ctypes.c_ulong(0)
    stream._ISequentialStream__com_RemoteRead(buffer, size, ctypes.byref(read))
    return ctypes.string_at(buffer, read.value)
