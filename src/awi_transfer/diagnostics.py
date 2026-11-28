"""Local-only logging, redacted support bundles and safe cleanup. Nothing is ever uploaded."""

from __future__ import annotations

import getpass
import json
import logging
import logging.handlers
import platform
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path

from . import __version__
from .manager import TransferManager

_PATTERNS = (
    (re.compile(r"\\\\\?\\(?:usb|swd)#[^\s'\"]+", re.IGNORECASE), "<device-id>"),
    (re.compile(r"(?:[A-Za-z]:[\\/]|\\\\)[^\n'\"\]]+"), "<path>"),
    (re.compile(r"\b[A-Z0-9]{10,}\b|\b[0-9a-fA-F]{24,}\b"), "<id>"),
    (re.compile(r"[^\s/\\'\"]+\.[A-Za-z0-9]{2,5}\b(?=[:\s'\"]|$)"), "<name>"),
)


def redact(text: str) -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text.replace(user, "<user>") if len(user) > 2 else text


def log_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "logs"


def cache_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "preview-cache"


def setup_logging(data_dir: Path, retention_days: int) -> None:
    folder = log_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.TimedRotatingFileHandler(
        folder / "awi-transfer.log", when="midnight", backupCount=max(1, retention_days), encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def apply_retention(manager: TransferManager, days: int) -> None:
    cutoff = time.time() - max(1, days) * 86400
    manager.repository.purge_events(cutoff)
    for path in log_dir(manager.data_dir).glob("awi-transfer.log.*"):
        if path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)


def clear_preview_cache(data_dir: Path) -> None:
    shutil.rmtree(cache_dir(data_dir), ignore_errors=True)


def clear_logs(manager: TransferManager) -> None:
    """Remove rotated logs, empty the active one and purge job event history."""
    folder = log_dir(manager.data_dir)
    for path in folder.glob("awi-transfer.log.*"):
        path.unlink(missing_ok=True)
    active = folder / "awi-transfer.log"
    if active.exists():
        with open(active, "w", encoding="utf-8"):
            pass
    manager.repository.purge_events(time.time() + 1)


def collect(manager: TransferManager, *, redacted: bool = True) -> dict[str, str]:
    """The exact files a diagnostics export would contain, for user preview."""
    jobs = [
        {
            "state": job.state.value,
            "created_at": job.created_at,
            "device_kind": job.device.get("kind"),
            "model": job.device.get("model"),
            "message": job.message,
            "file_counts": manager.repository.counts(job.id),
        }
        for job in manager.list_jobs()[:50]
    ]
    system = {
        "app_version": __version__,
        "python": sys.version,
        "windows": platform.platform(),
        "adapters": sorted(manager.registry.adapters),
        "adapter_errors": manager.registry.load_errors,
    }
    logfile = log_dir(manager.data_dir) / "awi-transfer.log"
    log_text = logfile.read_text(encoding="utf-8", errors="replace")[-200_000:] if logfile.exists() else ""
    files = {"system.json": json.dumps(system, indent=2), "jobs.json": json.dumps(jobs, indent=2), "log.txt": log_text}
    return {name: redact(text) for name, text in files.items()} if redacted else files


def export_bundle(files: dict[str, str], destination: Path) -> Path:
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, text in files.items():
            bundle.writestr(name, text)
    return destination
