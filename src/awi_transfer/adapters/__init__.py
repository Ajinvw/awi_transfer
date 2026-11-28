"""Adapter registry. Third-party adapters register via the ``awi_transfer.adapters`` entry point."""

from __future__ import annotations

import logging
import sys
from importlib.metadata import entry_points

from .base import AdapterSession, BinaryReadable, DeviceAdapter, validate_adapter

log = logging.getLogger("awi_transfer.adapters")

ENTRY_POINT_GROUP = "awi_transfer.adapters"


class DeviceRegistry:
    def __init__(self) -> None:
        self.adapters: dict[str, DeviceAdapter] = {}
        #: Why an adapter could not be loaded, shown in diagnostics.
        self.load_errors: dict[str, str] = {}

    def register(self, adapter: DeviceAdapter) -> None:
        validate_adapter(adapter)
        if adapter.adapter_id in self.adapters:
            raise ValueError(f"adapter {adapter.adapter_id!r} already registered")
        self.adapters[adapter.adapter_id] = adapter

    def load_default(self) -> None:
        if sys.platform == "win32":
            try:
                from .wpd import WpdAdapter

                self.register(WpdAdapter())
            except Exception as exc:  # comtypes missing or WPD unavailable
                self.load_errors["wpd"] = f"{type(exc).__name__}: {exc}"
                log.warning("WPD adapter unavailable: %s", exc)
        if sys.platform == "win32":
            from .volume import UsbVolumeAdapter

            self.register(UsbVolumeAdapter())
        for point in entry_points(group=ENTRY_POINT_GROUP):
            try:
                self.register(point.load()())
            except Exception as exc:
                self.load_errors[point.name] = f"{type(exc).__name__}: {exc}"
                log.warning("adapter plugin %s rejected: %s", point.name, exc)


__all__ = ["AdapterSession", "BinaryReadable", "DeviceAdapter", "DeviceRegistry", "validate_adapter"]
