"""Read-only browse sources shown in the explorer: a phone root or a local folder."""

from __future__ import annotations

import hashlib
import os
import threading
from collections.abc import Callable
from pathlib import Path

from awi_transfer import DeviceSession, ErrorCode, SourceEntry, SourceRoot, TransferError
from awi_transfer.core.paths import long_path, sanitize_component


class DeviceSource:
    can_copy = True

    def __init__(
        self, session: DeviceSession, root: SourceRoot, start: SourceEntry | None = None, label: str = ""
    ) -> None:
        """``start`` makes a sub-folder act as the root of this source."""
        self.session, self.root, self.start = session, root, start
        self.key = f"{session.session_id}:{root.id}:{start.ref if start else ''}"
        self.label = label or root.label

    @property
    def title(self) -> str:
        return f"{self.session.device.display_name} › {self.label}"

    def root_entry(self) -> SourceEntry:
        return self.start or self.session.root_entry(self.root)

    def explorer_path(self, trail: list[SourceEntry]) -> str:
        """The path of the folder being viewed, in the form that can be saved as a location."""
        folder = trail[-1]
        local = self.session.adapter.local_path(self.session.handle, folder)
        if local is not None:
            return local
        parts = [self.session.device.display_name, self.root.native_name or self.root.label, *folder.path]
        return "This PC\\" + "\\".join(parts)

    def list_children(self, entry: SourceEntry) -> list[SourceEntry]:
        return self.session.list_children(entry)

    def fetch(
        self, entry: SourceEntry, cache: Path, cancel: threading.Event, progress: Callable[[int], None] | None = None
    ) -> Path:
        """Copy one item into the app cache for preview. The source is only read."""
        cache.mkdir(parents=True, exist_ok=True)
        identity = f"{self.key}|{entry.ref}|{entry.size}|{entry.modified_time}"
        suffix = f".{sanitize_component(entry.extension)}" if entry.extension else ""
        target = cache / (hashlib.sha256(identity.encode("utf-8", "replace")).hexdigest()[:32] + suffix)
        if target.exists():
            return target
        part = target.with_name(target.name + ".tmp")
        chunks = self.session.read_chunks(entry, 512 * 1024)
        received = 0
        try:
            with open(part, "wb") as handle:
                for block in chunks:
                    if cancel.is_set():
                        raise TransferError(ErrorCode.CANCELLED)
                    handle.write(block)
                    received += len(block)
                    if progress:
                        progress(received)
            os.replace(part, target)
        finally:
            chunks.close()
            part.unlink(missing_ok=True)
        return target


class LocalSource:
    can_copy = False

    def __init__(self, folder: Path, label: str) -> None:
        self.folder = Path(folder)
        self.key = f"local:{self.folder}"
        self.label = self.title = label

    def root_entry(self) -> SourceEntry:
        return SourceEntry(ref=str(self.folder), name=self.label, is_directory=True, root_id="local")

    def list_children(self, entry: SourceEntry) -> list[SourceEntry]:
        result = []
        with os.scandir(long_path(entry.ref)) as iterator:
            for child in iterator:
                if child.name.endswith(".awipart"):
                    continue
                try:
                    info = child.stat(follow_symlinks=False)
                    is_directory = child.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                result.append(
                    SourceEntry(
                        ref=os.path.join(entry.ref, child.name),
                        name=child.name,
                        is_directory=is_directory,
                        root_id="local",
                        path=(*entry.path, child.name),
                        size=None if is_directory else info.st_size,
                        modified_time=info.st_mtime,
                    )
                )
        return result

    def fetch(
        self, entry: SourceEntry, cache: Path, cancel: threading.Event, progress: Callable[[int], None] | None = None
    ) -> Path:
        return Path(long_path(entry.ref))
