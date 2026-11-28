"""Windows-safe, deterministic name mapping and destination containment checks.

Every name that comes from a device is untrusted input.
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
import unicodedata
from pathlib import Path

from ..errors import ErrorCode, TransferError

_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", "CLOCK$"} | {
    f"{prefix}{n}" for prefix in ("COM", "LPT") for n in "0123456789¹²³"
}
#: NTFS limit is 255 UTF-16 code units; leave a margin for collision suffixes.
MAX_COMPONENT_UNITS = 240
PART_SUFFIX = ".awipart"


def _units(text: str) -> int:
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def _truncate(text: str, units: int) -> str:
    while _units(text) > units:
        text = text[:-1]
    return text


def split_ext(name: str) -> tuple[str, str]:
    stem, dot, ext = name.rpartition(".")
    if not stem or len(ext) > 20:
        return name, ""
    return stem, dot + ext


def sanitize_component(name: str) -> str:
    """Map one source name to one safe Windows path component."""
    # Lone surrogates cannot be stored in UTF-8 reports or the database.
    cleaned = "".join("_" if unicodedata.category(c) == "Cs" else c for c in name)
    cleaned = _INVALID.sub("_", cleaned)
    # Windows silently strips trailing dots and spaces; make that explicit.
    stripped = cleaned.rstrip(". ")
    cleaned = stripped + "_" * (len(cleaned) - len(stripped))
    if cleaned in ("", ".", "..") or not cleaned.strip("_. "):
        cleaned = "_" * max(1, min(len(name), 8))
    if cleaned.split(".")[0].rstrip(" ").upper() in _RESERVED:
        cleaned = "_" + cleaned
    if cleaned.lower().endswith(PART_SUFFIX):
        cleaned += "_"
    if _units(cleaned) > MAX_COMPONENT_UNITS:
        stem, ext = split_ext(cleaned)
        digest = hashlib.sha1(name.encode("utf-8", "surrogatepass")).hexdigest()[:8]
        cleaned = f"{_truncate(stem, MAX_COMPONENT_UNITS - _units(ext) - 9)}~{digest}{ext}"
    return cleaned


def fold(name: str) -> str:
    """Case-insensitive comparison key, approximating NTFS."""
    return name.upper()


def numbered(name: str, number: int, *, is_directory: bool = False) -> str:
    stem, ext = (name, "") if is_directory else split_ext(name)
    suffix = f" ({number})"
    return _truncate(stem, 255 - _units(ext) - len(suffix)) + suffix + ext


class NameAllocator:
    """Unique names within one destination directory of a manifest."""

    def __init__(self) -> None:
        self._used: set[str] = set()

    def allocate(self, source_name: str, *, is_directory: bool = False) -> str:
        base = sanitize_component(source_name)
        candidate, n = base, 2
        while fold(candidate) in self._used:
            candidate = numbered(base, n, is_directory=is_directory)
            n += 1
        self._used.add(fold(candidate))
        return candidate


def long_path(path: str | os.PathLike[str]) -> str:
    """Absolute path with the Windows extended-length prefix."""
    text = os.path.abspath(os.fspath(path))
    if sys.platform != "win32" or text.startswith("\\\\?\\"):
        return text
    if text.startswith("\\\\"):
        return "\\\\?\\UNC\\" + text[2:]
    return "\\\\?\\" + text


def display_path(path: str) -> str:
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    return path[4:] if path.startswith("\\\\?\\") else path


def _is_link(path: str) -> bool:
    return os.path.islink(path) or os.path.isjunction(path)


def safe_join(root: Path, relative: str) -> str:
    """Join a sanitised relative path under ``root`` and refuse any escape.

    Rejects traversal components and any existing symlink/junction below root.
    """
    parts = relative.split("/")
    for part in parts:
        if part in ("", ".", "..") or "\\" in part or ":" in part or "\x00" in part:
            raise TransferError(ErrorCode.DEST_PATH_INVALID, technical_message=f"unsafe component {part!r}")
    current = long_path(root)
    for part in parts:
        current = os.path.join(current, part)
        if _is_link(current):
            raise TransferError(
                ErrorCode.DEST_PATH_INVALID,
                "The destination contains a link or junction that could redirect files elsewhere.",
                technical_message=display_path(current),
            )
    return current


def is_within(root: Path, path: str) -> bool:
    base = os.path.normcase(long_path(root))
    target = os.path.normcase(long_path(path))
    return target.startswith(base.rstrip(os.sep) + os.sep)
