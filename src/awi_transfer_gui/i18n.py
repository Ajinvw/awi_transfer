"""String catalogue. Translate by adding resources/strings_<lang>.json."""

from __future__ import annotations

import json
from datetime import datetime
from importlib import resources

_catalog: dict[str, str] = {}


def load(language: str = "en") -> None:
    folder = resources.files("awi_transfer_gui") / "resources"
    _catalog.clear()
    _catalog.update(json.loads((folder / "strings_en.json").read_text(encoding="utf-8")))
    translated = folder / f"strings_{language}.json"
    if language != "en" and translated.is_file():
        _catalog.update(json.loads(translated.read_text(encoding="utf-8")))


def tr(key: str, /, **values: object) -> str:
    if not _catalog:
        load()
    text = _catalog.get(key, key)
    # Replace only the named placeholders, so literal braces in text survive.
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text


def human_size(size: float | None) -> str:
    if size is None:
        return tr("size.unknown")
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.2f} TB"


def human_time(timestamp: float | None) -> str:
    if timestamp is None:
        return tr("explorer.unknown")
    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")
    except (OverflowError, OSError, ValueError):
        return tr("explorer.unknown")


def human_duration(seconds: float | None) -> str:
    if seconds is None:
        return tr("explorer.unknown")
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02}:{seconds % 60:02}"
