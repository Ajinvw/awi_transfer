"""Android (MTP) and iPhone (camera media / PTP) over Windows Portable Devices."""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Iterator
from typing import Any

from ...errors import ErrorCode, TransferError
from ...models import ConnectionState, DeviceCapabilities, DeviceDescriptor, DeviceKind, SourceEntry, SourceRoot
from ..base import AdapterSession, BinaryReadable, DeviceAdapter
from . import com
from . import constants as c
from .classify import classify_device

log = logging.getLogger("awi_transfer.wpd")

ANDROID_SCOPE = "Shared storage exposed by MTP File Transfer mode. App-private data is not accessible over USB."
IPHONE_SCOPE = (
    "Camera photos and videos that iOS exposes to Windows. App-private data and the Files app are not accessible. "
    "This is not a full iPhone backup."
)
IPHONE_WARNING = (
    "Cloud-only (iCloud-optimised) originals may be missing or unavailable until downloaded to the iPhone. "
    "To copy unmodified originals set Settings > Photos > Transfer to Mac or PC > Keep Originals."
)
IPHONE_HELP = (
    "Unlock the iPhone, tap 'Trust' on the prompt, then press Refresh. If it still shows nothing, install "
    "'Apple Devices' from the Microsoft Store and reconnect with a data cable."
)
ANDROID_HELP = (
    "Unlock the phone, open the USB notification and choose 'File transfer' (not 'Charging only'), then press Refresh."
)


def map_com_error(exc: BaseException, *, present: bool, ref: str | None = None) -> TransferError:
    code_value = com.hresult_of(exc)
    detail = f"HRESULT 0x{code_value:08X}: {exc}"
    if code_value in c.HR_DISCONNECTED or not present:
        code = ErrorCode.DEVICE_DISCONNECTED
    elif code_value == c.HR_ACCESS_DENIED:
        code = ErrorCode.SOURCE_ACCESS_DENIED
    elif code_value in c.HR_NOT_FOUND:
        code = ErrorCode.SOURCE_NOT_FOUND
    else:  # busy, timeouts, general I/O failures
        code = ErrorCode.SOURCE_IO
    return TransferError(code, technical_message=detail, source_ref=ref)


class _State:
    """Per-session COM handles. Each thread gets its own device connection."""

    def __init__(self, device_id: str) -> None:
        self.device_id = device_id
        self.local = threading.local()
        self.opened: list[com.Device] = []
        self.lock = threading.Lock()
        #: object id -> (name, parent id), used to prove where an object lives.
        self.lineage: dict[str, tuple[str, str]] = {}
        self.storage_ids: set[str] = set()

    def device(self) -> com.Device:
        device = getattr(self.local, "device", None)
        if device is None:
            com.ensure_com()
            device = self.local.device = com.Device(self.device_id)
            with self.lock:
                self.opened.append(device)
        return device


