"""Progress and lifecycle events. No GUI dependencies.

Callbacks run on the thread that executes the job. GUI callers must marshal
to their own UI thread.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

log = logging.getLogger("awi_transfer.events")


class EventType(StrEnum):
    PLAN_PROGRESS = "plan_progress"  # data: discovered, current
    PLAN_COMPLETE = "plan_complete"  # data: summary
    JOB_STATE = "job_state"  # data: state, message
    ITEM_STATE = "item_state"  # data: item_id, path, state, error_code, message
    PROGRESS = "progress"  # data: progress (JobProgress)
    RETRY = "retry"  # data: item_id, attempt, delay, error_code, message
    LOG = "log"  # data: message


@dataclass(frozen=True)
class JobEvent:
    type: EventType
    job_id: str
    data: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


EventCallback = Callable[[JobEvent], None]


class EventBus:
    def __init__(self) -> None:
        self._callbacks: list[EventCallback] = []
        self._lock = threading.Lock()

    def subscribe(self, callback: EventCallback) -> Callable[[], None]:
        with self._lock:
            self._callbacks.append(callback)

        def unsubscribe() -> None:
            with self._lock:
                if callback in self._callbacks:
                    self._callbacks.remove(callback)

        return unsubscribe

    def emit(self, event: JobEvent) -> None:
        with self._lock:
            callbacks = list(self._callbacks)
        for callback in callbacks:
            try:
                callback(event)
            except Exception:  # a faulty listener must never corrupt a transfer
                log.exception("event callback failed")
