"""Public SDK facade: TransferManager, DeviceSession and TransferJob."""

from __future__ import annotations

import logging
import os
import sys
import time
import uuid
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import asdict
from pathlib import Path
from urllib.parse import unquote

from .adapters import AdapterSession, BinaryReadable, DeviceAdapter, DeviceRegistry
from .core import report as reports
from .core.control import CancellationToken, source_call
from .core.locks import FileLock
from .core.planner import (
    ENUM_FAILED_NOTE,
    Planner,
    entry_from_dict,
    entry_to_dict,
    free_space,
    summarize,
    validate_destination,
)
from .core.runner import ACCEPT_CHANGED_NOTE, CollisionResolver, StopJob, TransferRunner, reconcile, remove_part
from .core.verifier import CompareResult, compare_destination
from .errors import ErrorCode, TransferError
from .events import EventBus, EventType, JobEvent
from .locations import FolderAdapter, load_locations
from .models import (
    DeviceCapabilities,
    DeviceDescriptor,
    ItemState,
    JobProgress,
    JobState,
    ManifestItem,
    PlanSummary,
    SourceEntry,
    SourceRoot,
    TransferOptions,
    TransferResult,
)
from .models.job import RESUMABLE_JOB_STATES
from .storage import JobRecord, JobRepository

log = logging.getLogger("awi_transfer")


def default_data_dir() -> Path:
    if override := os.environ.get("AWI_TRANSFER_DATA_DIR"):
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "AWI Transfer"
    return Path.home() / ".local" / "share" / "awi-transfer"


def _refuse_destination_inside_source(session: DeviceSession, selection: list[SourceEntry], destination: Path) -> None:
    """Copying a folder into itself would never finish."""
    target = os.path.normcase(os.path.realpath(destination))
    for entry in selection:
        if not entry.is_directory:
            continue
        source = session.adapter.local_path(session.handle, entry)
        if source is None:
            continue
        base = os.path.normcase(os.path.realpath(source))
        if target == base or target.startswith(base.rstrip(os.sep) + os.sep):
            raise TransferError(
                ErrorCode.DEST_PATH_INVALID,
                "The destination is inside the folder being copied. Choose a folder somewhere else.",
                file_path=str(destination),
            )


