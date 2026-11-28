from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QIcon

from awi_transfer import SourceEntry
from awi_transfer.preview import category_of

from ..i18n import human_size, human_time, tr
from ..views import icons

SortRole = Qt.ItemDataRole.UserRole + 1
COLUMNS = ("name", "type", "size", "modified", "location")


class Selection:
    """Checked entries, kept across folder navigation within one source."""

    def __init__(self) -> None:
        self.entries: dict[str, SourceEntry] = {}

    def covered_by_parent(self, entry: SourceEntry) -> bool:
        return any(
            p.is_directory and len(entry.path) > len(p.path) and entry.path[: len(p.path)] == p.path
            for p in self.entries.values()
        )


class FileModel(QAbstractTableModel):
    selection_changed = Signal()

    def __init__(self, selection: Selection) -> None:
        super().__init__()
        self.selection = selection
        self.rows: list[SourceEntry] = []
        self.checkable = False
        self.thumbnails: dict[str, QIcon] = {}

    def set_rows(self, rows: list[SourceEntry], checkable: bool) -> None:
        self.beginResetModel()
        self.rows = sorted(rows, key=lambda e: (not e.is_directory, e.name.lower()))
        self.checkable = checkable
        self.thumbnails.clear()
        self.endResetModel()

    def append_rows(self, rows: list[SourceEntry]) -> None:
        if rows:
            self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows) + len(rows) - 1)
            self.rows.extend(rows)
            self.endInsertRows()

    def entry(self, row: int) -> SourceEntry:
        return self.rows[row]

    def set_thumbnail(self, ref: str, icon: QIcon) -> None:
        self.thumbnails[ref] = icon
        for row, entry in enumerate(self.rows):
            if entry.ref == ref:
                index = self.index(row, 0)
                self.dataChanged.emit(index, index, [Qt.ItemDataRole.DecorationRole])

    def refresh_checks(self) -> None:
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, 0))

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            if section == 0 and self.checkable:
                return ""  # CheckHeader paints the check box and its caption here
            return tr(f"explorer.col.{COLUMNS[section]}")
        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self.checkable and index.column() == 0:
            if not self.selection.covered_by_parent(self.rows[index.row()]):
                flags |= Qt.ItemFlag.ItemIsUserCheckable
        return flags

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        entry = self.rows[index.row()]
        column = COLUMNS[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            if column == "name":
                return entry.name
            if column == "type":
                if not entry.available:
                    return tr("explorer.unavailable")
                if entry.is_directory:
                    return tr("explorer.folder")
                return entry.extension.upper() or tr("explorer.file")
            if column == "size":
                return "" if entry.is_directory else human_size(entry.size)
            if column == "modified":
                return human_time(entry.modified_time)
            return "/".join(entry.path[:-1])
        if role == SortRole:
            # Folders sort ahead of files in ascending order.
            group = "0" if entry.is_directory else "1"
            if column == "size":
                return -1.0 if entry.size is None else float(entry.size)
            if column == "modified":
                return entry.modified_time or 0.0
            return group + str(self.data(index)).lower()
        if column != "name":
            return None
        if role == Qt.ItemDataRole.DecorationRole:
            if entry.ref in self.thumbnails:
                return self.thumbnails[entry.ref]
            if entry.is_directory:
                return icons.icon("folder")
            category = category_of(entry.extension).value
            return icons.icon(category if category in ("image", "video", "audio") else "file")
        if role == Qt.ItemDataRole.CheckStateRole and self.checkable:
            checked = entry.ref in self.selection.entries or self.selection.covered_by_parent(entry)
            return Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        if role == Qt.ItemDataRole.ToolTipRole:
            if not entry.available:
                return entry.unavailable_reason
            return tr("explorer.covered") if self.selection.covered_by_parent(entry) else entry.name
        return None

    def setData(self, index: QModelIndex, value: Any, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if role != Qt.ItemDataRole.CheckStateRole or not self.checkable:
            return False
        self.set_checked([self.rows[index.row()]], Qt.CheckState(value) == Qt.CheckState.Checked)
        return True

    def set_checked(self, entries: list[SourceEntry], checked: bool) -> None:
        for entry in entries:
            if checked:
                if not self.selection.covered_by_parent(entry):
                    self.selection.entries[entry.ref] = entry
            else:
                self.selection.entries.pop(entry.ref, None)
        self.refresh_checks()
        self.selection_changed.emit()


class FilterProxy(QSortFilterProxyModel):
    def __init__(self) -> None:
        super().__init__()
        self.setSortRole(SortRole)
        self.text = ""
        self.category = ""
        self.min_size = 0
        self.max_age_days = 0

    def set_filters(self, text: str, category: str, min_size: int, max_age_days: int) -> None:
        self.beginFilterChange()
        self.text, self.category = text.lower(), category
        self.min_size, self.max_age_days = min_size, max_age_days
        self.endFilterChange()

    def matches(self, entry: SourceEntry) -> bool:
        return matches(entry, self.text, self.category, self.min_size, self.max_age_days)

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        entry = self.sourceModel().entry(row)
        # Folders stay visible under type filters so that navigation keeps working.
        if entry.is_directory and not self.text:
            return True
        return self.matches(entry)


def matches(entry: SourceEntry, text: str, category: str, min_size: int, max_age_days: int) -> bool:
    if text and text not in entry.name.lower():
        return False
    if (category or min_size or max_age_days) and entry.is_directory:
        return False
    if category and category_of(entry.extension).value != category:
        return False
    if min_size and (entry.size is None or entry.size < min_size):
        return False
    if max_age_days:
        if entry.modified_time is None or time.time() - entry.modified_time > max_age_days * 86400:
            return False
    return True