class WpdAdapter(DeviceAdapter):
    adapter_id = "wpd"
    display_name = "Windows Portable Devices (Android MTP, iPhone media)"
    access_notes = (
        "Opens devices with read access only. Sees only what Windows exposes after the user unlocks the phone and "
        "approves access (Android: File Transfer mode; iPhone: Trust This Computer). No ADB, jailbreak or private API."
    )

    def __init__(self) -> None:
        self._local = threading.local()
        #: Devices already seen as ready are not reopened on every poll while they stay plugged in.
        self._ready: dict[str, DeviceDescriptor] = {}

    def _manager(self) -> com.DeviceManager:
        manager = getattr(self._local, "manager", None)
        if manager is None:
            manager = self._local.manager = com.DeviceManager()
        return manager

    def _device_ids(self) -> list[str]:
        try:
            return self._manager().device_ids()
        except com.ComFailure as exc:
            raise TransferError(ErrorCode.DRIVER_MISSING, technical_message=str(exc)) from exc

    # -- discovery -------------------------------------------------------
    def discover(self) -> list[DeviceDescriptor]:
        com.ensure_com()
        found = []
        for device_id in self._device_ids():
            descriptor = self._ready.get(device_id) or self._describe(device_id)
            found.append(descriptor)
        self._ready = {d.id: d for d in found if d.connection_state is ConnectionState.READY}
        # Windows also lists USB drives as portable devices; the USB volume adapter handles those.
        return [d for d in found if d.kind is not DeviceKind.UNSUPPORTED]

    def _describe(self, device_id: str) -> DeviceDescriptor:
        manager = self._manager()
        name = manager.friendly_name(device_id) or manager.description(device_id) or "Portable device"
        manufacturer = manager.manufacturer(device_id) or None
        model = manager.description(device_id) or None
        protocol, serial, has_storage, failure = "", "", False, None
        unreadable = False
        kind = classify_device(device_id, manufacturer or "", protocol, name)
        if kind is not DeviceKind.UNSUPPORTED:
            device = None
            try:
                device = com.Device(device_id)
                values = device.all_values(
                    c.DEVICE_OBJECT_ID,
                    (c.DEVICE_PROTOCOL, c.DEVICE_SERIAL_NUMBER, c.DEVICE_MANUFACTURER, c.DEVICE_MODEL),
                )
                protocol = values.string(c.DEVICE_PROTOCOL) or ""
                serial = values.string(c.DEVICE_SERIAL_NUMBER) or ""
                manufacturer = values.string(c.DEVICE_MANUFACTURER) or manufacturer
                model = values.string(c.DEVICE_MODEL) or model
                has_storage = bool(self._storage_objects(device))
                kind = classify_device(device_id, manufacturer or "", protocol, name)
            except com.ComFailure as exc:
                failure = com.hresult_of(exc)
                log.info("could not open a portable device: 0x%08X", failure)
            except Exception:
                # One misbehaving device must never hide the others, and it stays visible itself.
                log.exception("could not read a portable device")
                unreadable = True
            finally:
                if device is not None:
                    device.close()

        state, message = ConnectionState.READY, "Connected"
        if kind is DeviceKind.UNSUPPORTED:
            state, message = ConnectionState.UNAVAILABLE, "Not a phone (removable drive or unsupported device)."
        elif not has_storage:
            state = ConnectionState.NEEDS_ACTION
            if kind is DeviceKind.IPHONE:
                message = IPHONE_HELP
            elif kind is DeviceKind.ANDROID:
                message = ANDROID_HELP
            else:
                message = TransferError(ErrorCode.DEVICE_NO_STORAGE).user_message
            if unreadable:
                message = "AWI Transfer could not read this device (see the log). " + message
            if failure == c.HR_ACCESS_DENIED:
                message = "Windows denied access. " + message
            elif failure in c.HR_BUSY:
                message = "The device is busy; close other photo or phone apps. " + message
        return DeviceDescriptor(
            id=device_id,
            kind=kind,
            display_name=name,
            adapter_id=self.adapter_id,
            manufacturer=manufacturer,
            model=model,
            connection_state=state,
            status_message=message,
            identity=serial or device_id,
        )

    @staticmethod
    def _storage_objects(device: com.Device) -> list[tuple[str, com.Values]]:
        found = []
        for object_id in device.child_ids(c.DEVICE_OBJECT_ID):
            values = device.all_values(
                object_id,
                (c.OBJECT_NAME, c.OBJECT_CONTENT_TYPE, c.FUNCTIONAL_OBJECT_CATEGORY, c.STORAGE_TYPE,
                 c.STORAGE_CAPACITY, c.STORAGE_FREE_SPACE, c.STORAGE_DESCRIPTION),
            )  # fmt: skip
            if values.guid(c.FUNCTIONAL_OBJECT_CATEGORY) == c.FUNCTIONAL_CATEGORY_STORAGE:
                found.append((object_id, values))
        return found

    # -- session ---------------------------------------------------------
    def connect(self, device_id: str) -> AdapterSession:
        com.ensure_com()
        if device_id not in self._device_ids():
            raise TransferError(ErrorCode.DEVICE_NOT_FOUND)
        descriptor = self._describe(device_id)
        if descriptor.connection_state is ConnectionState.UNAVAILABLE:
            raise TransferError(ErrorCode.DEVICE_UNSUPPORTED, descriptor.status_message)
        if descriptor.connection_state is ConnectionState.NEEDS_ACTION:
            code = ErrorCode.DEVICE_UNTRUSTED if descriptor.kind is DeviceKind.IPHONE else ErrorCode.DEVICE_NO_STORAGE
            raise TransferError(code, descriptor.status_message)
        session = AdapterSession(uuid.uuid4().hex, descriptor)
        session.state = _State(device_id)
        try:
            session.state.device()
        except com.ComFailure as exc:
            raise map_com_error(exc, present=self.is_connected(session)) from exc
        return session

    def disconnect(self, session: AdapterSession) -> None:
        session.closed = True
        state: _State = session.state
        with state.lock:
            devices, state.opened = state.opened, []
        for device in devices:
            device.close()

    def is_connected(self, session: AdapterSession) -> bool:
        if session.closed:
            return False
        try:
            com.ensure_com()
            return session.descriptor.id in self._device_ids()
        except TransferError:
            return False

    def get_capabilities(self, session: AdapterSession) -> DeviceCapabilities:
        # Object ids are only trusted within a session; byte-range resume is not claimed.
        return DeviceCapabilities(reports_size=True, reports_modified_time=True, stable_ids=False, reread=True)

    def _guard(self, session: AdapterSession, ref: str, exc: BaseException) -> TransferError:
        error = map_com_error(exc, present=self.is_connected(session), ref=ref)
        # Drop this thread's handle so the next attempt reopens the device session.
        device = getattr(session.state.local, "device", None)
        if device is not None and error.code in (ErrorCode.SOURCE_IO, ErrorCode.DEVICE_DISCONNECTED):
            device.close()
            session.state.local.device = None
        return error

    # -- browsing --------------------------------------------------------
    def list_roots(self, session: AdapterSession) -> list[SourceRoot]:
        try:
            storages = self._storage_objects(session.state.device())
        except com.ComFailure as exc:
            raise self._guard(session, c.DEVICE_OBJECT_ID, exc) from exc
        if not storages:
            raise TransferError(
                ErrorCode.DEVICE_NO_STORAGE,
                IPHONE_HELP if session.descriptor.kind is DeviceKind.IPHONE else ANDROID_HELP,
            )
        roots: list[SourceRoot] = []
        aliases: set[str] = set()
        for object_id, values in storages:
            session.state.storage_ids.add(object_id)
            name = values.string(c.STORAGE_DESCRIPTION) or values.string(c.OBJECT_NAME) or "Storage"
            removable = values.unsigned(c.STORAGE_TYPE) in c.REMOVABLE_STORAGE_TYPES
            if session.descriptor.kind is DeviceKind.IPHONE:
                label = f"{name} - Photos & Videos (available media)"
                category, base, scope, warning = "iphone_media", "media", IPHONE_SCOPE, IPHONE_WARNING
                method = "Windows Portable Devices (iPhone photo/media interface)"
            else:
                category = "android_removable" if removable else "android_shared"
                base = "sdcard" if removable else "internal"
                label = f"{name} ({'removable card' if removable else 'shared storage'})"
                scope, warning = ANDROID_SCOPE, ""
                method = "Windows Portable Devices (MTP over USB)"
                if session.descriptor.kind is DeviceKind.UNKNOWN:
                    category, base, label = "portable_storage", "storage", name
                    scope = "Storage exposed by this portable device (unverified device type)."
            alias, number = base, 2
            while alias in aliases:
                alias, number = f"{base}{number}", number + 1
            aliases.add(alias)
            roots.append(
                SourceRoot(
                    id=alias,
                    alias=alias,
                    label=label,
                    native_name=name,
                    category=category,
                    access_method=method,
                    access_scope=scope,
                    warning=warning,
                    ref=object_id,
                )  # fmt: skip
            )
        return roots

    @staticmethod
    def _entry(object_id: str, values: com.Values, root_id: str, path: tuple[str, ...], parent_id: str) -> SourceEntry:
        content = values.guid(c.OBJECT_CONTENT_TYPE)
        is_directory = content in (c.CONTENT_TYPE_FOLDER, c.CONTENT_TYPE_FUNCTIONAL_OBJECT)
        size = None if is_directory else values.large(c.OBJECT_SIZE)
        modified = values.timestamp(c.OBJECT_DATE_MODIFIED) or values.timestamp(c.OBJECT_DATE_CREATED)
        name = path[-1] if path else ""
        return SourceEntry(
            ref=object_id, name=name, is_directory=is_directory, parent_ref=parent_id, root_id=root_id,
            path=path, size=size, modified_time=modified,
        )  # fmt: skip

    @staticmethod
    def _name_of(object_id: str, values: com.Values) -> str:
        return values.string(c.OBJECT_ORIGINAL_FILE_NAME) or values.string(c.OBJECT_NAME) or object_id

    def list_children(self, session: AdapterSession, parent: SourceEntry) -> Iterator[SourceEntry]:
        try:
            device = session.state.device()
            ids = device.child_ids(parent.ref)
        except com.ComFailure as exc:
            raise self._guard(session, parent.ref, exc) from exc
        if not ids and not parent.path and session.descriptor.kind is DeviceKind.IPHONE:
            # A locked or untrusted iPhone shows its storage but nothing inside it.
            raise TransferError(
                ErrorCode.DEVICE_LOCKED,
                "The iPhone shows no photos. Unlock it, tap Allow or Trust if asked, keep it unlocked and press "
                "Refresh. (An iPhone with no photos or videos also looks like this.)",
            )
        for object_id in ids:
            try:
                values = device.object_values(object_id)
                name = self._name_of(object_id, values)
                entry = self._entry(object_id, values, parent.root_id, (*parent.path, name), parent.ref)
            except com.ComFailure as exc:
                # Failing the whole listing is deliberate: silently omitting an item would hide data.
                raise self._guard(session, object_id, exc) from exc
            session.state.lineage[object_id] = (name, parent.ref)
            yield entry

    def _lineage(self, session: AdapterSession, object_id: str) -> tuple[str, str]:
        cached = session.state.lineage.get(object_id)
        if cached is None:
            values = session.state.device().object_values(object_id)
            cached = (self._name_of(object_id, values), values.string(c.OBJECT_PARENT_ID) or "")
            session.state.lineage[object_id] = cached
        return cached

    def stat(self, session: AdapterSession, entry: SourceEntry) -> SourceEntry | None:
        """Fresh metadata, only if the object id still sits at the same path."""
        try:
            if not session.state.storage_ids:
                self.list_roots(session)
            device = session.state.device()
            values = device.object_values(entry.ref)
            names, current = [self._name_of(entry.ref, values)], values.string(c.OBJECT_PARENT_ID) or ""
            while current and current not in session.state.storage_ids:
                if len(names) > 128 or current == c.DEVICE_OBJECT_ID:
                    return None
                name, current = self._lineage(session, current)
                names.append(name)
            if not current:
                return None
            if self.get_root(session, entry.root_id).ref != current:
                return None
            path = tuple(reversed(names))
            if path != entry.path:
                return None
            return self._entry(entry.ref, values, entry.root_id, path, values.string(c.OBJECT_PARENT_ID) or "")
        except com.ComFailure as exc:
            error = self._guard(session, entry.ref, exc)
            if error.code in (ErrorCode.SOURCE_NOT_FOUND, ErrorCode.SOURCE_IO):
                return None
            raise error from exc

    def open_read(self, session: AdapterSession, entry: SourceEntry) -> BinaryReadable:
        try:
            stream, optimal = session.state.device().open_stream(entry.ref)
        except com.ComFailure as exc:
            raise self._guard(session, entry.ref, exc) from exc
        return _WpdStream(self, session, stream, optimal, entry.ref)


class _WpdStream:
    def __init__(self, adapter: WpdAdapter, session: AdapterSession, stream: Any, optimal: int, ref: str) -> None:
        self._adapter, self._session, self._stream, self._ref = adapter, session, stream, ref
        self._limit = max(optimal, 256 * 1024) if optimal else 1024 * 1024

    def read(self, size: int) -> bytes:
        if self._stream is None:
            return b""
        try:
            return com.stream_read(self._stream, min(size, self._limit))
        except com.ComFailure as exc:
            raise self._adapter._guard(self._session, self._ref, exc) from exc

    def close(self) -> None:
        self._stream = None  # releases the COM pointer
