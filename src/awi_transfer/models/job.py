from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class VerifyMode(StrEnum):
    #: SHA-256 while streaming, destination re-read and compare before commit.
    STANDARD = "standard"
    #: Standard plus a second source read, where the adapter supports it.
    HIGH = "high"


class CollisionPolicy(StrEnum):
    ASK = "ask"
    SKIP = "skip"
    OVERWRITE = "overwrite"
    RENAME = "rename"


class ItemState(StrEnum):
    PENDING = "PENDING"
    COPYING = "COPYING"
    VERIFYING = "VERIFYING"
    VERIFIED = "VERIFIED"
    RETRY_WAIT = "RETRY_WAIT"
    INTERRUPTED = "INTERRUPTED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    UNAVAILABLE = "UNAVAILABLE"
    NEEDS_RECHECK = "NEEDS_RECHECK"


TERMINAL_ITEM_STATES = frozenset(
    {ItemState.VERIFIED, ItemState.FAILED, ItemState.SKIPPED, ItemState.UNAVAILABLE, ItemState.NEEDS_RECHECK}
)
RUNNABLE_ITEM_STATES = (ItemState.PENDING, ItemState.INTERRUPTED, ItemState.RETRY_WAIT)


class JobState(StrEnum):
    PLANNING = "PLANNING"
    READY = "READY"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    INTERRUPTED = "INTERRUPTED"  # waiting for device
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_ERRORS = "COMPLETED_WITH_ERRORS"


RESUMABLE_JOB_STATES = frozenset(
    {JobState.PLANNING, JobState.READY, JobState.RUNNING, JobState.PAUSED, JobState.INTERRUPTED, JobState.CANCELLED}
)


@dataclass
class TransferOptions:
    verify: VerifyMode = VerifyMode.STANDARD
    retry_count: int = 3
    retry_backoff: float = 1.0  # seconds; doubles per attempt
    chunk_size: int = 1024 * 1024
    collision_policy: CollisionPolicy = CollisionPolicy.ASK
    preserve_timestamps: bool = True
    continue_on_error: bool = True
    #: Consecutive files exhausting transient retries before the job pauses.
    disconnect_threshold: int = 3
    #: Explicit user override of the insufficient-space block.
    allow_low_space: bool = False

    def __post_init__(self) -> None:
        self.verify = VerifyMode(self.verify)
        self.collision_policy = CollisionPolicy(self.collision_policy)
        if not 4096 <= self.chunk_size <= 16 * 1024 * 1024:
            raise ValueError("chunk_size must be between 4 KiB and 16 MiB")
        if self.retry_count < 0 or self.retry_backoff < 0 or self.disconnect_threshold < 1:
            raise ValueError("invalid retry settings")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TransferOptions:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class ManifestItem:
    id: int
    job_id: str
    source_ref: str
    root_id: str
    source_path: tuple[str, ...]  # original names from the root
    relative_path: str  # original selection-relative path
    dest_relative: str  # Windows-safe relative destination path
    is_directory: bool
    size: int | None
    modified_time: float | None
    state: ItemState = ItemState.PENDING
    bytes_copied: int = 0
    sha256: str = ""
    retries: int = 0
    error_code: str = ""
    error_message: str = ""
    final_path: str = ""
    part_path: str = ""
    committed_mtime: float | None = None
    note: str = ""


@dataclass
class PlanSummary:
    files: int = 0
    folders: int = 0
    known_bytes: int = 0
    unknown_size_files: int = 0
    unavailable: int = 0
    renamed: int = 0
    existing_conflicts: int = 0
    free_bytes: int | None = None

    @property
    def is_estimate(self) -> bool:
        return self.unknown_size_files > 0

    @property
    def insufficient_space(self) -> bool:
        return self.free_bytes is not None and self.known_bytes > self.free_bytes


@dataclass
class JobProgress:
    job_id: str
    state: JobState
    total_files: int = 0
    done_files: int = 0
    total_bytes: int = 0
    done_bytes: int = 0
    unknown_size_files: int = 0
    current_item_id: int | None = None
    current_file: str = ""
    current_bytes: int = 0
    current_size: int | None = None
    phase: str = ""
    speed_bps: float = 0.0
    elapsed: float = 0.0
    eta: float | None = None


@dataclass
class TransferResult:
    job_id: str
    status: JobState
    counts: dict[str, int] = field(default_factory=dict)
    folders: int = 0
    total_files: int = 0
    verified_bytes: int = 0
    failures: list[ManifestItem] = field(default_factory=list)
    skipped_items: list[ManifestItem] = field(default_factory=list)
    report_path: str | None = None
    started_at: float | None = None
    completed_at: float | None = None
    message: str = ""

    @property
    def summary(self) -> str:
        parts = ", ".join(f"{k.lower()}={v}" for k, v in sorted(self.counts.items()) if v)
        text = (
            f"{self.status.value}: {self.total_files} file(s) [{parts or 'none'}], {self.verified_bytes} bytes verified"
        )
        return f"{text}. {self.message}" if self.message else text
