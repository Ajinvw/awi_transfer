"""USB flash drives, USB hard disks and memory cards, read through the Windows file system.

Everything is opened read-only. Links and junctions are reported but never followed.
"""

from __future__ import annotations

import ctypes
import logging
import os
import stat as stat_module
import sys
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, BinaryIO

from ..core.paths import long_path
from ..errors import ErrorCode, TransferError
from ..models import DeviceCapabilities, DeviceDescriptor, DeviceKind, SourceEntry, SourceRoot
from .base import AdapterSession, BinaryReadable, DeviceAdapter

log = logging.getLogger("awi_transfer.volume")

#: Windows bookkeeping folders at the top of a drive. They are not user files.
SYSTEM_FOLDERS = frozenset({"system volume information", "$recycle.bin"})
_REPARSE_NAME_SURROGATE = 0x20000000


@dataclass(frozen=True)
class VolumeInfo:
    mount: str  # e.g. "F:\\"
    serial: str
    label: str = ""
    filesystem: str = ""
    capacity: int | None = None

    @property
    def letter(self) -> str:
        return self.mount.rstrip("\\/")


def list_usb_volumes() -> list[VolumeInfo]:
    """Ready removable drives and drives attached over USB / SD. Never the Windows drive."""
    if sys.platform != "win32":
        return []
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    previous = ctypes.c_uint32()
    # Suppress the "There is no disk in the drive" system dialog for empty card readers.
    kernel.SetThreadErrorMode(0x0001, ctypes.byref(previous))
    try:
        system = os.environ.get("SystemDrive", "C:").upper()
        mask = kernel.GetLogicalDrives()
        volumes = []
        for index in range(26):
            if not mask & (1 << index):
                continue
            letter = f"{chr(ord('A') + index)}:"
            kind = kernel.GetDriveTypeW(letter + "\\")
            if letter == system or kind not in (2, 3):  # removable or fixed
                continue
            if kind == 3 and _bus_type(kernel, letter) not in (7, 12, 13):  # USB, SD, MMC
                continue
            if info := _volume_info(kernel, letter + "\\"):
                volumes.append(info)
        return volumes
    finally:
        kernel.SetThreadErrorMode(previous.value, None)


def _volume_info(kernel: Any, mount: str) -> VolumeInfo | None:
    name = ctypes.create_unicode_buffer(261)
    filesystem = ctypes.create_unicode_buffer(261)
    serial = ctypes.c_uint32()
    if not kernel.GetVolumeInformationW(mount, name, 261, ctypes.byref(serial), None, None, filesystem, 261):
        return None  # no media inserted, or an unreadable file system
    total = ctypes.c_ulonglong()
    ok = kernel.GetDiskFreeSpaceExW(mount, None, ctypes.byref(total), None)
    return VolumeInfo(mount, f"{serial.value:08X}", name.value, filesystem.value, total.value if ok else None)


