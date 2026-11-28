"""Simulated device with fault injection, for tests, examples and the GUI demo mode.

Example::

    tree = {"DCIM": {"a.jpg": b"...", "Empty": {}}, "big.bin": FakeFile(size=5 << 20)}
    adapter = FakeAdapter([FakeDevice("phone-1", {"internal": tree})])
"""

from __future__ import annotations

import hashlib
import io
import itertools
import os
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..errors import ErrorCode, TransferError
from ..models import DeviceCapabilities, DeviceDescriptor, DeviceKind, SourceEntry, SourceRoot
from .base import AdapterSession, BinaryReadable, DeviceAdapter

_UNSET: Any = object()


@dataclass
class FakeFile:
    """A file backed by bytes, a local path, or deterministic synthetic data."""

    data: bytes | None = None
    local_path: Path | None = None
    size: int | None = None  # for synthetic files
    modified_time: float | None = 1_700_000_000.0
    reported_size: Any = _UNSET  # override to simulate wrong or unknown metadata
    available: bool = True
    unavailable_reason: str = ""

    def actual_size(self) -> int:
        if self.data is not None:
            return len(self.data)
        if self.local_path is not None:
            return self.local_path.stat().st_size
        return self.size or 0

    def open(self) -> BinaryReadable:
        if self.data is not None:
            return io.BytesIO(self.data)
        if self.local_path is not None:
            return open(self.local_path, "rb")
        return _Synthetic(self.size or 0)


