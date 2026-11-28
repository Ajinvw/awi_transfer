"""In-process and cross-process reservations (jobs and destination paths)."""

from __future__ import annotations

import hashlib
import os
import sys
import threading
from pathlib import Path

_held: set[str] = set()
_guard = threading.Lock()


class FileLock:
    """Non-blocking exclusive lock. Released automatically if the process dies."""

    def __init__(self, lock_dir: Path, key: str) -> None:
        digest = hashlib.sha256(os.path.normcase(key).encode("utf-8", "surrogatepass")).hexdigest()[:32]
        self.path = str(Path(lock_dir) / f"{digest}.lock")
        self._fd: int | None = None

    def acquire(self) -> bool:
        with _guard:
            if self.path in _held:
                return False
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                return False
            self._fd = fd
            _held.add(self.path)
            return True

    def release(self) -> None:
        with _guard:
            if self._fd is None:
                return
            if sys.platform == "win32":
                import msvcrt

                os.lseek(self._fd, 0, os.SEEK_SET)
                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
            os.close(self._fd)
            self._fd = None
            _held.discard(self.path)