class DeviceSession:
    """A connected device. Read-only."""

    def __init__(self, manager: TransferManager, adapter: DeviceAdapter, handle: AdapterSession) -> None:
        self._manager, self.adapter, self.handle = manager, adapter, handle

    def __enter__(self) -> DeviceSession:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @property
    def session_id(self) -> str:
        return self.handle.session_id

    @property
    def device(self) -> DeviceDescriptor:
        return self.handle.descriptor

    @property
    def connected(self) -> bool:
        return self.adapter.is_connected(self.handle)

    @property
    def capabilities(self) -> DeviceCapabilities:
        return source_call(self.handle, lambda: self.adapter.get_capabilities(self.handle))

    def list_roots(self) -> list[SourceRoot]:
        return source_call(self.handle, lambda: self.adapter.list_roots(self.handle))

    def root_entry(self, root: SourceRoot) -> SourceEntry:
        return self.adapter.root_entry(root)

    def list_children(self, parent: SourceEntry | SourceRoot) -> list[SourceEntry]:
        entry = self.root_entry(parent) if isinstance(parent, SourceRoot) else parent
        return source_call(self.handle, lambda: list(self.adapter.list_children(self.handle, entry)), entry.ref)

    def open_read(self, entry: SourceEntry) -> BinaryReadable:
        """Raw stream. Hold ``handle.io_lock`` around reads if sharing the device between threads."""
        return source_call(self.handle, lambda: self.adapter.open_read(self.handle, entry), entry.ref)

    def read_chunks(self, entry: SourceEntry, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        reader = self.open_read(entry)
        try:
            while block := source_call(self.handle, lambda: reader.read(chunk_size), entry.ref):
                yield block
        finally:
            with self.handle.io_lock:
                reader.close()

    def resolve(self, uri: str) -> SourceEntry:
        """Resolve e.g. ``android://internal/DCIM/Camera`` to a SourceEntry."""
        scheme, separator, rest = uri.partition("://")
        if not separator or scheme not in (self.device.kind.value, "device"):
            raise TransferError(ErrorCode.SOURCE_NOT_FOUND, technical_message=f"URI scheme does not match: {uri}")
        alias, *parts = [unquote(p) for p in rest.strip("/").split("/")]
        roots = self.list_roots()
        root = next((r for r in roots if alias in (r.alias, r.id)), None)
        if root is None:
            available = ", ".join(r.alias for r in roots)
            raise TransferError(ErrorCode.SOURCE_NOT_FOUND, technical_message=f"no root {alias!r}; have: {available}")
        current = self.root_entry(root)
        for part in parts:
            match = next((c for c in self.list_children(current) if c.name == part), None)
            if match is None:
                raise TransferError(ErrorCode.SOURCE_NOT_FOUND, technical_message=f"{part!r} not found in {uri}")
            current = match
        return current

    def close(self) -> None:
        self._manager._sessions.pop(self.session_id, None)
        if not self.handle.closed:
            self.adapter.disconnect(self.handle)
            self.handle.closed = True


class TransferJob:
    def __init__(self, manager: TransferManager, job_id: str, session: DeviceSession | None) -> None:
        self._manager = manager
        self.job_id = job_id
        self.session = session
        self.events = EventBus()
        self.token = CancellationToken()
        #: Used when the collision policy is ASK. Without one, existing files are skipped.
        self.collision_resolver: CollisionResolver | None = None
        self._progress = JobProgress(job_id, self.record.state)
        self.events.subscribe(self._track)

    def _track(self, event: JobEvent) -> None:
        if event.type is EventType.PROGRESS:
            self._progress = event.data["progress"]

    # -- read-only views --------------------------------------------------
    @property
    def repo(self) -> JobRepository:
        return self._manager.repository

    @property
    def record(self) -> JobRecord:
        record = self._manager.repository.get_job(self.job_id)
        if record is None:
            raise TransferError(ErrorCode.JOB_NOT_FOUND)
        return record

    @property
    def state(self) -> JobState:
        return self.record.state

    @property
    def options(self) -> TransferOptions:
        return TransferOptions.from_dict(self.record.options)

    @property
    def destination(self) -> Path:
        return Path(self.record.destination)

    @property
    def manifest(self) -> Iterator[ManifestItem]:
        return self.repo.iter_items(self.job_id)

    @property
    def progress(self) -> JobProgress:
        return self._progress

    def on_progress(self, callback: Callable[[JobProgress], None]) -> Callable[[], None]:
        def forward(event: JobEvent) -> None:
            if event.type is EventType.PROGRESS:
                callback(event.data["progress"])

        return self.events.subscribe(forward)

    # -- control (thread safe) --------------------------------------------
    def pause(self) -> None:
        """Pause at the next safe file boundary."""
        self.token.pause()

    def resume(self) -> None:
        """Release a pause. To restart a stopped job call run() again."""
        self.token.resume()

    def cancel(self) -> None:
        self.token.cancel()

    # -- work -------------------------------------------------------------
    def attach(self, session: DeviceSession, *, confirm_identity: bool = False) -> None:
        """Bind a (re)connected device, refusing to silently continue on a different phone."""
        self._check_identity(session.device, confirm_identity)
        if confirm_identity:
            self.repo.update_job(self.job_id, device=asdict(session.device))
        self.session = session

    def _check_identity(self, device: DeviceDescriptor, confirmed: bool) -> None:
        saved = self.record.device
        if confirmed:
            return
        same_hardware = (
            bool(saved.get("identity"))
            and saved.get("identity") == device.identity
            and saved.get("kind") == device.kind
            and saved.get("adapter_id") == device.adapter_id
        )
        if not same_hardware:
            raise TransferError(
                ErrorCode.DEVICE_IDENTITY_MISMATCH,
                f"This job was created for '{saved.get('display_name')}'. "
                f"The connected device '{device.display_name}' could not be confirmed as the same one.",
            )

    def _require_session(self) -> DeviceSession:
        if self.session is None or self.session.handle.closed:
            raise TransferError(ErrorCode.DEVICE_NOT_FOUND, "Connect the phone before running this job.")
        return self.session

    def _locked(self) -> FileLock:
        lock = FileLock(self._manager.lock_dir, f"job:{self.job_id}")
        if not lock.acquire():
            raise TransferError(ErrorCode.JOB_BUSY)
        return lock

    def _planner(self, session: DeviceSession) -> Planner:
        def report(count: int, current: str) -> None:
            self.events.emit(JobEvent(EventType.PLAN_PROGRESS, self.job_id, {"discovered": count, "current": current}))

        return Planner(self.repo, session.adapter, session.handle, self.options, self.token, report)

    def _plan_unlocked(self, session: DeviceSession) -> None:
        selection = [entry_from_dict(e) for e in self.record.selection]
        self.repo.update_job(self.job_id, state=JobState.PLANNING, planned=False, message="")
        self._planner(session).plan(self.job_id, selection)
        self.repo.update_job(self.job_id, state=JobState.READY, planned=True)

    def plan(self) -> PlanSummary:
        """Enumerate the selection into the persistent manifest (if not already done)."""
        session = self._require_session()
        lock = self._locked()
        try:
            if not self.record.planned:
                self.token.reset()
                try:
                    self._plan_unlocked(session)
                except TransferError as exc:
                    state = JobState.CANCELLED if exc.code is ErrorCode.CANCELLED else JobState.INTERRUPTED
                    self.repo.update_job(self.job_id, state=state, message=exc.user_message)
                    raise
        finally:
            lock.release()
        summary = self.summary()
        self.events.emit(JobEvent(EventType.PLAN_COMPLETE, self.job_id, {"summary": summary}))
        return summary

    def summary(self) -> PlanSummary:
        return summarize(self.repo, self.job_id, self.destination)

    def update_options(self, options: TransferOptions) -> None:
        self.repo.update_job(self.job_id, options=options.to_dict())

    def _check_space(self, options: TransferOptions) -> None:
        if options.allow_low_space:
            return
        remaining = sum(
            item.size or 0
            for item in self.repo.iter_items(self.job_id, states=[ItemState.PENDING, ItemState.INTERRUPTED])
            if not item.is_directory
        )
        free = free_space(self.destination)
        if free is not None and remaining > free:
            raise TransferError(
                ErrorCode.INSUFFICIENT_SPACE,
                technical_message=f"need at least {remaining} bytes, {free} free",
                file_path=str(self.destination),
            )

    def run(self, *, confirm_identity: bool = False) -> TransferResult:
        """Run or resume. Verified files are never recopied.

        Blocking. Raises TransferError only if the job cannot start; interruptions
        during the copy are reported in the returned result.
        """
        session = self._require_session()
        self._check_identity(session.device, confirm_identity)
        lock = self._locked()
        try:
            self.token.reset()
            return self._run_locked(session)
        finally:
            lock.release()

    def _run_locked(self, session: DeviceSession) -> TransferResult:
        options = self.options
        validate_destination(self.destination)
        record = self.record
        message, stopped = "", None
        try:
            if not record.planned:
                self._plan_unlocked(session)
            resumed = record.started_at is not None
            reconcile(self.repo, self.job_id, self.destination, check_verified=resumed)
            self._check_space(options)
            if record.started_at is None:
                self.repo.update_job(self.job_id, started_at=time.time())
            self.repo.add_event(self.job_id, "info", "Resumed." if resumed else "Started.")
            runner = TransferRunner(
                self.job_id, self.destination, options, self.repo, session.adapter, session.handle,
                self.events, self.token, self._manager.lock_dir, self.collision_resolver,
            )  # fmt: skip
            runner.run()
        except StopJob as stop:
            stopped, message = stop.state, stop.message
        except TransferError as exc:
            if exc.code is ErrorCode.CANCELLED:
                stopped, message = JobState.CANCELLED, "Cancelled. Verified files are kept; the job can be resumed."
            elif exc.code in (ErrorCode.DEVICE_DISCONNECTED, ErrorCode.DEVICE_LOCKED):
                stopped, message = JobState.INTERRUPTED, exc.user_message
            else:
                self.repo.update_job(self.job_id, state=JobState.PAUSED, message=exc.user_message)
                raise
        return self._finish(stopped, message)

    def _finish(self, stopped: JobState | None, message: str) -> TransferResult:
        totals = self.repo.totals(self.job_id)
        counts = self.repo.counts(self.job_id)
        if stopped is None:
            problems = counts["FAILED"] + counts["UNAVAILABLE"] + counts["NEEDS_RECHECK"] + totals["folder_problems"]
            if totals["unfinished"]:
                stopped, message = JobState.PAUSED, "Some items are still pending."
            else:
                stopped = JobState.COMPLETED_WITH_ERRORS if problems else JobState.COMPLETED
        done = stopped in (JobState.COMPLETED, JobState.COMPLETED_WITH_ERRORS)
        self.repo.update_job(self.job_id, state=stopped, message=message, completed_at=time.time() if done else None)
        self.repo.add_event(self.job_id, "info", f"Stopped with state {stopped.value}. {message}".strip())
        report_path = None
        try:
            report_path = str(self.export_report(self._manager.report_dir / f"{self.job_id}.json"))
        except OSError as exc:
            log.warning("automatic report failed: %s", exc)
        self.events.emit(JobEvent(EventType.JOB_STATE, self.job_id, {"state": stopped.value, "message": message}))
        result = self.result()
        result.report_path = report_path
        return result

    def result(self) -> TransferResult:
        record, totals = self.record, self.repo.totals(self.job_id)
        failed = [ItemState.FAILED, ItemState.UNAVAILABLE, ItemState.NEEDS_RECHECK]
        return TransferResult(
            job_id=self.job_id,
            status=record.state,
            counts=self.repo.counts(self.job_id),
            folders=totals["folders"],
            total_files=totals["files"],
            verified_bytes=totals["verified_bytes"],
            failures=list(self.repo.iter_items(self.job_id, states=failed)),
            skipped_items=list(self.repo.iter_items(self.job_id, states=[ItemState.SKIPPED])),
            started_at=record.started_at,
            completed_at=record.completed_at,
            message=record.message,
        )

    def retry_failed(self, item_ids: Iterable[int] | None = None) -> int:
        """Queue failed, unavailable and changed-destination items again. Call run() afterwards.

        With ``item_ids`` only those items are queued; others keep their state.
        """
        wanted = None if item_ids is None else set(item_ids)
        lock = self._locked()
        try:
            states = [ItemState.FAILED, ItemState.UNAVAILABLE, ItemState.NEEDS_RECHECK]
            count = 0
            for item in list(self.repo.iter_items(self.job_id, states=states)):
                if wanted is not None and item.id not in wanted:
                    continue
                if item.note == ENUM_FAILED_NOTE:
                    session = self._require_session()
                    folder = SourceEntry(
                        ref=item.source_ref, name=item.source_path[-1] if item.source_path else item.relative_path,
                        is_directory=True, root_id=item.root_id, path=item.source_path,
                    )  # fmt: skip
                    if not item.source_path:
                        folder = session.adapter.root_entry(session.adapter.get_root(session.handle, item.root_id))
                    self.token.reset()
                    self._planner(session).expand(item, folder)
                else:
                    note = item.note
                    if item.error_code == ErrorCode.SOURCE_CHANGED.value:
                        note = f"{note}; {ACCEPT_CHANGED_NOTE}" if note else ACCEPT_CHANGED_NOTE
                    self.repo.update_item(
                        item, state=ItemState.PENDING, retries=0, error_code="", error_message="", note=note
                    )
                count += 1
            if count:
                self.repo.update_job(self.job_id, state=JobState.PAUSED, completed_at=None, message="Retry queued.")
            return count
        finally:
            lock.release()

    def export_report(self, path: Path) -> Path:
        return reports.export_report(self.repo, self.job_id, Path(path))

    def compare_destination(self, *, deep: bool = True) -> list[CompareResult]:
        return compare_destination(self.repo, self.job_id, deep=deep)


class TransferManager:
    def __init__(
        self,
        data_dir: Path | str | None = None,
        adapters: Sequence[DeviceAdapter] | None = None,
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.lock_dir = self.data_dir / "locks"
        self.report_dir = self.data_dir / "reports"
        self.repository = JobRepository(self.data_dir / "jobs.sqlite3")
        self.registry = DeviceRegistry()
        if adapters is None:
            self.registry.load_default()
            self.registry.register(FolderAdapter(lambda: load_locations(self.repository)))
        else:
            for adapter in adapters:
                self.registry.register(adapter)
        self._sessions: dict[str, DeviceSession] = {}

    def __enter__(self) -> TransferManager:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        for session in list(self._sessions.values()):
            try:
                session.close()
            except Exception:
                log.exception("disconnect failed")
        self.repository.close()

    # -- devices ----------------------------------------------------------
    def discover_devices(self) -> list[DeviceDescriptor]:
        devices: list[DeviceDescriptor] = []
        for adapter in self.registry.adapters.values():
            try:
                devices.extend(adapter.discover())
                if self.registry.load_errors.get(adapter.adapter_id, "").startswith("discovery failed"):
                    del self.registry.load_errors[adapter.adapter_id]
            except Exception as exc:
                self.registry.load_errors[adapter.adapter_id] = f"discovery failed: {exc}"
                log.warning("discovery failed for %s: %s", adapter.adapter_id, exc)
        return devices

    def connect(self, device_id: str) -> DeviceSession:
        for adapter in self.registry.adapters.values():
            if any(d.id == device_id for d in adapter.discover()):
                handle = adapter.connect(device_id)
                session = DeviceSession(self, adapter, handle)
                self._sessions[session.session_id] = session
                return session
        raise TransferError(ErrorCode.DEVICE_NOT_FOUND)

    # -- jobs -------------------------------------------------------------
    def create_job(
        self,
        source: SourceEntry | SourceRoot | Sequence[SourceEntry],
        destination: Path | str,
        options: TransferOptions | None = None,
        session: DeviceSession | None = None,
    ) -> TransferJob:
        """Persist a new job. ``session`` may be omitted when exactly one device is connected."""
        if session is None:
            if len(self._sessions) != 1:
                raise ValueError("pass session= when zero or several devices are connected")
            session = next(iter(self._sessions.values()))
        if isinstance(source, SourceRoot):
            selection = [session.root_entry(source)]
        elif isinstance(source, SourceEntry):
            selection = [source]
        else:
            selection = list(source)
        if not selection:
            raise ValueError("nothing selected")
        _refuse_destination_inside_source(session, selection, Path(destination))
        target = validate_destination(Path(destination))
        job_id = uuid.uuid4().hex
        self.repository.create_job(
            job_id,
            str(target),
            (options or TransferOptions()).to_dict(),
            asdict(session.device),
            [entry_to_dict(e) for e in selection],
        )
        return TransferJob(self, job_id, session)

    def load_job(self, job_id: str, session: DeviceSession | None = None) -> TransferJob:
        """Reopen a job. The device identity is checked when it runs."""
        if self.repository.get_job(job_id) is None:
            raise TransferError(ErrorCode.JOB_NOT_FOUND)
        return TransferJob(self, job_id, session)

    def list_jobs(self) -> list[JobRecord]:
        return self.repository.list_jobs()

    def resumable_jobs(self) -> list[JobRecord]:
        return [j for j in self.list_jobs() if j.state in RESUMABLE_JOB_STATES]

    def recover_interrupted_jobs(self) -> list[str]:
        """Call at startup: mark jobs left running by a crash and clear their partial files."""
        recovered = []
        for job in self.list_jobs():
            if job.state not in (JobState.RUNNING, JobState.PLANNING, JobState.PAUSED):
                continue
            lock = FileLock(self.lock_dir, f"job:{job.id}")
            if not lock.acquire():
                continue  # still running in another process
            try:
                reconcile(self.repository, job.id, Path(job.destination), check_verified=False)
                if job.state in (JobState.RUNNING, JobState.PLANNING):
                    self.repository.update_job(
                        job.id,
                        state=JobState.INTERRUPTED,
                        message="The application closed during the transfer.",
                    )
                    recovered.append(job.id)
            finally:
                lock.release()
        return recovered

    def delete_job(self, job_id: str) -> None:
        """Remove a job from history, with its partial files and automatic report. Copied files stay."""
        job = self.load_job(job_id)
        lock = job._locked()
        try:
            for item in self.repository.iter_items(job_id):
                if item.part_path:
                    remove_part(job.destination, item)
            self.repository.delete_job(job_id)
            (self.report_dir / f"{job_id}.json").unlink(missing_ok=True)
        finally:
            lock.release()