def _bus_type(kernel: Any, letter: str) -> int:
    """STORAGE_BUS_TYPE of a drive letter; needs no administrator rights."""
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(f"\\\\.\\{letter}", 0, 3, None, 3, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        return 0
    try:
        query = (ctypes.c_uint32 * 3)(0, 0, 0)  # StorageDeviceProperty, standard query
        output = (ctypes.c_ubyte * 1024)()
        returned = ctypes.c_uint32()
        ok = kernel.DeviceIoControl(
            ctypes.c_void_p(handle), 0x002D1400, ctypes.byref(query), ctypes.sizeof(query),
            output, ctypes.sizeof(output), ctypes.byref(returned), None,
        )  # fmt: skip
        if not ok or returned.value < 32:
            return 0
        return int.from_bytes(bytes(output[28:32]), "little")  # STORAGE_DEVICE_DESCRIPTOR.BusType
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


class UsbVolumeAdapter(DeviceAdapter):
    adapter_id = "usb-volume"
    display_name = "USB drives and memory cards"
    access_notes = (
        "Reads files on removable and USB-attached drives with the signed-in user's permissions. "
        "Files are opened read-only; links and junctions are not followed."
    )

    def __init__(self, volumes: Callable[[], list[VolumeInfo]] = list_usb_volumes) -> None:
        self._volumes = volumes

    @staticmethod
    def _device_id(volume: VolumeInfo) -> str:
        return f"usb:{volume.serial}:{volume.letter}"

    def discover(self) -> list[DeviceDescriptor]:
        return [
            DeviceDescriptor(
                id=self._device_id(v),
                kind=DeviceKind.USB_DRIVE,
                display_name=f"{v.label or 'USB drive'} ({v.letter})",
                adapter_id=self.adapter_id,
                model=v.filesystem or None,
                identity=f"{v.serial}:{v.capacity or 0}",
                status_message="Connected",
            )
            for v in self._volumes()
        ]

    def connect(self, device_id: str) -> AdapterSession:
        for volume in self._volumes():
            if self._device_id(volume) == device_id:
                descriptor = next(d for d in self.discover() if d.id == device_id)
                session = AdapterSession(uuid.uuid4().hex, descriptor)
                session.state = volume
                return session
        raise TransferError(ErrorCode.DEVICE_NOT_FOUND)

    def is_connected(self, session: AdapterSession) -> bool:
        return not session.closed and any(self._device_id(v) == session.descriptor.id for v in self._volumes())

    def disconnect(self, session: AdapterSession) -> None:
        session.closed = True

    def get_capabilities(self, session: AdapterSession) -> DeviceCapabilities:
        return DeviceCapabilities(reports_size=True, reports_modified_time=True, stable_ids=True, reread=True)

    def list_roots(self, session: AdapterSession) -> list[SourceRoot]:
        self._require(session)
        volume: VolumeInfo = session.state
        return [
            SourceRoot(
                id="drive",
                alias="drive",
                label=f"{volume.label or 'USB drive'} ({volume.letter})",
                category="usb_drive",
                access_method="USB drive (Windows file system)",
                access_scope="All files your Windows account can read on this drive.",
                warning="Windows system folders and the Recycle Bin are not listed. Links are not followed.",
                ref="usb://",
            )
        ]

    def _require(self, session: AdapterSession) -> None:
        if not self.is_connected(session):
            raise TransferError(ErrorCode.DEVICE_DISCONNECTED)

    def local_path(self, session: AdapterSession, entry: SourceEntry) -> str:
        for part in entry.path:
            if part in ("", ".", "..") or "/" in part or "\\" in part or "\x00" in part:
                raise TransferError(ErrorCode.SOURCE_NOT_FOUND, technical_message=f"unsafe component {part!r}")
        return os.path.join(session.state.mount, *entry.path)

    def _error(self, session: AdapterSession, exc: OSError, ref: str) -> TransferError:
        if not self.is_connected(session):
            code = ErrorCode.DEVICE_DISCONNECTED
        elif isinstance(exc, FileNotFoundError):
            code = ErrorCode.SOURCE_NOT_FOUND
        elif isinstance(exc, PermissionError):
            code = ErrorCode.SOURCE_ACCESS_DENIED
        else:
            code = ErrorCode.SOURCE_IO
        message = (
            "The USB drive was removed. Plug it in again and press Resume."
            if (code is ErrorCode.DEVICE_DISCONNECTED)
            else None
        )
        return TransferError(code, message, technical_message=str(exc), source_ref=ref)

    @staticmethod
    def _entry(path: tuple[str, ...], info: os.stat_result) -> SourceEntry:
        is_link = stat_module.S_ISLNK(info.st_mode) or bool(
            getattr(info, "st_reparse_tag", 0) & _REPARSE_NAME_SURROGATE
        )
        is_directory = stat_module.S_ISDIR(info.st_mode) and not is_link
        return SourceEntry(
            ref="usb://" + "/".join(path),
            name=path[-1],
            is_directory=is_directory,
            parent_ref="usb://" + "/".join(path[:-1]),
            root_id="drive",
            path=path,
            size=None if is_directory or is_link else info.st_size,
            modified_time=info.st_mtime,
            available=not is_link,
            unavailable_reason="This is a link or junction; it is not followed." if is_link else "",
        )

    def list_children(self, session: AdapterSession, parent: SourceEntry) -> Iterator[SourceEntry]:
        self._require(session)
        folder = long_path(self.local_path(session, parent))
        # long_path() on a bare drive root must keep its trailing separator.
        if folder.endswith(":"):
            folder += "\\"
        try:
            with os.scandir(folder) as iterator:
                found = [(child.name, child.stat(follow_symlinks=False)) for child in iterator]
        except OSError as exc:
            raise self._error(session, exc, parent.ref) from exc
        for name, info in sorted(found, key=lambda pair: pair[0].lower()):
            if not parent.path and name.lower() in SYSTEM_FOLDERS:
                continue
            yield self._entry((*parent.path, name), info)

    def stat(self, session: AdapterSession, entry: SourceEntry) -> SourceEntry | None:
        self._require(session)
        if not entry.path:
            return None
        try:
            info = os.lstat(long_path(self.local_path(session, entry)))
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise self._error(session, exc, entry.ref) from exc
        return self._entry(entry.path, info)

    def open_read(self, session: AdapterSession, entry: SourceEntry) -> BinaryReadable:
        self._require(session)
        path = long_path(self.local_path(session, entry))
        try:
            if os.path.islink(path) or os.path.isjunction(path):
                raise TransferError(ErrorCode.SOURCE_ACCESS_DENIED, "Links are not followed.", source_ref=entry.ref)
            handle = open(path, "rb")
        except OSError as exc:
            raise self._error(session, exc, entry.ref) from exc
        return _VolumeStream(self, session, handle, entry.ref)


class _VolumeStream:
    def __init__(self, adapter: UsbVolumeAdapter, session: AdapterSession, handle: BinaryIO, ref: str) -> None:
        self._adapter, self._session, self._handle, self._ref = adapter, session, handle, ref

    def read(self, size: int) -> bytes:
        try:
            return self._handle.read(size)
        except OSError as exc:
            raise self._adapter._error(self._session, exc, self._ref) from exc

    def close(self) -> None:
        self._handle.close()