class _Synthetic:
    _BLOCK = b"".join(hashlib.sha256(i.to_bytes(4, "big")).digest() for i in range(2048))

    def __init__(self, size: int) -> None:
        self._size, self._pos = size, 0

    def read(self, size: int) -> bytes:
        size = max(0, min(size, self._size - self._pos))
        offset = self._pos % len(self._BLOCK)
        repeated = self._BLOCK * ((offset + size) // len(self._BLOCK) + 1)
        self._pos += size
        return repeated[offset : offset + size]

    def close(self) -> None:
        pass


@dataclass
class Fault:
    """Injected failure for reads of the file whose slash-joined path is ``path``.

    kind: "transient", "disconnect", "denied", "missing", "short" (truncate stream)
    or "crash" (raise a non-TransferError, simulating process death).
    """

    path: str
    kind: str
    after_bytes: int = 0
    times: int = 1  # -1 = always


class SimulatedCrash(BaseException):
    """Escapes all engine error handling, like a killed process."""


@dataclass
class FakeDevice:
    device_id: str
    roots: dict[str, dict]  # alias -> tree
    kind: DeviceKind = DeviceKind.ANDROID
    name: str = "Simulated phone"
    connected: bool = True
    identity: str = ""
    root_labels: dict[str, str] = field(default_factory=dict)


class FakeAdapter(DeviceAdapter):
    adapter_id = "fake"
    display_name = "Simulated devices"
    access_notes = "In-memory or local-folder data. No phone access."

    def __init__(
        self, devices: list[FakeDevice] | None = None, *, read_delay: float = 0.0, chunk_limit: int = 0
    ) -> None:
        self.devices = {d.device_id: d for d in devices or []}
        self.faults: list[Fault] = []
        self.read_log: list[str] = []  # one entry per open_read, for assertions
        self.read_delay = read_delay
        self.chunk_limit = chunk_limit

    @classmethod
    def from_directory(cls, folder: Path, device_id: str = "demo", **kwargs: Any) -> FakeAdapter:
        def build(path: Path) -> dict:
            tree: dict = {}
            for child in sorted(path.iterdir()):
                if child.is_symlink():
                    continue
                if child.is_dir():
                    tree[child.name] = build(child)
                else:
                    tree[child.name] = FakeFile(local_path=child, modified_time=child.stat().st_mtime)
            return tree

        return cls([FakeDevice(device_id, {"internal": build(Path(folder))}, name=Path(folder).name)], **kwargs)

    # -- helpers ---------------------------------------------------------
    def inject(self, path: str, kind: str, after_bytes: int = 0, times: int = 1) -> None:
        self.faults.append(Fault(path, kind, after_bytes, times))

    def set_connected(self, device_id: str, connected: bool) -> None:
        self.devices[device_id].connected = connected

    def _device(self, session: AdapterSession) -> FakeDevice:
        device = self.devices.get(session.descriptor.id)
        if device is None or not device.connected or session.closed:
            raise TransferError(ErrorCode.DEVICE_DISCONNECTED)
        return device

    def _node(self, session: AdapterSession, root_id: str, path: tuple[str, ...]) -> Any:
        node: Any = self._device(session).roots.get(root_id)
        for part in path:
            if not isinstance(node, dict) or part not in node:
                return None
            node = node[part]
        return node

    @staticmethod
    def _entry(root_id: str, path: tuple[str, ...], node: Any, name: str | None = None) -> SourceEntry:
        # Trees are dicts, so duplicate names are written "name\x00n" to mimic MTP.
        display = (name if name is not None else path[-1]).split("\x00")[0]
        ref = root_id + "://" + "/".join(path)
        parent = root_id + "://" + "/".join(path[:-1])
        shown = tuple(p.split("\x00")[0] for p in path)
        common: dict[str, Any] = dict(
            ref=ref, name=display, parent_ref=parent, root_id=root_id, path=shown, metadata={"key": path}
        )
        if isinstance(node, dict):
            return SourceEntry(is_directory=True, **common)
        size = node.actual_size() if node.reported_size is _UNSET else node.reported_size
        return SourceEntry(
            is_directory=False,
            size=size,
            modified_time=node.modified_time,
            available=node.available,
            unavailable_reason=node.unavailable_reason,
            **common,
        )

    @staticmethod
    def _key(entry: SourceEntry) -> tuple[str, ...]:
        key = entry.metadata.get("key")
        if key is not None:
            return tuple(key)
        _, _, rest = entry.ref.partition("://")
        return tuple(rest.split("/")) if rest else ()

    # -- contract --------------------------------------------------------
    def discover(self) -> list[DeviceDescriptor]:
        return [
            DeviceDescriptor(
                id=d.device_id,
                kind=d.kind,
                display_name=d.name,
                adapter_id=self.adapter_id,
                manufacturer="AWI",
                model="Simulator",
                identity=d.identity or d.device_id,
                status_message="Simulated device",
            )
            for d in self.devices.values()
            if d.connected
        ]

    def connect(self, device_id: str) -> AdapterSession:
        for descriptor in self.discover():
            if descriptor.id == device_id:
                return AdapterSession(uuid.uuid4().hex, descriptor)
        raise TransferError(ErrorCode.DEVICE_NOT_FOUND)

    def list_roots(self, session: AdapterSession) -> list[SourceRoot]:
        device = self._device(session)
        return [
            SourceRoot(
                id=alias,
                alias=alias,
                label=device.root_labels.get(alias, alias.replace("_", " ").title()),
                native_name=device.root_labels.get(alias, alias.replace("_", " ").title()),
                category="simulated",
                access_method="Simulation",
                access_scope="Simulated data only",
                ref=alias + "://",
            )
            for alias in device.roots
        ]

    def list_children(self, session: AdapterSession, parent: SourceEntry) -> Iterator[SourceEntry]:
        key = self._key(parent)
        for fault, remaining in self._matching("/".join(key), enumerate_only=True):
            self._raise(fault, remaining)
        node = self._node(session, parent.root_id, key)
        if not isinstance(node, dict):
            raise TransferError(ErrorCode.SOURCE_NOT_FOUND, source_ref=parent.ref)
        for name in list(node):
            yield self._entry(parent.root_id, (*key, name), node[name])

    def stat(self, session: AdapterSession, entry: SourceEntry) -> SourceEntry | None:
        key = self._key(entry)
        node = self._node(session, entry.root_id, key)
        if node is None or not key:
            return None
        return self._entry(entry.root_id, key, node)

    def open_read(self, session: AdapterSession, entry: SourceEntry) -> BinaryReadable:
        node = self._node(session, entry.root_id, self._key(entry))
        if not isinstance(node, FakeFile):
            raise TransferError(ErrorCode.SOURCE_NOT_FOUND, source_ref=entry.ref)
        if not node.available:
            raise TransferError(ErrorCode.SOURCE_UNAVAILABLE, node.unavailable_reason or None, source_ref=entry.ref)
        path = entry.relative_path
        self.read_log.append(path)
        return _FakeStream(self, session, node.open(), path)

    def _matching(self, path: str, *, enumerate_only: bool = False) -> Iterator[tuple[Fault, int]]:
        for fault in self.faults:
            wanted = "enum:" + path if enumerate_only else path
            if fault.path == wanted and fault.times != 0:
                yield fault, fault.times

    def _raise(self, fault: Fault, _remaining: int) -> None:
        if fault.times > 0:
            fault.times -= 1
        if fault.kind == "disconnect":
            for device in self.devices.values():
                device.connected = False
            raise TransferError(ErrorCode.DEVICE_DISCONNECTED)
        if fault.kind == "crash":
            raise SimulatedCrash(fault.path)
        codes = {
            "transient": ErrorCode.SOURCE_IO,
            "denied": ErrorCode.SOURCE_ACCESS_DENIED,
            "missing": ErrorCode.SOURCE_NOT_FOUND,
        }
        raise TransferError(codes[fault.kind], technical_message="injected fault")

    def get_capabilities(self, session: AdapterSession) -> DeviceCapabilities:
        return DeviceCapabilities(reports_size=True, reports_modified_time=True, stable_ids=True, reread=True)

    def disconnect(self, session: AdapterSession) -> None:
        session.closed = True

    def is_connected(self, session: AdapterSession) -> bool:
        device = self.devices.get(session.descriptor.id)
        return bool(device and device.connected and not session.closed)


class _FakeStream:
    def __init__(self, adapter: FakeAdapter, session: AdapterSession, inner: BinaryReadable, path: str) -> None:
        self._adapter, self._session, self._inner, self._path = adapter, session, inner, path
        self._count = 0
        self._ended = False

    def read(self, size: int) -> bytes:
        adapter = self._adapter
        adapter._device(self._session)  # raises if unplugged
        if self._ended:
            return b""
        if adapter.chunk_limit:
            size = min(size, adapter.chunk_limit)
        for fault, remaining in itertools.islice(adapter._matching(self._path), 1):
            if self._count >= fault.after_bytes:
                if fault.kind == "short":
                    if fault.times > 0:
                        fault.times -= 1
                    self._ended = True
                    return b""
                adapter._raise(fault, remaining)
            else:
                size = min(size, fault.after_bytes - self._count)
        if adapter.read_delay:
            time.sleep(adapter.read_delay)
        data = self._inner.read(size)
        self._count += len(data)
        return data

    def close(self) -> None:
        self._inner.close()


def demo_adapter(scratch: str | os.PathLike[str] | None = None) -> FakeAdapter:
    """A ready-made simulated phone for GUI demo mode."""
    media: dict = {
        "DCIM": {"Camera": {f"IMG_{i:04}.bin": FakeFile(size=(i % 7 + 1) * 300_000) for i in range(1, 41)}},
        "Download": {
            "notes – résumé 📷.txt": FakeFile(data="Unicode sample\n".encode() * 20),
            "zero-bytes.dat": FakeFile(data=b""),
            "CON.txt": FakeFile(data=b"reserved Windows name"),
            "trailing dot.": FakeFile(data=b"trailing dot"),
            "cloud-only.mov": FakeFile(
                size=10, available=False, unavailable_reason="Not downloaded to the phone (cloud-only)."
            ),
        },
        "Pictures": _sample_images(),
        "Empty folder": {},
    }
    removable: dict = {"Movies": {"large-video.bin": FakeFile(size=60 * 1024 * 1024)}}
    return FakeAdapter(
        [
            FakeDevice(
                "demo-phone",
                {"internal": media, "sdcard": removable},
                name="Demo Android Phone (simulated)",
                root_labels={"internal": "Internal shared storage", "sdcard": "SD card"},
            )
        ],
        read_delay=0.02,
        chunk_limit=256 * 1024,
    )


def _sample_images() -> dict:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return {}
    out: dict = {}
    for name, fmt, colour in (("red.jpg", "JPEG", "#b3261e"), ("green.png", "PNG", "#1e7d32")):
        image = Image.new("RGB", (640, 420), colour)
        ImageDraw.Draw(image).text((20, 20), name, fill="white")
        buffer = io.BytesIO()
        image.save(buffer, fmt)
        out[name] = FakeFile(data=buffer.getvalue())
    out["vector.svg"] = FakeFile(
        data=b'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200">'
        b'<rect width="300" height="200" fill="#1565c0"/><circle cx="150" cy="100" r="60" fill="#fff"/></svg>'
    )
    return out
