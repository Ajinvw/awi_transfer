"""Named source locations saved by the user.

Two kinds exist:

* ``folder``: a normal Windows folder (any drive, card, network share).
* ``device``: a folder on a phone, written the way File Explorer shows it, e.g.
  ``This PC\\Apple iPhone\\Internal Storage\\202511__``. Phones have no drive path,
  so it is followed by name through the device adapter.
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass

from .adapters.volume import UsbVolumeAdapter, VolumeInfo
from .errors import ErrorCode, TransferError
from .models import DeviceDescriptor, DeviceKind, SourceEntry, SourceRoot
from .storage import JobRepository

SETTINGS_KEY = "source_locations"
FOLDER_ADAPTER_ID = "folder"
_COMPUTER_NAMES = {"this pc", "computer", "my computer"}
_FILESYSTEM = re.compile(r"^(?:[A-Za-z]:(?:[\\/]|$)|\\\\[^\\?]+\\[^\\]+)")


@dataclass(frozen=True)
class SourceLocation:
    id: str
    name: str
    kind: str  # "folder" or "device"
    path: str  # folder path, or "This PC\\<device>\\<storage>\\<folders...>"

    @property
    def device_parts(self) -> tuple[str, str, tuple[str, ...]]:
        """(device name, storage name or "", folder names) of a device location."""
        parts = split_device_path(self.path)
        return parts[0], parts[1] if len(parts) > 1 else "", tuple(parts[2:])


def split_device_path(text: str) -> list[str]:
    parts = [p for p in text.replace("/", "\\").split("\\") if p.strip()]
    if parts and parts[0].strip().casefold() in _COMPUTER_NAMES:
        parts = parts[1:]
    return parts


def parse_location(text: str, name: str = "") -> SourceLocation:
    """Understand a Windows folder path or a "This PC\\Phone\\..." path."""
    text = text.strip().strip('"').strip()
    if _FILESYSTEM.match(text):
        path = os.path.abspath(text if not re.fullmatch(r"[A-Za-z]:", text) else text + "\\")
        default = os.path.basename(path.rstrip("\\/")) or path
        return SourceLocation(uuid.uuid4().hex, name.strip() or default, "folder", path)
    parts = split_device_path(text)
    if not parts or any(p in (".", "..") for p in parts) or text.startswith(("::", "\\\\?")):
        raise TransferError(
            ErrorCode.SOURCE_NOT_FOUND,
            "Enter a folder such as D:\\Photos, or a phone path such as This PC\\Apple iPhone\\Internal Storage.",
        )
    return SourceLocation(uuid.uuid4().hex, name.strip() or parts[-1], "device", "This PC\\" + "\\".join(parts))


def load_locations(repo: JobRepository) -> list[SourceLocation]:
    result = []
    for item in repo.get_settings().get(SETTINGS_KEY, []):
        try:
            location = SourceLocation(**item)
        except TypeError:
            continue
        if location.kind in ("folder", "device") and location.path:
            result.append(location)
    return result


def save_locations(repo: JobRepository, locations: list[SourceLocation]) -> None:
    repo.set_settings({SETTINGS_KEY: [asdict(item) for item in locations]})


def match_device(location: SourceLocation, devices: list[DeviceDescriptor]) -> DeviceDescriptor | None:
    wanted = location.device_parts[0].casefold()
    return next((d for d in devices if d.display_name.casefold() == wanted), None)


def resolve_in_session(
    location: SourceLocation,
    roots: list[SourceRoot],
    root_entry: Callable[[SourceRoot], SourceEntry],
    list_children: Callable[[SourceEntry], list[SourceEntry]],
) -> tuple[SourceRoot, list[SourceEntry]]:
    """Follow a device location. Returns the storage root and the folder trail from it."""
    _, storage, folders = location.device_parts
    root = None
    if not storage and len(roots) == 1:
        root = roots[0]
    elif storage:
        wanted = storage.casefold()
        root = next((r for r in roots if wanted in (r.native_name.casefold(), r.label.casefold(), r.alias)), None)
    if root is None:
        found = ", ".join(r.native_name or r.label for r in roots)
        raise TransferError(
            ErrorCode.SOURCE_NOT_FOUND, f"Storage '{storage}' was not found on this device. It has: {found}."
        )
    trail = [root_entry(root)]
    for name in folders:
        children = [c for c in list_children(trail[-1]) if c.is_directory]
        match = next((c for c in children if c.name == name), None) or next(
            (c for c in children if c.name.casefold() == name.casefold()), None
        )
        if match is None:
            raise TransferError(
                ErrorCode.SOURCE_NOT_FOUND, f"The folder '{name}' was not found. Keep the phone unlocked and retry."
            )
        trail.append(match)
    return root, trail


class FolderAdapter(UsbVolumeAdapter):
    """Saved Windows folders as read-only copy sources."""

    adapter_id = FOLDER_ADAPTER_ID
    display_name = "My source folders"
    access_notes = "Reads folders the user added, with the user's permissions. Read-only; links are not followed."

    def __init__(self, locations: Callable[[], list[SourceLocation]]) -> None:
        super().__init__(self._available)
        self._locations = locations

    def _available(self) -> list[VolumeInfo]:
        return [
            VolumeInfo(item.path, item.id, item.name)
            for item in self._locations()
            if item.kind == "folder" and os.path.isdir(item.path)
        ]

    @staticmethod
    def _device_id(volume: VolumeInfo) -> str:
        return f"folder:{volume.serial}"

    def discover(self) -> list[DeviceDescriptor]:
        return [
            DeviceDescriptor(
                id=self._device_id(v),
                kind=DeviceKind.FOLDER,
                display_name=v.label,
                adapter_id=self.adapter_id,
                # Identity follows the folder itself, so re-adding it still allows resume.
                identity=hashlib.sha256(os.path.normcase(v.mount).encode("utf-8", "surrogatepass")).hexdigest(),
                status_message=v.mount,
            )
            for v in self._available()
        ]

    def list_roots(self, session) -> list[SourceRoot]:
        self._require(session)
        volume: VolumeInfo = session.state
        return [
            SourceRoot(
                id="drive",
                alias="drive",
                label=volume.label,
                native_name=volume.label,
                category="folder",
                access_method="Windows folder",
                access_scope=volume.mount,
                warning="Links are not followed.",
                ref="usb://",
            )  # fmt: skip
        ]

    def _error(self, session, exc: OSError, ref: str) -> TransferError:
        error = super()._error(session, exc, ref)
        if error.code is ErrorCode.DEVICE_DISCONNECTED:
            error.user_message = "The source folder is no longer available. Reconnect its drive and press Resume."
        return error
