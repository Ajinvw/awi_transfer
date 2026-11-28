"""Read-only device adapter contract.

There is deliberately no write, delete, move or rename method.
"""

from __future__ import annotations

import abc
import threading
from collections.abc import Iterator
from typing import Any, Protocol

from ..errors import ErrorCode, TransferError
from ..models import DeviceCapabilities, DeviceDescriptor, SourceEntry, SourceRoot


class BinaryReadable(Protocol):
    def read(self, size: int, /) -> bytes: ...
    def close(self) -> None: ...


class AdapterSession:
    """Adapter-private session state. One per connected device."""

    def __init__(self, session_id: str, descriptor: DeviceDescriptor) -> None:
        self.session_id = session_id
        self.descriptor = descriptor
        #: Serialises device I/O: MTP sessions are fragile under concurrent access.
        self.io_lock = threading.RLock()
        self.state: Any = None
        self.closed = False


class DeviceAdapter(abc.ABC):
    #: Unique, stable adapter identifier.
    adapter_id: str = ""
    display_name: str = ""
    #: Human description of required permissions and platform restrictions.
    access_notes: str = ""

    @abc.abstractmethod
    def discover(self) -> list[DeviceDescriptor]:
        """Return connected devices with basic metadata."""

    @abc.abstractmethod
    def connect(self, device_id: str) -> AdapterSession:
        """Open a session or raise TransferError with an actionable message."""

    @abc.abstractmethod
    def list_roots(self, session: AdapterSession) -> list[SourceRoot]: ...

    @abc.abstractmethod
    def list_children(self, session: AdapterSession, parent: SourceEntry) -> Iterator[SourceEntry]:
        """Enumerate exactly one directory level."""

    @abc.abstractmethod
    def open_read(self, session: AdapterSession, entry: SourceEntry) -> BinaryReadable:
        """Stream raw bytes; never load a whole file into memory."""

    @abc.abstractmethod
    def get_capabilities(self, session: AdapterSession) -> DeviceCapabilities: ...

    @abc.abstractmethod
    def disconnect(self, session: AdapterSession) -> None: ...

    @abc.abstractmethod
    def is_connected(self, session: AdapterSession) -> bool: ...

    def stat(self, session: AdapterSession, entry: SourceEntry) -> SourceEntry | None:
        """Fresh metadata for ``entry.ref``, or None if that id no longer resolves."""
        return None

    def local_path(self, session: AdapterSession, entry: SourceEntry) -> str | None:
        """The Windows path behind ``entry`` for file-system sources, else None."""
        return None

    @staticmethod
    def root_entry(root: SourceRoot) -> SourceEntry:
        return SourceEntry(ref=root.ref, name=root.label, is_directory=True, root_id=root.id, path=())

    def get_root(self, session: AdapterSession, root_id: str) -> SourceRoot:
        for root in self.list_roots(session):
            if root.id == root_id:
                return root
        raise TransferError(ErrorCode.SOURCE_NOT_FOUND, technical_message=f"root {root_id!r} not present")


def validate_adapter(adapter: object) -> None:
    """Reject malformed third-party plugins before any session is created."""
    if not isinstance(adapter, DeviceAdapter):
        raise TypeError("adapter must subclass DeviceAdapter")
    if not adapter.adapter_id or not isinstance(adapter.adapter_id, str):
        raise ValueError("adapter_id is required")
    if not adapter.access_notes:
        raise ValueError("adapter must document its source permissions in access_notes")
