"""The per-file results table: status filtering and buttons on each row."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QModelIndex,
    QRect,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from awi_transfer import ItemState, ManifestItem, TransferError
from awi_transfer.core.paths import display_path, long_path, safe_join

from ..i18n import human_size, tr
from ..theme import colors

#: Result groups in the order their tiles are shown, with the theme colour of each.
GROUPS = (
    ("copied", "ok"), ("failed", "bad"), ("unavailable", "warn"), ("recheck", "warn"),
    ("skipped", "muted"), ("pending", "muted"),
)  # fmt: skip
PROBLEM_GROUPS = ("failed", "unavailable", "recheck")
_GROUP_OF = {
    ItemState.VERIFIED: "copied",
    ItemState.FAILED: "failed",
    ItemState.UNAVAILABLE: "unavailable",
    ItemState.NEEDS_RECHECK: "recheck",
    ItemState.SKIPPED: "skipped",
}
ACTIONS = ("retry", "show", "details")
ItemRole = Qt.ItemDataRole.UserRole + 1


def group_of(item: ManifestItem) -> str:
    return _GROUP_OF.get(item.state, "pending")


def can_retry(item: ManifestItem) -> bool:
    return group_of(item) in PROBLEM_GROUPS


def explorer_target(destination: Path, item: ManifestItem) -> tuple[str, bool] | None:
    """(path, select it?) to show in File Explorer: the copied file, else its nearest existing folder."""
    if item.final_path and os.path.exists(long_path(item.final_path)):
        return os.path.normpath(display_path(item.final_path)), True
    try:
        wanted = Path(display_path(safe_join(destination, item.dest_relative)))
    except TransferError:
        wanted = Path(destination)
    for folder in (wanted.parent, *wanted.parent.parents):
        if folder.is_dir():
            return os.path.normpath(str(folder)), False
    return None


def view_in_explorer(destination: Path, item: ManifestItem) -> bool:
    """Show the item in File Explorer. Nothing that was copied is ever opened or run."""
    target = explorer_target(destination, item)
    if target is None:
        return False
    path, select = target
    # One command line without a shell. Windows names cannot contain the quote character.
    subprocess.Popen(f'explorer.exe /select,"{path}"' if select else f'explorer.exe "{path}"')
    return True


class ResultsModel(QAbstractTableModel):
    COLUMNS = ("file", "size", "status", "details", "actions")

    def __init__(self, items: list[ManifestItem]) -> None:
        super().__init__()
        # Folders only matter here when something went wrong with them.
        self.items = [i for i in items if not i.is_directory or i.state is not ItemState.VERIFIED]

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return tr(f"results.col.{self.COLUMNS[section]}")
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        item = self.items[index.row()]
        column = self.COLUMNS[index.column()]
        if role == ItemRole:
            return item
        if role == Qt.ItemDataRole.ForegroundRole and column == "status":
            return QBrush(QColor(colors[dict(GROUPS)[group_of(item)]]))
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            if column == "file":
                return item.relative_path + ("\\" if item.is_directory else "")
            if column == "size":
                return "" if item.is_directory else human_size(item.size)
            if column == "status":
                return tr(f"results.status.{group_of(item)}")
            if column == "details":
                return item.error_message or item.note
            return tr("results.actions_hint") if role == Qt.ItemDataRole.ToolTipRole else ""
        return None


class ResultsFilter(QSortFilterProxyModel):
    def __init__(self) -> None:
        super().__init__()
        self.group = "all"
        self.text = ""

    def set_filter(self, group: str, text: str) -> None:
        self.beginFilterChange()
        self.group, self.text = group, text.strip().lower()
        self.endFilterChange()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        item = self.sourceModel().items[row]
        group = group_of(item)
        if self.group == "problems" and group not in PROBLEM_GROUPS:
            return False
        if self.group not in ("all", "problems") and group != self.group:
            return False
        return not self.text or self.text in item.relative_path.lower() or self.text in item.error_message.lower()


class ActionDelegate(QStyledItemDelegate):
    """Draws the row buttons. Drawing them, rather than making widgets, stays fast for huge jobs."""

    triggered = Signal(str, object)  # action, ManifestItem

    def __init__(self, parent: QWidget, retry_allowed: bool) -> None:
        super().__init__(parent)
        self.retry_allowed = retry_allowed

    def enabled(self, action: str, item: ManifestItem) -> bool:
        return action != "retry" or (self.retry_allowed and can_retry(item))

    @staticmethod
    def button_rects(cell: QRect) -> dict[str, QRect]:
        width = (cell.width() - 4 * (len(ACTIONS) + 1)) // len(ACTIONS)
        return {
            name: QRect(cell.left() + 4 + i * (width + 4), cell.top() + 3, width, cell.height() - 6)
            for i, name in enumerate(ACTIONS)
        }

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(270, 32)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, QColor(colors["blue"]))
        item = index.data(ItemRole)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for name, rect in self.button_rects(option.rect).items():
            active = self.enabled(name, item)
            primary = active and name == "retry"
            painter.setPen(QPen(QColor(colors["blue_hi" if active else "border"]), 1))
            painter.setBrush(QColor(colors["blue" if primary else "raised" if active else "panel"]))
            painter.drawRoundedRect(QRectF(rect), 6, 6)
            painter.setPen(QColor("#ffffff" if primary else colors["text" if active else "muted"]))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, tr(f"results.action.{name}"))
        painter.restore()

    def editorEvent(self, event, model, option, index) -> bool:
        if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            item = index.data(ItemRole)
            for name, rect in self.button_rects(option.rect).items():
                if rect.contains(event.position().toPoint()) and self.enabled(name, item):
                    self.triggered.emit(name, item)
                    return True
        return False
