"""AWI Transfer SDK: reliable, verified, resumable phone-to-PC copying."""

from .adapters import DeviceAdapter, DeviceRegistry
from .errors import ErrorCode, TransferError
from .events import EventType, JobEvent
from .manager import DeviceSession, TransferJob, TransferManager, default_data_dir
from .models import (
    CollisionPolicy,
    ConnectionState,
    DeviceCapabilities,
    DeviceDescriptor,
    DeviceKind,
    ItemState,
    JobProgress,
    JobState,
    ManifestItem,
    PlanSummary,
    SourceEntry,
    SourceRoot,
    TransferOptions,
    TransferResult,
    VerifyMode,
)

__version__ = "1.0.0"

__all__ = [
    "CollisionPolicy",
    "ConnectionState",
    "DeviceAdapter",
    "DeviceCapabilities",
    "DeviceDescriptor",
    "DeviceKind",
    "DeviceRegistry",
    "DeviceSession",
    "ErrorCode",
    "EventType",
    "ItemState",
    "JobEvent",
    "JobProgress",
    "JobState",
    "ManifestItem",
    "PlanSummary",
    "SourceEntry",
    "SourceRoot",
    "TransferError",
    "TransferJob",
    "TransferManager",
    "TransferOptions",
    "TransferResult",
    "VerifyMode",
    "__version__",
    "default_data_dir",
]
