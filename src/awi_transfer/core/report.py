"""CSV and JSON transfer reports."""

from __future__ import annotations

import csv
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..models import ManifestItem
from ..storage import JobRepository

FIELDS = (
    "type", "source_path", "destination_path", "reported_bytes", "copied_bytes", "status", "retries",
    "sha256", "error_code", "error", "note",
)  # fmt: skip


def _iso(timestamp: float | None) -> str | None:
    return datetime.fromtimestamp(timestamp, UTC).isoformat() if timestamp else None


def _row(item: ManifestItem) -> dict[str, Any]:
    return {
        "type": "folder" if item.is_directory else "file",
        "source_path": f"{item.root_id}/{item.relative_path}",
        "destination_path": item.final_path or item.dest_relative,
        "reported_bytes": item.size,
        "copied_bytes": None if item.is_directory else item.bytes_copied,
        "status": item.state.value,
        "retries": item.retries,
        "sha256": item.sha256,
        "error_code": item.error_code,
        "error": item.error_message,
        "note": item.note,
    }


def _csv_safe(value: Any) -> Any:
    """Device-supplied names must not become spreadsheet formulas."""
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def export_report(repo: JobRepository, job_id: str, path: Path) -> Path:
    """Write a report; the format follows the file suffix (.csv or .json)."""
    path = Path(path)
    job = repo.get_job(job_id)
    if job is None:
        raise KeyError(job_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    if path.suffix.lower() == ".csv":
        with open(temp, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, FIELDS)
            writer.writeheader()
            for item in repo.iter_items(job_id):
                writer.writerow({k: _csv_safe(v) for k, v in _row(item).items()})
    else:
        header = {
            "job_id": job.id,
            "status": job.state.value,
            "message": job.message,
            "device": {k: job.device.get(k) for k in ("kind", "display_name", "manufacturer", "model")},
            "destination": job.destination,
            "options": job.options,
            "created_at": _iso(job.created_at),
            "started_at": _iso(job.started_at),
            "completed_at": _iso(job.completed_at),
            "file_counts": repo.counts(job_id),
            "totals": repo.totals(job_id),
        }
        # Streamed so that very large manifests stay out of memory.
        with open(temp, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(header, indent=2)[:-2] + ',\n  "items": [')
            for index, item in enumerate(repo.iter_items(job_id)):
                handle.write(("," if index else "") + "\n    " + json.dumps(_row(item), ensure_ascii=False))
            handle.write("\n  ]\n}\n")
    os.replace(temp, path)
    return path
