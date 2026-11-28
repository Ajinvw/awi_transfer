"""Per-file streaming copy: temporary file, verify, atomic commit, checkpoint."""

from __future__ import annotations

import hashlib
import logging
import os
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

from ..adapters.base import AdapterSession, DeviceAdapter
from ..errors import JOB_STOPPING_CODES, ErrorCode, TransferError, classify_os_error
from ..events import EventBus, EventType, JobEvent
from ..models import (
    CollisionPolicy,
    ItemState,
    JobProgress,
    JobState,
    ManifestItem,
    SourceEntry,
    TransferOptions,
    VerifyMode,
)
from ..storage import JobRepository
from .control import CancellationToken, source_call
from .locks import FileLock
from .paths import PART_SUFFIX, display_path, is_within, long_path, numbered, safe_join
from .verifier import check_destination, sha256_file

log = logging.getLogger("awi_transfer.runner")

#: Called when the policy is ASK. Must return SKIP, OVERWRITE or RENAME.
CollisionResolver = Callable[[ManifestItem, str], CollisionPolicy]

ACCEPT_CHANGED_NOTE = "accept-current-version"
PROGRESS_INTERVAL = 0.1
#: Waits between rename attempts while another program briefly holds the new file.
COMMIT_RETRY_DELAYS = (0.05, 0.1, 0.25, 0.5, 1.0)


class StopJob(Exception):
    def __init__(self, state: JobState, message: str) -> None:
        super().__init__(message)
        self.state, self.message = state, message


class _Skip(Exception):
    def __init__(self, path: str, reason: str) -> None:
        self.path, self.reason = path, reason


def part_name(job_id: str, item_id: int) -> str:
    return f".awi-{job_id[:8]}-{item_id}{PART_SUFFIX}"


def remove_part(destination: Path, item: ManifestItem) -> None:
    """Delete this item's own partial file, and nothing else."""
    if not item.part_path or os.path.basename(item.part_path) != part_name(item.job_id, item.id):
        return
    if not is_within(destination, item.part_path):
        return
    try:
        os.remove(long_path(item.part_path))
    except FileNotFoundError:
        pass
    except OSError as exc:
        log.warning("could not remove partial file: %s", exc)


def reconcile(repo: JobRepository, job_id: str, destination: Path, *, check_verified: bool) -> None:
    """Bring the journal in line with the disk after a crash or restart."""
    stale = [ItemState.COPYING, ItemState.VERIFYING, ItemState.RETRY_WAIT, ItemState.INTERRUPTED]
    for item in repo.iter_items(job_id, states=stale):
        committed = (
            item.state is ItemState.VERIFYING
            and item.sha256
            and item.final_path
            and item.part_path
            and not os.path.exists(long_path(item.part_path))
            and check_destination(item, deep=True) == "ok"
        )
        if committed:  # crashed between the rename and the journal update
            repo.update_item(
                item,
                state=ItemState.VERIFIED,
                part_path="",
                committed_mtime=os.stat(long_path(item.final_path)).st_mtime,
            )
            continue
        remove_part(destination, item)
        repo.update_item(item, state=ItemState.INTERRUPTED, part_path="", bytes_copied=0, sha256="", final_path="")
    if not check_verified:
        return
    for item in repo.iter_items(job_id, states=[ItemState.VERIFIED]):
        if item.is_directory:
            if item.final_path and not os.path.isdir(long_path(item.final_path)):
                repo.update_item(item, state=ItemState.PENDING)
            continue
        status = check_destination(item, deep=False)
        if status != "ok":
            repo.update_item(
                item,
                state=ItemState.NEEDS_RECHECK,
                error_code=ErrorCode.VERIFY_HASH_MISMATCH.value,
                error_message=f"The destination changed after transfer ({status.replace('_', ' ')}).",
            )


