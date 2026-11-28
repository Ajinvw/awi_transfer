"""``AWITransfer.exe --self-test report.json``: prove that an installed build is complete.

Uses only temporary files and the simulated USB drive; no real device is read.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from pathlib import Path


def _play(player, clip: Path) -> str:
    """Load, play and seek a clip, counting decoded frames."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    frames: list[bool] = []
    player.session.sink.videoFrameChanged.connect(lambda f: f.isValid() and frames.append(True))
    player.audio.setMuted(True)
    player.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    player.show()

    def pump(seconds: float, until: Callable[[], bool] = lambda: False) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            app.processEvents()
            time.sleep(0.01)

    player.load(clip)
    pump(15, lambda: player.player.duration() > 0)
    pump(5, lambda: player.surface.has_picture)
    if not player.surface.has_picture:
        raise RuntimeError("no first frame after loading")
    player.toggle()
    pump(2)
    player.toggle()
    target = player.player.duration() // 2
    player.player.setPosition(target)
    pump(1.5)
    if not frames or abs(player.player.position() - target) > 250:
        raise RuntimeError(f"playback failed: {len(frames)} frames, {player.player.errorString()}")
    return f"played {len(frames)} frames and seeked to {target} ms"


def run(report: Path) -> int:
    checks: dict[str, str] = {}

    def check(name: str, function: Callable[[], object]) -> None:
        try:
            result = function()
            checks[name] = "ok" if result is None else f"ok: {result}"
        except Exception:
            checks[name] = "FAILED: " + traceback.format_exc(limit=4)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        base = Path(temp)

        def adapters() -> str:
            from awi_transfer import TransferManager

            with TransferManager(base / "adapters") as manager:
                required = {"wpd", "usb-volume"}
                # Windows Server build machines have no Windows Portable Devices; CI opts out explicitly.
                if os.environ.get("AWI_SELFTEST_NO_PHONE_SUPPORT") == "1":
                    required.discard("wpd")
                missing = required - manager.registry.adapters.keys()
                if missing:
                    raise RuntimeError(f"missing {missing}: {manager.registry.load_errors}")
                devices = manager.discover_devices()
                if manager.registry.load_errors:
                    raise RuntimeError(f"discovery errors: {manager.registry.load_errors}")
                found = []
                # Read-only: lists the top level of each ready phone. No names are reported.
                for device in devices:
                    detail = f"{device.kind.value}={device.connection_state.value}"
                    if device.adapter_id == "wpd" and device.connection_state.value == "ready":
                        with manager.connect(device.id) as session:
                            roots = session.list_roots()
                            detail += f" ({len(roots)} storage, {len(session.list_children(roots[0]))} top-level items)"
                    found.append(detail)
                return ", ".join(found) or "no real device connected"

        def usb_copy() -> str:
            from awi_transfer import TransferManager
            from awi_transfer.adapters.volume import UsbVolumeAdapter, VolumeInfo

            source = base / "drive"
            (source / "folder").mkdir(parents=True)
            payload = bytes(range(256)) * 20_000
            (source / "folder" / "data.bin").write_bytes(payload)
            adapter = UsbVolumeAdapter(lambda: [VolumeInfo(str(source), "SELFTEST", "SelfTest")])
            with TransferManager(base / "copy", adapters=[adapter]) as manager:
                session = manager.connect(manager.discover_devices()[0].id)
                job = manager.create_job(session.resolve("usb://drive/folder"), base / "pc", session=session)
                result = job.run()
                if (base / "pc" / "folder" / "data.bin").read_bytes() != payload:
                    raise RuntimeError("copied bytes differ")
                return result.summary

        def window() -> str:
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QApplication

            from awi_transfer import TransferManager

            from .views import icons
            from .windows.main_window import MainWindow

            app = QApplication.instance() or QApplication(sys.argv[:1])
            app.setStyle("Fusion")
            manager = TransferManager(base / "window", adapters=[])
            main = MainWindow(manager)
            main.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            main.show()
            app.processEvents()
            main.grab()
            if icons.icon("logo").isNull() or "check.svg" not in app.styleSheet():
                raise RuntimeError("theme resources missing")
            main.shutdown()
            return "main window and theme rendered"

        def preview() -> str:
            from PIL import Image
            from PySide6.QtGui import QImageReader

            from awi_transfer.preview import decode_image

            from .views.preview_panel import VideoPlayer

            Image.new("RGB", (40, 30), "blue").save(base / "p.jpg")
            if decode_image(base / "p.jpg").width != 40:
                raise RuntimeError("jpg did not decode")
            for suffix in ("png", "gif", "bmp", "tiff", "webp"):
                Image.new("RGB", (40, 30), "blue").save(base / f"p.{suffix}")
                if decode_image(base / f"p.{suffix}").width != 40:
                    raise RuntimeError(f"{suffix} did not decode")
            if b"svg" not in [bytes(f) for f in QImageReader.supportedImageFormats()]:
                raise RuntimeError("SVG image plugin missing")
            from pillow_heif import register_heif_opener

            register_heif_opener()
            Image.new("RGB", (64, 48), "green").save(base / "p.heic")
            heic = decode_image(base / "p.heic")
            player = VideoPlayer()
            summary = f"JPG PNG GIF BMP TIFF WebP and HEIC {heic.width}x{heic.height} decoded, video player created"
            # Optional: set AWI_SELFTEST_VIDEO to a clip to check real playback and seeking.
            if clip := os.environ.get("AWI_SELFTEST_VIDEO"):
                summary += "; " + _play(player, Path(clip))
            player.stop()
            player.deleteLater()
            return summary

        def folder_dialog() -> str:
            from .views import shell_picker

            shell_picker.release(shell_picker.prepare_dialog("self-test"))  # never shown
            return "Windows folder dialog available"

        check("device adapters", adapters)
        check("folder dialog", folder_dialog)
        check("usb drive copy", usb_copy)
        check("window", window)
        check("preview", preview)

    passed = all(value.startswith("ok") for value in checks.values())
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        json.dumps({"passed": passed, "frozen": getattr(sys, "frozen", False), "checks": checks}, indent=2)
    )
    return 0 if passed else 1
