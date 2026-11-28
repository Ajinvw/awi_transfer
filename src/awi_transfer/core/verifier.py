"""Hashing and read-only destination comparison."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..models import ItemState, ManifestItem
from ..storage import JobRepository
from .paths import display_path, long_path

HASH_CHUNK = 1024 * 1024


def sha256_file(path: str, chunk_size: int = HASH_CHUNK, check: Callable[[], None] | None = None) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(chunk_size):
            if check:
                check()
            digest.update(block)
    return digest.hexdigest()


@dataclass
class CompareResult:
    item_id: int
    relative_path: str
    destination: str
    status: str  # ok | missing | size_mismatch | hash_mismatch | unreadable


def check_destination(item: ManifestItem, *, deep: bool, check: Callable[[], None] | None = None) -> str:
    path = long_path(item.final_path)
    try:
        info = os.stat(path)
        if not os.path.isfile(path):
            return "missing"
        if info.st_size != item.bytes_copied:
            return "size_mismatch"
        touched = item.committed_mtime is None or abs(info.st_mtime - item.committed_mtime) > 2
        if (deep or touched) and sha256_file(path, check=check) != item.sha256:
            return "hash_mismatch"
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"
    return "ok"


def compare_destination(
    repo: JobRepository, job_id: str, *, deep: bool = True, check: Callable[[], None] | None = None
) -> list[CompareResult]:
    """Compare committed files with the journal. Modifies neither side nor the journal."""
    results = []
    for item in repo.iter_items(job_id, states=[ItemState.VERIFIED, ItemState.NEEDS_RECHECK]):
        if item.is_directory or not item.final_path:
            continue
        if check:
            check()
        status = check_destination(item, deep=deep, check=check)
        results.append(CompareResult(item.id, item.relative_path, display_path(str(Path(item.final_path))), status))
    return results
