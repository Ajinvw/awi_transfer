"""Stable error codes and the TransferError exception.

Callers should branch on :class:`ErrorCode`, never on message text.
"""

from __future__ import annotations

import errno
from enum import StrEnum


class ErrorCode(StrEnum):
    # Connection / device
    DEVICE_NOT_FOUND = "DEVICE_NOT_FOUND"
    DEVICE_LOCKED = "DEVICE_LOCKED"
    DEVICE_UNTRUSTED = "DEVICE_UNTRUSTED"
    DEVICE_NO_STORAGE = "DEVICE_NO_STORAGE"
    DRIVER_MISSING = "DRIVER_MISSING"
    DEVICE_UNSUPPORTED = "DEVICE_UNSUPPORTED"
    DEVICE_DISCONNECTED = "DEVICE_DISCONNECTED"
    DEVICE_IDENTITY_MISMATCH = "DEVICE_IDENTITY_MISMATCH"
    # Source
    SOURCE_IO = "SOURCE_IO"
    SOURCE_NOT_FOUND = "SOURCE_NOT_FOUND"
    SOURCE_ACCESS_DENIED = "SOURCE_ACCESS_DENIED"
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    SOURCE_CHANGED = "SOURCE_CHANGED"
    # Destination
    DEST_DISK_FULL = "DEST_DISK_FULL"
    DEST_ACCESS_DENIED = "DEST_ACCESS_DENIED"
    DEST_PATH_INVALID = "DEST_PATH_INVALID"
    DEST_CONFLICT = "DEST_CONFLICT"
    DEST_BUSY = "DEST_BUSY"
    DEST_IO = "DEST_IO"
    INSUFFICIENT_SPACE = "INSUFFICIENT_SPACE"
    # Validation / control
    VERIFY_SIZE_MISMATCH = "VERIFY_SIZE_MISMATCH"
    VERIFY_HASH_MISMATCH = "VERIFY_HASH_MISMATCH"
    JOB_BUSY = "JOB_BUSY"
    JOB_NOT_FOUND = "JOB_NOT_FOUND"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


#: Codes that are worth retrying with backoff.
RETRYABLE_CODES = frozenset(
    {
        ErrorCode.SOURCE_IO,
        ErrorCode.DEST_IO,
        ErrorCode.DEST_BUSY,
        ErrorCode.VERIFY_SIZE_MISMATCH,
        ErrorCode.VERIFY_HASH_MISMATCH,
    }
)

#: Codes that stop the whole job (it stays resumable).
JOB_STOPPING_CODES = frozenset({ErrorCode.DEVICE_DISCONNECTED, ErrorCode.DEVICE_LOCKED, ErrorCode.DEST_DISK_FULL})

_DEFAULT_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.DEVICE_NOT_FOUND: "The device was not found. Reconnect it and press Refresh.",
    ErrorCode.DEVICE_LOCKED: "Unlock the phone, then retry. Keep it unlocked while copying.",
    ErrorCode.DEVICE_UNTRUSTED: "Unlock the iPhone and tap 'Trust' on the 'Trust This Computer?' prompt.",
    ErrorCode.DEVICE_NO_STORAGE: (
        "No storage is exposed. Unlock the phone. On Android choose USB mode 'File transfer' "
        "(not 'Charging only'). On iPhone tap 'Trust This Computer'."
    ),
    ErrorCode.DRIVER_MISSING: (
        "Windows cannot talk to this device. For iPhone install 'Apple Devices' from the Microsoft Store; "
        "for Android try another cable or USB port, or install the maker's USB driver."
    ),
    ErrorCode.DEVICE_UNSUPPORTED: "This device type is not supported.",
    ErrorCode.DEVICE_DISCONNECTED: "The phone disconnected. Reconnect it, unlock it and press Resume.",
    ErrorCode.DEVICE_IDENTITY_MISMATCH: "This does not look like the device the job was created for.",
    ErrorCode.SOURCE_IO: "Reading from the phone failed.",
    ErrorCode.SOURCE_NOT_FOUND: "The item no longer exists on the phone.",
    ErrorCode.SOURCE_ACCESS_DENIED: "The phone did not allow this item to be read.",
    ErrorCode.SOURCE_UNAVAILABLE: (
        "The original is not available over USB. It may be cloud-only; download it to the phone first."
    ),
    ErrorCode.SOURCE_CHANGED: "The item changed on the phone after the job was planned. Retry to copy the new version.",
    ErrorCode.DEST_DISK_FULL: "The destination disk is full. Free some space and press Resume.",
    ErrorCode.DEST_ACCESS_DENIED: "Windows denied access to the destination.",
    ErrorCode.DEST_PATH_INVALID: "The destination path is not usable.",
    ErrorCode.DEST_CONFLICT: "Something else already occupies the destination path.",
    ErrorCode.DEST_BUSY: "The destination path is in use by another transfer or program.",
    ErrorCode.DEST_IO: "Writing to the destination failed.",
    ErrorCode.INSUFFICIENT_SPACE: "There is not enough free space at the destination.",
    ErrorCode.VERIFY_SIZE_MISMATCH: "The copied size does not match the size the phone reported.",
    ErrorCode.VERIFY_HASH_MISMATCH: "Verification failed: the written file does not match the received data.",
    ErrorCode.JOB_BUSY: "This job is already running in another window.",
    ErrorCode.JOB_NOT_FOUND: "The job was not found.",
    ErrorCode.CANCELLED: "The transfer was cancelled.",
    ErrorCode.UNKNOWN: "An unexpected error occurred.",
}


class TransferError(Exception):
    """Error with a stable code, a user-facing message and technical detail."""

    def __init__(
        self,
        code: ErrorCode,
        user_message: str | None = None,
        technical_message: str = "",
        *,
        retryable: bool | None = None,
        source_ref: str | None = None,
        file_path: str | None = None,
    ) -> None:
        self.code = code
        self.user_message = user_message or _DEFAULT_MESSAGES.get(code, code.value)
        self.technical_message = technical_message
        self.retryable = code in RETRYABLE_CODES if retryable is None else retryable
        self.source_ref = source_ref
        self.file_path = file_path
        super().__init__(
            f"{code.value}: {self.user_message}" + (f" [{technical_message}]" if technical_message else "")
        )


def classify_os_error(exc: OSError, path: str | None = None) -> TransferError:
    """Map a destination-side OSError to a TransferError."""
    winerror = getattr(exc, "winerror", None)
    if exc.errno == errno.ENOSPC or winerror in (39, 112):
        code = ErrorCode.DEST_DISK_FULL
    elif winerror in (32, 33):  # sharing / lock violation
        code = ErrorCode.DEST_BUSY
    elif isinstance(exc, PermissionError) or exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        code = ErrorCode.DEST_ACCESS_DENIED
    elif exc.errno in (errno.ENAMETOOLONG, errno.EINVAL) or winerror in (123, 206):
        code = ErrorCode.DEST_PATH_INVALID
    else:
        code = ErrorCode.DEST_IO
    return TransferError(code, technical_message=str(exc), file_path=path)
