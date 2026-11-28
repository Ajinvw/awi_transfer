"""Windows-only adapter. Importing :class:`WpdAdapter` requires comtypes."""

from typing import Any

__all__ = ["WpdAdapter"]


def __getattr__(name: str) -> Any:
    if name == "WpdAdapter":
        from .adapter import WpdAdapter

        return WpdAdapter
    raise AttributeError(name)
