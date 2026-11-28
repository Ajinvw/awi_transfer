from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class DeviceKind(StrEnum):
    ANDROID = "android"
    IPHONE = "iphone"
    USB_DRIVE = "usb"
    FOLDER = "folder"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class ConnectionState(StrEnum):
    READY = "ready"
    NEEDS_ACTION = "needs_action"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class DeviceCapabilities:
    """What an adapter can really do. Never over-declare."""

    reports_size: bool = False
    reports_modified_time: bool = False
    stable_ids: bool = False
    seek: bool = False
    reread: bool = False
    byte_range_resume: bool = False
    retry_safe: bool = True


@dataclass(frozen=True)
class DeviceDescriptor:
    id: str
    kind: DeviceKind
    display_name: str
    adapter_id: str
    manufacturer: str | None = None
    model: str | None = None
    connection_state: ConnectionState = ConnectionState.READY
    status_message: str = ""
    #: Best available hardware identity, used to match resumed jobs. Empty if unknown.
    identity: str = ""


@dataclass(frozen=True)
class SourceRoot:
    id: str
    label: str
    category: str  # e.g. "android_shared", "android_removable", "iphone_media"
    access_method: str
    access_scope: str = ""
    readable: bool = True
    warning: str = ""
    ref: str = ""
    #: Short alias used in resolve() URIs, e.g. "internal".
    alias: str = ""
    #: The storage name as the device (and File Explorer) reports it.
    native_name: str = ""


@dataclass(frozen=True)
class SourceEntry:
    ref: str
    name: str
    is_directory: bool
    parent_ref: str = ""
    root_id: str = ""
    #: Names from (but excluding) the root to this entry.
    path: tuple[str, ...] = ()
    size: int | None = None  # None means unknown, never guessed
    modified_time: float | None = None  # POSIX seconds
    media_type: str | None = None
    #: False when the device reports that the original cannot be read.
    available: bool = True
    unavailable_reason: str = ""
    metadata: dict[str, Any] = field(default_factory=dict, compare=False)

    @property
    def relative_path(self) -> str:
        return "/".join(self.path)

    @property
    def extension(self) -> str:
        if self.is_directory:
            return ""
        _, dot, ext = self.name.rpartition(".")
        return ext.lower() if dot else ""
