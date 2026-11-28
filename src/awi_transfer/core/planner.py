"""Recursive manifest planning with relative-path reconstruction."""

from __future__ import annotations

import os
import shutil
import uuid
from collections import deque
from collections.abc import Callable, Sequence
from pathlib import Path

from ..adapters.base import AdapterSession, DeviceAdapter
from ..errors import ErrorCode, TransferError, classify_os_error
from ..models import ItemState, ManifestItem, PlanSummary, SourceEntry, TransferOptions
from ..storage import JobRepository
from .control import CancellationToken, source_call
from .paths import NameAllocator, long_path, safe_join

MAX_DEPTH = 128
BATCH = 500
#: Marks a folder whose contents could not be listed, so a retry can re-expand it.
ENUM_FAILED_NOTE = "enum-failed"


def entry_to_dict(entry: SourceEntry) -> dict:
    metadata = {k: v for k, v in entry.metadata.items() if isinstance(v, (str, int, float, bool, list, tuple))}
    return {
        "ref": entry.ref, "name": entry.name, "is_directory": entry.is_directory, "parent_ref": entry.parent_ref,
        "root_id": entry.root_id, "path": list(entry.path), "size": entry.size,
        "modified_time": entry.modified_time, "available": entry.available,
        "unavailable_reason": entry.unavailable_reason, "metadata": metadata,
    }  # fmt: skip


def entry_from_dict(data: dict) -> SourceEntry:
    return SourceEntry(**{**data, "path": tuple(data["path"])})


def nearest_existing(path: Path) -> Path:
    path = Path(os.path.abspath(path))
    while not path.exists() and path.parent != path:
        path = path.parent
    return path


def free_space(path: Path) -> int | None:
    try:
        return shutil.disk_usage(nearest_existing(path)).free
    except OSError:
        return None


def validate_destination(path: Path) -> Path:
    """Create the destination if needed and prove it is writable."""
    if not str(path).strip() or not Path(path).is_absolute():
        raise TransferError(ErrorCode.DEST_PATH_INVALID, "Choose an absolute destination folder.", file_path=str(path))
    absolute = Path(os.path.abspath(path))
    probe = os.path.join(long_path(absolute), f".awi-probe-{uuid.uuid4().hex}.tmp")
    try:
        os.makedirs(long_path(absolute), exist_ok=True)
        with open(probe, "xb"):
            pass
        os.remove(probe)
    except OSError as exc:
        raise classify_os_error(exc, str(absolute)) from exc
    return absolute


