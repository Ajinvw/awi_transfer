"""Icons drawn in code, so no third-party artwork has to be licensed or shipped."""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

BLUE, CYAN, WHITE = "#2b6cff", "#38c6ff", "#ffffff"


def _line(painter: QPainter, color: str, width: float = 5.0) -> None:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)


def _gradient(top: str = CYAN, bottom: str = BLUE) -> QLinearGradient:
    gradient = QLinearGradient(0, 0, 0, 64)
    gradient.setColorAt(0, QColor(top))
    gradient.setColorAt(1, QColor(bottom))
    return gradient


def _fill(painter: QPainter, brush: object = None) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(brush if brush is not None else _gradient())


# Every drawing function works on a 64 x 64 canvas.
def phone(p: QPainter, color: str) -> None:
    _line(p, color)
    p.drawRoundedRect(QRectF(18, 7, 28, 50), 7, 7)
    p.drawLine(QPointF(28, 49), QPointF(36, 49))


def usb(p: QPainter, color: str) -> None:
    _line(p, color)
    p.drawRoundedRect(QRectF(20, 25, 24, 32), 6, 6)
    p.drawRect(QRectF(24, 9, 16, 16))
    p.drawPoint(QPointF(29, 17))
    p.drawPoint(QPointF(35, 17))
    p.drawLine(QPointF(32, 36), QPointF(32, 46))


def computer(p: QPainter, color: str) -> None:
    _line(p, color)
    p.drawRoundedRect(QRectF(7, 11, 50, 33), 5, 5)
    p.drawLine(QPointF(32, 45), QPointF(32, 54))
    p.drawLine(QPointF(21, 55), QPointF(43, 55))


def home(p: QPainter, color: str) -> None:
    _line(p, color)
    p.drawPolyline(QPolygonF([QPointF(9, 31), QPointF(32, 11), QPointF(55, 31)]))
    p.drawPolyline(QPolygonF([QPointF(17, 28), QPointF(17, 54), QPointF(47, 54), QPointF(47, 28)]))


def refresh(p: QPainter, color: str) -> None:
    _line(p, color)
    p.drawArc(QRectF(13, 13, 38, 38), 40 * 16, 280 * 16)
    p.drawPolyline(QPolygonF([QPointF(49, 9), QPointF(48, 22), QPointF(35, 21)]))


def copy(p: QPainter, color: str) -> None:
    _line(p, color, 6)
    p.drawLine(QPointF(32, 8), QPointF(32, 38))
    p.drawPolyline(QPolygonF([QPointF(19, 27), QPointF(32, 40), QPointF(45, 27)]))
    p.drawPolyline(QPolygonF([QPointF(10, 43), QPointF(10, 55), QPointF(54, 55), QPointF(54, 43)]))


def settings(p: QPainter, color: str) -> None:
    _line(p, color)
    for y, knob in ((17, 41), (32, 22), (47, 36)):
        p.drawLine(QPointF(10, y), QPointF(54, y))
        p.setBrush(QColor(BLUE))
        p.drawEllipse(QPointF(knob, y), 6, 6)


def help_icon(p: QPainter, color: str) -> None:
    _line(p, color)
    p.drawEllipse(QRectF(9, 9, 46, 46))
    path = QPainterPath(QPointF(24, 26))
    path.cubicTo(QPointF(24, 15), QPointF(41, 15), QPointF(40, 26))
    path.cubicTo(QPointF(40, 33), QPointF(32, 31), QPointF(32, 39))
    p.drawPath(path)
    p.drawPoint(QPointF(32, 47))


def about(p: QPainter, color: str) -> None:
    _line(p, color)
    p.drawEllipse(QRectF(9, 9, 46, 46))
    p.drawLine(QPointF(32, 30), QPointF(32, 45))
    p.drawPoint(QPointF(32, 20))


def folder(p: QPainter, color: str) -> None:
    _fill(p, QColor("#1747b8"))
    p.drawRoundedRect(QRectF(6, 11, 28, 18), 5, 5)
    _fill(p)
    p.drawRoundedRect(QRectF(6, 19, 52, 36), 6, 6)


def _sheet(p: QPainter) -> None:
    _fill(p, QColor("#eaf1ff"))
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(13, 6), QPointF(39, 6), QPointF(52, 19), QPointF(52, 58), QPointF(13, 58)]))
    path.closeSubpath()
    p.drawPath(path)
    _line(p, "#5f86e0", 2.5)  # keeps the sheet visible on white backgrounds
    p.drawPath(path)
    _fill(p, QColor("#9db8f2"))
    p.drawPolygon(QPolygonF([QPointF(39, 6), QPointF(52, 19), QPointF(39, 19)]))


def file(p: QPainter, color: str) -> None:
    _sheet(p)
    _line(p, BLUE, 4)
    for y in (29, 38, 47):
        p.drawLine(QPointF(21, y), QPointF(43, y))


def image(p: QPainter, color: str) -> None:
    _sheet(p)
    _fill(p)
    p.drawEllipse(QPointF(25, 29), 5, 5)
    p.drawPolygon(QPolygonF([QPointF(18, 50), QPointF(30, 36), QPointF(37, 43), QPointF(42, 38), QPointF(47, 50)]))


def video(p: QPainter, color: str) -> None:
    _sheet(p)
    _fill(p)
    p.drawPolygon(QPolygonF([QPointF(25, 27), QPointF(44, 38), QPointF(25, 49)]))


def audio(p: QPainter, color: str) -> None:
    _sheet(p)
    _line(p, BLUE, 4)
    p.drawPolyline(QPolygonF([QPointF(29, 47), QPointF(29, 27), QPointF(42, 24), QPointF(42, 44)]))
    _fill(p)
    p.drawEllipse(QPointF(25, 47), 5, 4)
    p.drawEllipse(QPointF(38, 44), 5, 4)


def logo(p: QPainter, color: str) -> None:
    _fill(p, _gradient("#38c6ff", "#1747b8"))
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 16, 16)
    _line(p, WHITE, 6)
    for y, start, end in ((23, 14, 50), (41, 50, 14)):
        p.drawLine(QPointF(start, y), QPointF(end, y))
        step = -11 if end > start else 11
        p.drawPolyline(QPolygonF([QPointF(end + step, y - 9), QPointF(end, y), QPointF(end + step, y + 9)]))


_DRAWINGS: dict[str, Callable[[QPainter, str], None]] = {
    "phone": phone, "usb": usb, "computer": computer, "home": home, "refresh": refresh, "copy": copy,
    "settings": settings, "help": help_icon, "about": about, "folder": folder, "file": file, "image": image,
    "video": video, "audio": audio, "logo": logo, "start": copy,
}  # fmt: skip


def paint(painter: QPainter, name: str, rect: QRectF, color: str = CYAN) -> None:
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(rect.topLeft())
    painter.scale(rect.width() / 64, rect.height() / 64)
    _DRAWINGS[name](painter, color)
    painter.restore()


@lru_cache(maxsize=128)
def pixmap(name: str, size: int = 64, color: str = CYAN) -> QPixmap:
    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    paint(painter, name, QRectF(0, 0, size, size), color)
    painter.end()
    return result


def icon(name: str, color: str = CYAN) -> QIcon:
    result = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        result.addPixmap(pixmap(name, size, color))
    return result


def device_icon_name(kind: str) -> str:
    return {"usb": "usb", "folder": "folder"}.get(kind, "phone")
