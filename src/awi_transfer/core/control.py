"""Cancellation, pause and bounded device I/O helpers."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TypeVar

from ..adapters.base import AdapterSession
from ..errors import ErrorCode, TransferError

T = TypeVar("T")


class CancellationToken:
    def __init__(self) -> None:
        self._cancel = threading.Event()
        self._pause = threading.Event()
        self._wake = threading.Event()

    def reset(self) -> None:
        self._cancel.clear()
        self._pause.clear()
        self._wake.clear()

    def cancel(self) -> None:
        self._cancel.set()
        self._wake.set()

    def pause(self) -> None:
        self._pause.set()

    def resume(self) -> None:
        self._pause.clear()
        self._wake.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    @property
    def pause_requested(self) -> bool:
        return self._pause.is_set()

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise TransferError(ErrorCode.CANCELLED)

    def sleep(self, seconds: float) -> None:
        """Backoff sleep that returns early on cancel."""
        self._cancel.wait(seconds)
        self.raise_if_cancelled()

    def wait_while_paused(self, on_pause: Callable[[], None], on_resume: Callable[[], None]) -> None:
        if self.pause_requested and not self.cancelled:
            on_pause()
            while self.pause_requested and not self.cancelled:
                self._wake.wait(0.2)
                self._wake.clear()
            if not self.cancelled:
                on_resume()
        self.raise_if_cancelled()


def source_call(session: AdapterSession, operation: Callable[[], T], ref: str | None = None) -> T:
    """Run one device operation under the per-device lock, normalising errors."""
    try:
        with session.io_lock:
            return operation()
    except TransferError as exc:
        if exc.source_ref is None:
            exc.source_ref = ref
        raise
    except Exception as exc:
        raise TransferError(
            ErrorCode.SOURCE_IO, technical_message=f"{type(exc).__name__}: {exc}", source_ref=ref
        ) from exc