class TransferRunner:
    def __init__(
        self,
        job_id: str,
        destination: Path,
        options: TransferOptions,
        repo: JobRepository,
        adapter: DeviceAdapter,
        session: AdapterSession,
        events: EventBus,
        token: CancellationToken,
        lock_dir: Path,
        resolver: CollisionResolver | None = None,
    ) -> None:
        self.job_id, self.destination, self.options = job_id, destination, options
        self.repo, self.adapter, self.session = repo, adapter, session
        self.events, self.token, self.lock_dir, self.resolver = events, token, lock_dir, resolver
        self.capabilities = source_call(session, lambda: adapter.get_capabilities(session))
        self.progress = JobProgress(job_id, JobState.RUNNING)
        self._listing_cache: tuple[str, dict[str, SourceEntry]] | None = None
        self._samples: deque[tuple[float, int]] = deque()
        self._streamed = 0
        self._started = time.monotonic()
        self._last_emit = 0.0
        self._transient_streak = 0

    # -- events ----------------------------------------------------------
    def emit(self, kind: EventType, **data: object) -> None:
        self.events.emit(JobEvent(kind, self.job_id, data))

    def journal(self, level: str, message: str) -> None:
        self.repo.add_event(self.job_id, level, message)
        self.emit(EventType.LOG, level=level, message=message)

    def _set_item(self, item: ManifestItem, state: ItemState, **fields: object) -> None:
        self.repo.update_item(item, state=state, **fields)
        self.emit(
            EventType.ITEM_STATE,
            item_id=item.id,
            path=item.relative_path,
            state=state.value,
            error_code=item.error_code,
            message=item.error_message,
        )

    def _set_job(self, state: JobState, message: str = "") -> None:
        self.repo.update_job(self.job_id, state=state, message=message)
        self.progress.state = state
        self.emit(EventType.JOB_STATE, state=state.value, message=message)

    def _report_progress(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_emit < PROGRESS_INTERVAL:
            return
        self._last_emit = now
        self._samples.append((now, self._streamed))
        while len(self._samples) > 2 and now - self._samples[0][0] > 5:
            self._samples.popleft()
        first = self._samples[0]
        p = self.progress
        p.speed_bps = (self._streamed - first[1]) / (now - first[0]) if now > first[0] else 0.0
        p.elapsed = now - self._started
        remaining = p.total_bytes - p.done_bytes - p.current_bytes
        p.eta = max(0.0, remaining / p.speed_bps) if p.speed_bps > 0 and not p.unknown_size_files else None
        self.emit(EventType.PROGRESS, progress=JobProgress(**vars(p)))

    def _init_totals(self) -> None:
        p = self.progress
        for item in self.repo.iter_items(self.job_id):
            if item.is_directory:
                continue
            p.total_files += 1
            if item.state is ItemState.UNAVAILABLE:
                p.done_files += 1
                continue
            p.total_bytes += item.size or 0
            p.unknown_size_files += item.size is None
            if item.state in (ItemState.VERIFIED, ItemState.SKIPPED, ItemState.FAILED, ItemState.NEEDS_RECHECK):
                p.done_files += 1
                p.done_bytes += item.size or 0

    # -- main loop -------------------------------------------------------
    def run(self) -> None:
        """Process every runnable item. Raises StopJob if the job must stop early."""
        self._init_totals()
        self._set_job(JobState.RUNNING)
        runnable = [ItemState.PENDING, ItemState.INTERRUPTED, ItemState.RETRY_WAIT]
        for item in self.repo.iter_items(self.job_id, states=runnable):
            self.token.wait_while_paused(
                lambda: self._set_job(JobState.PAUSED, "Paused by user."), lambda: self._set_job(JobState.RUNNING)
            )
            if item.is_directory:
                self._make_directory(item)
            else:
                self._transfer(item)

    def _make_directory(self, item: ManifestItem) -> None:
        try:
            path = safe_join(self.destination, item.dest_relative)
            try:
                os.makedirs(path, exist_ok=True)
            except FileExistsError as exc:
                raise TransferError(ErrorCode.DEST_CONFLICT, "A file exists where a folder is needed.") from exc
        except OSError as exc:
            self._fail_directory(item, classify_os_error(exc, item.dest_relative))
        except TransferError as exc:
            self._fail_directory(item, exc)
        else:
            self._set_item(item, ItemState.VERIFIED, final_path=display_path(path), error_code="", error_message="")

    def _fail_directory(self, item: ManifestItem, error: TransferError) -> None:
        stop = error.code in JOB_STOPPING_CODES
        self._set_item(
            item,
            ItemState.INTERRUPTED if stop else ItemState.FAILED,
            error_code=error.code.value,
            error_message=error.user_message,
        )
        self.journal("error", f"Folder {item.relative_path}: {error}")
        if stop:
            raise StopJob(JobState.PAUSED, error.user_message)

    def _transfer(self, item: ManifestItem) -> None:
        p = self.progress
        p.current_item_id, p.current_file = item.id, item.relative_path
        p.current_bytes, p.current_size, p.phase = 0, item.size, "copying"
        self._report_progress(force=True)
        planned_size = item.size or 0
        attempt = 0
        decision: dict[str, CollisionPolicy] = {}
        while True:
            try:
                self._copy_once(item, decision)
                self._transient_streak = 0
                break
            except _Skip as skip:
                self._set_item(
                    item,
                    ItemState.SKIPPED,
                    final_path="",
                    error_code="",
                    error_message="",
                    note=_join(item.note, skip.reason),
                )
                break
            except TransferError as exc:
                error = exc
            except OSError as exc:
                error = classify_os_error(exc, item.dest_relative)
            except Exception as exc:
                log.exception("unexpected failure")
                error = TransferError(ErrorCode.UNKNOWN, technical_message=f"{type(exc).__name__}: {exc}")
            p.current_bytes = 0
            remove_part(self.destination, item)

            if error.code is ErrorCode.CANCELLED:
                self._set_item(item, ItemState.PENDING, part_path="", bytes_copied=0, sha256="", final_path="")
                raise error
            if error.code.value.startswith(("SOURCE_", "VERIFY_")) and not self.adapter.is_connected(self.session):
                error = TransferError(ErrorCode.DEVICE_DISCONNECTED, technical_message=error.technical_message)

            details = dict(
                error_code=error.code.value, error_message=error.user_message,
                part_path="", bytes_copied=0, sha256="", final_path="",
            )  # fmt: skip
            self.journal("error", f"{item.relative_path}: {error}")
            if error.code in JOB_STOPPING_CODES:
                self._set_item(item, ItemState.INTERRUPTED, **details)
                state = JobState.PAUSED if error.code is ErrorCode.DEST_DISK_FULL else JobState.INTERRUPTED
                raise StopJob(state, error.user_message)
            if error.retryable and attempt < self.options.retry_count:
                delay = self.options.retry_backoff * 2**attempt
                attempt += 1
                self._set_item(item, ItemState.RETRY_WAIT, retries=item.retries + 1, **details)
                self.emit(
                    EventType.RETRY,
                    item_id=item.id,
                    attempt=attempt,
                    delay=delay,
                    error_code=error.code.value,
                    message=error.user_message,
                )
                self.journal(
                    "warning", f"{item.relative_path}: retry {attempt}/{self.options.retry_count} in {delay:g}s"
                )
                try:
                    self.token.sleep(delay)
                except TransferError:
                    self._set_item(item, ItemState.PENDING)
                    raise
                continue
            final = ItemState.UNAVAILABLE if error.code is ErrorCode.SOURCE_UNAVAILABLE else ItemState.FAILED
            self._set_item(item, final, **details)
            self._transient_streak = self._transient_streak + 1 if error.code is ErrorCode.SOURCE_IO else 0
            if self._transient_streak >= self.options.disconnect_threshold:
                raise StopJob(
                    JobState.INTERRUPTED,
                    "Several files in a row failed to read. Reconnect the phone, then retry the failed files.",
                )
            if not self.options.continue_on_error:
                raise StopJob(JobState.PAUSED, f"Stopped after an error: {error.user_message}")
            break
        p.done_files += 1
        p.done_bytes += planned_size
        p.current_bytes, p.phase, p.current_item_id = 0, "", None
        self._report_progress(force=True)

    # -- source ----------------------------------------------------------
    def locate(self, item: ManifestItem) -> SourceEntry:
        """Find the item again. Object ids may change between sessions, names guard against mix-ups."""
        probe = SourceEntry(
            ref=item.source_ref, name=item.source_path[-1] if item.source_path else "",
            is_directory=item.is_directory, root_id=item.root_id, path=item.source_path,
        )  # fmt: skip
        try:
            found = source_call(self.session, lambda: self.adapter.stat(self.session, probe), item.source_ref)
        except TransferError as exc:
            if exc.code not in (ErrorCode.SOURCE_NOT_FOUND, ErrorCode.SOURCE_IO):
                raise
            found = None
        if found is not None and found.name == probe.name and found.is_directory == item.is_directory:
            if not found.path or found.path == item.source_path:
                return found
        return self._resolve_by_path(item)

    def _children_by_name(self, folder: SourceEntry) -> dict[str, SourceEntry]:
        if self._listing_cache and self._listing_cache[0] == folder.ref:
            return self._listing_cache[1]
        entries = source_call(self.session, lambda: list(self.adapter.list_children(self.session, folder)), folder.ref)
        by_name: dict[str, SourceEntry] = {}
        for entry in entries:
            by_name.setdefault(entry.name, entry)
        self._listing_cache = (folder.ref, by_name)
        return by_name

    def _resolve_by_path(self, item: ManifestItem) -> SourceEntry:
        with self.session.io_lock:
            root = self.adapter.get_root(self.session, item.root_id)
        current = self.adapter.root_entry(root)
        for name in item.source_path:
            child = self._children_by_name(current).get(name)
            if child is None:
                raise TransferError(ErrorCode.SOURCE_NOT_FOUND, source_ref=item.source_ref)
            current = child
        return current

    def _read_source(self, entry: SourceEntry, sink: Callable[[bytes], None]) -> int:
        reader = source_call(self.session, lambda: self.adapter.open_read(self.session, entry), entry.ref)
        total = 0
        try:
            while True:
                self.token.raise_if_cancelled()
                block = source_call(self.session, lambda: reader.read(self.options.chunk_size), entry.ref)
                if not block:
                    return total
                total += len(block)
                sink(block)
        finally:
            try:
                with self.session.io_lock:
                    reader.close()
            except Exception as exc:
                log.warning("source close failed: %s", exc)

    # -- one attempt -----------------------------------------------------
    def _choose_target(self, item: ManifestItem, decision: dict[str, CollisionPolicy]) -> tuple[str, bool, FileLock]:
        """Return (final path, overwrite allowed, held reservation)."""
        wanted = safe_join(self.destination, item.dest_relative)
        overwrite = False
        if os.path.lexists(wanted):
            policy = decision.get("policy") or self.options.collision_policy
            if policy is CollisionPolicy.ASK:
                if self.resolver is None:
                    raise _Skip(wanted, "skipped: destination exists (no resolver, safe default)")
                policy = CollisionPolicy(self.resolver(item, display_path(wanted)))
                self.token.raise_if_cancelled()
                if policy is CollisionPolicy.ASK:
                    policy = CollisionPolicy.SKIP
            decision["policy"] = policy
            if policy is CollisionPolicy.SKIP:
                raise _Skip(wanted, "skipped: destination exists")
            if policy is CollisionPolicy.OVERWRITE:
                if os.path.isdir(wanted):
                    raise TransferError(ErrorCode.DEST_CONFLICT, "A folder exists where this file should go.")
                overwrite = True
        if decision.get("policy") is CollisionPolicy.RENAME:
            folder, name = os.path.split(wanted)
            candidate, number = wanted, 2
            while True:
                if not os.path.lexists(candidate):
                    lock = FileLock(self.lock_dir, candidate)
                    if lock.acquire():
                        return candidate, False, lock
                candidate = os.path.join(folder, numbered(name, number))
                number += 1
        lock = FileLock(self.lock_dir, wanted)
        if not lock.acquire():
            raise TransferError(ErrorCode.DEST_BUSY, file_path=display_path(wanted))
        return wanted, overwrite, lock

    def _copy_once(self, item: ManifestItem, decision: dict[str, CollisionPolicy]) -> None:
        entry = self.locate(item)
        if not entry.available:
            raise TransferError(ErrorCode.SOURCE_UNAVAILABLE, entry.unavailable_reason or None, retryable=False)
        if ACCEPT_CHANGED_NOTE in item.note:
            self.repo.update_item(item, size=entry.size, modified_time=entry.modified_time)
        elif _changed(item, entry):
            raise TransferError(ErrorCode.SOURCE_CHANGED, retryable=False)

        final, overwrite, lock = self._choose_target(item, decision)
        try:
            self._copy_to(item, entry, final, overwrite, decision)
        finally:
            lock.release()

    def _copy_to(
        self,
        item: ManifestItem,
        entry: SourceEntry,
        final: str,
        overwrite: bool,
        decision: dict[str, CollisionPolicy],
    ) -> None:
        folder = os.path.dirname(final)
        os.makedirs(folder, exist_ok=True)
        part = os.path.join(folder, part_name(self.job_id, item.id))
        self._set_item(
            item, ItemState.COPYING, part_path=display_path(part), final_path=display_path(final),
            bytes_copied=0, sha256="", error_code="", error_message="",
        )  # fmt: skip
        if os.path.lexists(part):
            os.remove(part)

        digest = hashlib.sha256()
        p = self.progress
        p.current_bytes, p.phase, p.current_size = 0, "copying", entry.size
        with open(part, "xb") as handle:

            def sink(block: bytes) -> None:
                try:
                    handle.write(block)
                except OSError as exc:
                    raise classify_os_error(exc, display_path(final)) from exc
                digest.update(block)
                p.current_bytes += len(block)
                self._streamed += len(block)
                self._report_progress()

            received = self._read_source(entry, sink)
            handle.flush()
            os.fsync(handle.fileno())
        checksum = digest.hexdigest()
        self._set_item(item, ItemState.VERIFYING, bytes_copied=received, sha256=checksum)
        p.phase = "verifying"
        self._report_progress(force=True)
        self._verify(item, entry, part, received, checksum)

        if self.options.preserve_timestamps and entry.modified_time is not None:
            try:
                os.utime(part, (entry.modified_time, entry.modified_time))
            except (OSError, OverflowError, ValueError):
                self.repo.update_item(item, note=_join(item.note, "timestamp not preserved"))
        elif entry.modified_time is None:
            self.repo.update_item(item, note=_join(item.note, "source timestamp unavailable"))
        committed_mtime = os.stat(part).st_mtime
        self.repo.update_item(item, committed_mtime=committed_mtime)
        self._commit(part, final, overwrite)
        if display_path(final) != display_path(safe_join(self.destination, item.dest_relative)):
            self.repo.update_item(item, note=_join(item.note, f"kept both: saved as '{os.path.basename(final)}'"))
        self._set_item(item, ItemState.VERIFIED, part_path="", error_code="", error_message="")

    def _verify(self, item: ManifestItem, entry: SourceEntry, part: str, received: int, checksum: str) -> None:
        if entry.size is not None and received != entry.size:
            raise TransferError(
                ErrorCode.VERIFY_SIZE_MISMATCH,
                technical_message=f"received {received} bytes, source reported {entry.size}",
            )
        written = os.path.getsize(part)
        if written != received:
            raise TransferError(
                ErrorCode.VERIFY_SIZE_MISMATCH, technical_message=f"disk {written} != received {received}"
            )
        if sha256_file(part, self.options.chunk_size, self.token.raise_if_cancelled) != checksum:
            raise TransferError(ErrorCode.VERIFY_HASH_MISMATCH)
        if self.options.verify is VerifyMode.HIGH:
            if not self.capabilities.reread:
                self.repo.update_item(item, note=_join(item.note, "source re-read not supported by this adapter"))
                return
            self.progress.phase = "re-reading source"
            self._report_progress(force=True)
            second = hashlib.sha256()
            self._read_source(entry, second.update)
            if second.hexdigest() != checksum:
                raise TransferError(
                    ErrorCode.VERIFY_HASH_MISMATCH, "Two reads of the file from the phone returned different data."
                )

    def _commit(self, part: str, final: str, overwrite: bool) -> None:
        """Atomic same-volume rename that never overwrites unless the policy allows it."""
        if os.path.islink(final) or os.path.isjunction(final):
            raise TransferError(ErrorCode.DEST_PATH_INVALID, "The destination became a link.")
        try:
            if overwrite:
                _when_released(lambda: os.replace(part, final))
            elif os.name == "nt":
                _when_released(lambda: os.rename(part, final))  # fails if the target exists
            else:
                os.link(part, final)
                os.remove(part)
        except FileExistsError as exc:
            # Appeared while copying: retry so that the collision policy is applied.
            raise TransferError(ErrorCode.DEST_BUSY, "A file appeared at the destination during the copy.") from exc


def _when_released(rename: Callable[[], None]) -> None:
    """Antivirus and indexers can hold a just-written file for a moment (WinError 5 or 32)."""
    for delay in COMMIT_RETRY_DELAYS:
        try:
            rename()
            return
        except PermissionError:
            time.sleep(delay)
    rename()  # still blocked: report the real error


def _changed(item: ManifestItem, entry: SourceEntry) -> bool:
    if item.size is not None and entry.size is not None and item.size != entry.size:
        return True
    return (
        item.modified_time is not None
        and entry.modified_time is not None
        and abs(item.modified_time - entry.modified_time) > 2
    )


def _join(note: str, extra: str) -> str:
    if not extra or extra in note:
        return note
    return f"{note}; {extra}" if note else extra
