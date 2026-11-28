"""Run blocking SDK calls off the UI thread and deliver results back on it."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal

log = logging.getLogger("awi_transfer.gui")


class Dispatcher(QObject):
    """``post`` is safe from any thread; the callable runs on the UI thread."""

    _call = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._call.connect(self._run, Qt.ConnectionType.QueuedConnection)

    def _run(self, function: Callable[[], None]) -> None:
        function()

    def post(self, function: Callable[[], None]) -> None:
        try:
            self._call.emit(function)
        except RuntimeError:  # window already destroyed during shutdown
            pass


class Worker:
    """A single background thread with UI-thread callbacks."""

    def __init__(self, dispatcher: Dispatcher, name: str) -> None:
        self._dispatcher = dispatcher
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=name)
        self.closed = threading.Event()

    def post(self, function: Callable[[], None]) -> None:
        """Run ``function`` on the UI thread (for progress from inside a task)."""
        if not self.closed.is_set():
            self._dispatcher.post(function)

    def submit(
        self,
        work: Callable[[], Any],
        done: Callable[[Any], None] | None = None,
        failed: Callable[[Exception], None] | None = None,
    ) -> None:
        def task() -> None:
            try:
                result = work()
            except Exception as exc:
                log.warning("background task failed: %s", exc, exc_info=not hasattr(exc, "code"))
                if failed and not self.closed.is_set():
                    self._dispatcher.post(lambda error=exc: failed(error))
                return
            if done and not self.closed.is_set():
                self._dispatcher.post(lambda: done(result))

        if not self.closed.is_set():
            self._pool.submit(task)

    def shutdown(self) -> None:
        self.closed.set()
        self._pool.shutdown(wait=True, cancel_futures=True)


def error_text(exc: Exception) -> str:
    return getattr(exc, "user_message", None) or f"{type(exc).__name__}: {exc}"
