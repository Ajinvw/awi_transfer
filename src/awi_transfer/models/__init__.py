"""Typed, device-neutral data models."""

from .device import ConnectionState, DeviceCapabilities, DeviceDescriptor, DeviceKind, SourceEntry, SourceRoot
from .job import (
    CollisionPolicy,
    ItemState,
    JobProgress,
    JobState,
    ManifestItem,
    PlanSummary,
    TransferOptions,
    TransferResult,
    VerifyMode,
)

__all__ = [
    "CollisionPolicy",
    "ConnectionState",
    "DeviceCapabilities",
    "DeviceDescriptor",
    "DeviceKind",
    "ItemState",
    "JobProgress",
    "JobState",
    "ManifestItem",
    "PlanSummary",
    "SourceEntry",
    "SourceRoot",
    "TransferOptions",
    "TransferResult",
    "VerifyMode",
]
