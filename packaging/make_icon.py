"""Render the application logo to packaging/awi.ico."""

import io
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from awi_transfer_gui.views import icons  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
buffer = QBuffer()
buffer.open(QIODevice.OpenModeFlag.WriteOnly)
icons.pixmap("logo", 256).save(buffer, "PNG")
image = Image.open(io.BytesIO(bytes(buffer.data())))
image.save(Path(__file__).with_name("awi.ico"), sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
