"""Animated transfer visuals: files flowing to the PC, a progress ring and glowing bars."""

from __future__ import annotations

import math

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QProgressBar, QSizePolicy, QWidget

from ..theme import colors
from . import icons

FRAME_MS = 25
PACKETS = 7
#: How long the completion burst keeps animating, in seconds.
CELEBRATION = 1.6


def _color(name: str, alpha: int = 255) -> QColor:
    color = QColor(colors[name])
    color.setAlpha(alpha)
    return color


def _pen(color: QColor, width: float) -> QPen:
    """A pen with rounded ends and corners."""
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


class TransferAnimation(QWidget):
    """Modes: idle, active, paused, done, warning.

    The animation only reflects what it is told. Packet speed follows the real transfer
    speed, the ring follows real progress, and nothing moves while paused or stopped.
    """

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(420, 128)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.mode = "idle"
        self.source_icon = "phone"
        self.fraction = 0.0
        self.shown_fraction = 0.0
        self.speed_bps = 0.0
        self.caption = ""
        self.animations_enabled = True
        self._phase = 0.0
        self._mode_time = 0.0
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=FRAME_MS)
        self._timer.timeout.connect(self._tick)

    def sizeHint(self) -> QSize:
        return QSize(560, 136)

    @property
    def running(self) -> bool:
        return self._timer.isActive()

    # -- state -----------------------------------------------------------
    def set_source(self, icon_name: str) -> None:
        self.source_icon = icon_name
        self.update()

    def set_mode(self, mode: str, caption: str = "") -> None:
        if mode != self.mode:
            self.mode, self._mode_time = mode, 0.0
        self.caption = caption
        if mode == "idle":
            self.fraction = self.shown_fraction = self.speed_bps = 0.0
        self._sync_timer()
        self.update()

    def set_progress(self, fraction: float, speed_bps: float = 0.0) -> None:
        self.fraction = max(0.0, min(1.0, fraction))
        self.speed_bps = speed_bps
        if not self.animations_enabled:
            self.shown_fraction = self.fraction
        self.setAccessibleDescription(f"{self.fraction:.0%}")
        self.update()

    def set_animations_enabled(self, enabled: bool) -> None:
        self.animations_enabled = enabled
        if not enabled:
            self.shown_fraction = self.fraction
        self._sync_timer()

    def _needs_frames(self) -> bool:
        if not self.animations_enabled or not self.isVisible():
            return False
        if self.mode == "active":
            return True
        settling = abs(self.fraction - self.shown_fraction) > 0.002
        return settling or (self.mode == "done" and self._mode_time < CELEBRATION)

    def _sync_timer(self) -> None:
        if self._needs_frames():
            if not self._timer.isActive():
                self._clock.start()
                self._timer.start()
        else:
            self._timer.stop()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._timer.stop()

    def _tick(self) -> None:
        elapsed = min(0.1, self._clock.restart() / 1000)
        self._mode_time += elapsed
        if self.mode == "active":
            # 100 KB/s crawls, 100 MB/s races.
            pace = max(0.0, min(1.0, (math.log10(max(self.speed_bps, 1)) - 5) / 3))
            self._phase = (self._phase + elapsed * (0.22 + 0.5 * pace)) % 1000
        self.shown_fraction += (self.fraction - self.shown_fraction) * min(1.0, elapsed * 8)
        self.update()
        if not self._needs_frames():
            self.shown_fraction = self.fraction
            self._timer.stop()

    # -- painting --------------------------------------------------------
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        background = QLinearGradient(area.topLeft(), area.bottomRight())
        background.setColorAt(0, _color("panel"))
        background.setColorAt(1, _color("raised"))
        painter.setBrush(background)
        painter.setPen(QPen(_color("border"), 1))
        painter.drawRoundedRect(area, 14, 14)

        ring = min(104.0, area.height() - 20)
        ring_rect = QRectF(area.right() - ring - 16, area.center().y() - ring / 2, ring, ring)
        middle = area.height() / 2 - 8
        start = QPointF(52, middle)
        end = QPointF(max(start.x() + 150, ring_rect.left() - 56), middle)
        track = QPainterPath(start + QPointF(34, 0))
        span = end.x() - start.x()
        track.cubicTo(
            QPointF(start.x() + span * 0.35, middle - 38),
            QPointF(start.x() + span * 0.65, middle + 38),
            end - QPointF(34, 0),
        )
        self._paint_track(painter, track)
        if self.mode in ("active", "paused"):
            self._paint_packets(painter, track)
        self._paint_node(painter, start, self.source_icon, pulse_offset=0.0)
        self._paint_node(painter, end, "computer", pulse_offset=0.5)
        self._paint_ring(painter, ring_rect)

        painter.setPen(_color("text" if self.mode != "idle" else "muted"))
        text_rect = QRectF(14, area.bottom() - 28, ring_rect.left() - 28, 20)
        text = painter.fontMetrics().elidedText(self.caption, Qt.TextElideMode.ElideMiddle, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_track(self, painter: QPainter, track: QPainterPath) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        accent = "warn" if self.mode == "warning" else "blue"
        for width, alpha in ((12, 22), (6, 50)):
            painter.setPen(_pen(_color(accent, alpha), width))
            painter.drawPath(track)
        dashes = QPen(_color("cyan" if self.mode in ("active", "done") else "muted", 190), 2)
        dashes.setDashPattern([3, 5])
        dashes.setDashOffset(-self._phase * 60)
        painter.setPen(dashes)
        painter.drawPath(track)

    def _paint_packets(self, painter: QPainter, track: QPainterPath) -> None:
        """Little documents travelling from the source to the PC."""
        for index in range(PACKETS):
            position = (self._phase + index / PACKETS) % 1.0
            fade = min(1.0, position * 6, (1 - position) * 6)
            if self.mode == "paused":
                fade *= 0.45
            for trail in range(4, 0, -1):
                tail = position - trail * 0.018
                if tail > 0:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(_color("cyan", int(fade * (70 - trail * 14))))
                    radius = 5 - trail * 0.8
                    painter.drawEllipse(track.pointAtPercent(tail), radius, radius)
            point = track.pointAtPercent(position)
            lift = math.sin(position * math.pi * 3 + index) * 4
            self._paint_document(painter, point + QPointF(0, lift), fade, 0.85 + 0.15 * (index % 3))

    @staticmethod
    def _paint_document(painter: QPainter, centre: QPointF, fade: float, scale: float) -> None:
        painter.save()
        painter.translate(centre)
        painter.scale(scale, scale)
        painter.setPen(QPen(_color("blue", int(255 * fade)), 1.4))
        painter.setBrush(QColor(255, 255, 255, int(245 * fade)))
        painter.drawPolygon(QPolygonF([QPointF(-7, -9), QPointF(2, -9), QPointF(7, -4), QPointF(7, 9), QPointF(-7, 9)]))
        painter.setPen(QPen(_color("blue", int(220 * fade)), 1.6))
        for y in (-1, 3):
            painter.drawLine(QPointF(-4, y), QPointF(4, y))
        painter.restore()

    def _paint_node(self, painter: QPainter, centre: QPointF, icon_name: str, pulse_offset: float) -> None:
        if self.mode == "active" and self.animations_enabled:
            pulse = (self._phase * 1.6 + pulse_offset) % 1.0
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_color("cyan", int(130 * (1 - pulse))), 2))
            painter.drawEllipse(centre, 30 + pulse * 14, 30 + pulse * 14)
        glow = QRadialGradient(centre, 40)
        glow.setColorAt(0, _color("blue", 130 if self.mode != "idle" else 60))
        glow.setColorAt(1, _color("blue", 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(centre, 40, 40)
        painter.setBrush(_color("bg"))
        painter.setPen(QPen(_color("blue"), 2))
        painter.drawEllipse(centre, 29, 29)
        icons.paint(painter, icon_name, QRectF(centre.x() - 18, centre.y() - 18, 36, 36), colors["cyan"])

    def _paint_ring(self, painter: QPainter, rect: QRectF) -> None:
        inner = rect.adjusted(7, 7, -7, -7)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color("border"), 9))
        painter.drawEllipse(inner)
        accent = {"warning": "warn", "paused": "muted"}.get(self.mode, "blue")
        if self.shown_fraction > 0:
            sweep = int(-self.shown_fraction * 360 * 16)
            painter.setPen(_pen(_color(accent, 70), 15))
            painter.drawArc(inner, 90 * 16, sweep)
            painter.setPen(_pen(_color("cyan" if accent == "blue" else accent), 9))
            painter.drawArc(inner, 90 * 16, sweep)
        if self.mode == "done":
            self._paint_tick(painter, rect)
            return
        font = QFont(painter.font())
        font.setPointSizeF(17)
        font.setBold(True)
        painter.save()
        painter.setFont(font)
        painter.setPen(_color("text"))
        label = {"paused": "❚❚", "idle": "–"}.get(self.mode, f"{int(self.shown_fraction * 100)}%")
        if self.mode == "warning":
            label = "!"
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        painter.restore()

    def _paint_tick(self, painter: QPainter, rect: QRectF) -> None:
        """The check mark draws itself, then a burst of sparks fades out."""
        progress = 1.0 if not self.animations_enabled else min(1.0, self._mode_time / 0.55)
        points = [QPointF(0.31, 0.52), QPointF(0.45, 0.65), QPointF(0.71, 0.38)]
        a, b, c = (QPointF(rect.left() + p.x() * rect.width(), rect.top() + p.y() * rect.height()) for p in points)
        path = QPainterPath(a)
        if progress < 0.4:
            path.lineTo(a + (b - a) * (progress / 0.4))
        else:
            path.lineTo(b)
            path.lineTo(b + (c - b) * ((progress - 0.4) / 0.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(_pen(_color("text"), 7))
        painter.drawPath(path)
        burst = (self._mode_time - 0.4) / (CELEBRATION - 0.4)
        if self.animations_enabled and 0 < burst < 1:
            for index in range(14):
                angle = index * math.tau / 14
                distance = rect.width() * (0.46 + 0.24 * burst)
                spark = rect.center() + QPointF(math.cos(angle), math.sin(angle)) * distance
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(_color("cyan" if index % 2 else "text", int(230 * (1 - burst))))
                painter.drawEllipse(spark, 3, 3)


class GlowBar(QProgressBar):
    """Gradient progress bar with a moving highlight while work is in progress."""

    def __init__(self) -> None:
        super().__init__()
        self.setMaximum(1000)
        self.setFixedHeight(18)
        self.active = False
        self.animations_enabled = True
        self._offset = 0.0
        self._timer = QTimer(self, interval=FRAME_MS + 10)
        self._timer.timeout.connect(self._tick)

    def set_active(self, active: bool) -> None:
        self.active = active
        if active and self.animations_enabled:
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def _tick(self) -> None:
        if self.isVisible():
            self._offset = (self._offset + 0.018) % 1.4
            self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = area.height() / 2
        painter.setPen(QPen(_color("border"), 1))
        painter.setBrush(_color("bg"))
        painter.drawRoundedRect(area, radius, radius)
        busy = self.minimum() == self.maximum() == 0  # unknown size
        span = self.maximum() - self.minimum()
        fraction = (self.value() - self.minimum()) / span if span and self.value() >= self.minimum() else 0.0
        clip = QPainterPath()
        clip.addRoundedRect(area, radius, radius)
        painter.setClipPath(clip)
        if busy:
            left = area.left() + (self._offset - 0.3) * area.width()
            fill = QRectF(left, area.top(), area.width() * 0.3, area.height())
        else:
            fill = QRectF(area.left(), area.top(), area.width() * fraction, area.height())
        if fill.width() > 0:
            gradient = QLinearGradient(area.left(), 0, area.right(), 0)
            gradient.setColorAt(0, _color("blue_lo"))
            gradient.setColorAt(0.55, _color("blue"))
            gradient.setColorAt(1, _color("cyan"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(fill, radius, radius)
            if self.active and self.animations_enabled:
                x = fill.left() + (self._offset - 0.2) * max(fill.width(), 1)
                shine = QLinearGradient(x, 0, x + 70, 0)
                for stop, alpha in ((0, 0), (0.5, 120), (1, 0)):
                    shine.setColorAt(stop, QColor(255, 255, 255, alpha))
                painter.setBrush(shine)
                painter.drawRect(QRectF(x, area.top(), 70, area.height()).intersected(fill))
        if not busy:
            painter.setClipping(False)
            painter.setPen(_color("on_blue" if fraction > 0.52 else "text"))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, f"{int(fraction * 100)}%")