class Planner:
    def __init__(
        self,
        repo: JobRepository,
        adapter: DeviceAdapter,
        session: AdapterSession,
        options: TransferOptions,
        token: CancellationToken,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> None:
        self.repo, self.adapter, self.session = repo, adapter, session
        self.options, self.token = options, token
        self.on_progress = on_progress
        self.discovered = 0
        self._batch: list[ManifestItem] = []

    def list_children(self, entry: SourceEntry) -> list[SourceEntry]:
        """One directory level, retrying transient device errors."""
        for attempt in range(self.options.retry_count + 1):
            self.token.raise_if_cancelled()
            try:
                return source_call(
                    self.session, lambda: list(self.adapter.list_children(self.session, entry)), entry.ref
                )
            except TransferError as exc:
                if exc.code is ErrorCode.SOURCE_IO and not self.adapter.is_connected(self.session):
                    raise TransferError(ErrorCode.DEVICE_DISCONNECTED, technical_message=exc.technical_message) from exc
                if not exc.retryable or attempt >= self.options.retry_count:
                    raise
                self.token.sleep(self.options.retry_backoff * 2**attempt)
        raise AssertionError("unreachable")

    def plan(self, job_id: str, selection: Sequence[SourceEntry]) -> None:
        """Build the manifest. Raises (leaving the job unplanned) if the device is lost."""
        self.repo.clear_items(job_id)
        selected_refs = {(e.root_id, e.ref) for e in selection}
        covered: set[tuple[str, str]] = set()
        top = NameAllocator()
        # Shallowest first, so a selected folder absorbs separately selected descendants.
        for entry in sorted(selection, key=lambda e: len(e.path)):
            if (entry.root_id, entry.ref) in covered:
                continue
            covered.add((entry.root_id, entry.ref))
            name = top.allocate(entry.name, is_directory=entry.is_directory)
            self._walk(job_id, entry, name, entry.name, selected_refs, covered)
        self._flush()

    def expand(self, item: ManifestItem, folder: SourceEntry) -> None:
        """Re-enumerate a folder that failed during planning and add its contents."""
        self._walk(item.job_id, folder, item.dest_relative, item.relative_path, set(), set(), existing=item)
        self._flush()

    def _walk(
        self,
        job_id: str,
        start: SourceEntry,
        dest: str,
        relative: str,
        selected: set[tuple[str, str]],
        covered: set[tuple[str, str]],
        existing: ManifestItem | None = None,
    ) -> None:
        if not start.is_directory:
            self._add(job_id, start, dest, relative)
            return
        queue: deque[tuple[SourceEntry, str, str, int]] = deque([(start, dest, relative, 0)])
        while queue:
            folder, folder_dest, folder_rel, depth = queue.popleft()
            failure: TransferError | None = None
            children: list[SourceEntry] = []
            try:
                if depth >= MAX_DEPTH:
                    raise TransferError(ErrorCode.SOURCE_ACCESS_DENIED, "Folder tree is too deep.", retryable=False)
                children = self.list_children(folder)
            except TransferError as exc:
                if exc.code in (ErrorCode.CANCELLED, ErrorCode.DEVICE_DISCONNECTED, ErrorCode.DEVICE_LOCKED):
                    raise
                failure = exc
            if existing is not None and depth == 0:
                if failure is None:
                    self.repo.update_item(existing, state=ItemState.PENDING, error_code="", error_message="", note="")
            else:
                self._add(job_id, folder, folder_dest, folder_rel, failure=failure)
            names = NameAllocator()
            for child in children:
                key = (child.root_id, child.ref)
                if key in selected:
                    covered.add(key)
                child_dest = f"{folder_dest}/{names.allocate(child.name, is_directory=child.is_directory)}"
                child_rel = f"{folder_rel}/{child.name}"
                if child.is_directory:
                    queue.append((child, child_dest, child_rel, depth + 1))
                else:
                    self._add(job_id, child, child_dest, child_rel)

    def _add(
        self,
        job_id: str,
        entry: SourceEntry,
        dest: str,
        relative: str,
        failure: TransferError | None = None,
    ) -> None:
        item = ManifestItem(
            id=0, job_id=job_id, source_ref=entry.ref, root_id=entry.root_id, source_path=entry.path,
            relative_path=_storable(relative), dest_relative=dest, is_directory=entry.is_directory,
            size=None if entry.is_directory else entry.size, modified_time=entry.modified_time,
        )  # fmt: skip
        item.source_ref = _storable(item.source_ref)
        if dest.rpartition("/")[2] != relative.rpartition("/")[2]:
            item.note = f"renamed: '{_storable(entry.name)}' -> '{dest.rpartition('/')[2]}'"
        if failure is not None:
            item.state = ItemState.UNAVAILABLE
            item.error_code, item.error_message = failure.code.value, failure.user_message
            item.note = ENUM_FAILED_NOTE
        elif not entry.available:
            item.state = ItemState.UNAVAILABLE
            item.error_code = ErrorCode.SOURCE_UNAVAILABLE.value
            item.error_message = entry.unavailable_reason or TransferError(ErrorCode.SOURCE_UNAVAILABLE).user_message
        self._batch.append(item)
        self.discovered += 1
        if len(self._batch) >= BATCH:
            self._flush()
        if self.on_progress and (self.discovered % 25 == 0 or entry.is_directory):
            self.on_progress(self.discovered, relative)

    def _flush(self) -> None:
        self.repo.add_items(self._batch)
        self._batch = []


def _storable(text: str) -> str:
    """Replace lone surrogates, which SQLite and UTF-8 reports cannot hold."""
    return text.encode("utf-8", "replace").decode("utf-8")


def summarize(repo: JobRepository, job_id: str, destination: Path) -> PlanSummary:
    totals = repo.totals(job_id)
    conflicts = 0
    for item in repo.iter_items(job_id, states=[ItemState.PENDING, ItemState.INTERRUPTED]):
        if item.is_directory:
            continue
        try:
            conflicts += os.path.lexists(safe_join(destination, item.dest_relative))
        except (TransferError, OSError):
            pass
    return PlanSummary(
        files=totals["files"],
        folders=totals["folders"],
        known_bytes=totals["known_bytes"],
        unknown_size_files=totals["unknown_sizes"],
        unavailable=totals["unavailable"],
        renamed=totals["renamed"],
        existing_conflicts=conflicts,
        free_bytes=free_space(destination),
    )
