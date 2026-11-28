"""A list header whose first column carries the "Check all shown" check box."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QHeaderView, QWidget

from ..i18n import tr
from ..theme import colors

BOX = 15
LEFT = 6


class CheckHeader(QHeaderView):
    toggled = Signal()

    def __init__(self, parent: QWidget, state: Callable[[], Qt.CheckState]) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.state = state
        self.checkable = False
        self._pressed = False
        self.setSectionsClickable(True)
        self.setMinimumHeight(34)

    def label(self) -> str:
        return tr("explorer.check_all_header")

    def check_rect(self) -> QRect:
        """The clickable area: the box and its caption. The rest of the header sorts."""
        bold = QFont(self.font())
        bold.setBold(True)
        from PySide6.QtGui import QFontMetrics

        width = LEFT + BOX + 8 + QFontMetrics(bold).horizontalAdvance(self.label()) + 8
        return QRect(self.sectionViewportPosition(0), 0, min(width, self.sectionSize(0)), self.height())

    def paintSection(self, painter: QPainter, rect: QRect, index: int) -> None:
        painter.save()
        super().paintSection(painter, rect, index)
        painter.restore()
        if index != 0 or not self.checkable:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(rect.left() + LEFT, rect.center().y() - BOX / 2, BOX, BOX)
        state = self.state()
        filled = state != Qt.CheckState.Unchecked
        painter.setPen(QPen(QColor(colors["cyan" if filled else "muted"]), 1))
        painter.setBrush(QColor(colors["blue" if filled else "bg"]))
        painter.drawRoundedRect(box, 4, 4)
        painter.setPen(QPen(QColor("#ffffff"), 2.2))
        if state == Qt.CheckState.Checked:
            painter.drawPolyline(
                QPolygonF(
                    [box.topLeft() + QPointF(3.2, 8), box.topLeft() + QPointF(6.2, 11),
                     box.topLeft() + QPointF(12, 4.5)]
                )
            )  # fmt: skip
        elif state == Qt.CheckState.PartiallyChecked:
            painter.drawLine(box.center() - QPointF(4, 0), box.center() + QPointF(4, 0))
        bold = QFont(painter.font())
        bold.setBold(True)
        painter.setFont(bold)
        painter.setPen(QColor(colors["text"]))
        text = QRect(int(box.right()) + 8, rect.top(), rect.right() - int(box.right()) - 8, rect.height())
        painter.drawText(text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.label())
        painter.restore()

    def _hits_box(self, event) -> bool:
        return (
            self.checkable
            and event.button() == Qt.MouseButton.LeftButton
            and self.check_rect().contains(event.position().toPoint())
        )

    def mousePressEvent(self, event) -> None:
        self._pressed = self._hits_box(event)
        if not self._pressed:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._pressed:
            self._pressed = False
            if self._hits_box(event):
                self.toggled.emit()
            return
        super().mouseReleaseEvent(event)
