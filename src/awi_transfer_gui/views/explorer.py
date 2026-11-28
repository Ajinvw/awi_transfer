"""File explorer: breadcrumbs, search and filters, list/grid, multi-select."""

from __future__ import annotations

import threading
from collections import deque
from pathlib import Path

from PySide6.QtCore import QModelIndex, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListView,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from awi_transfer import SourceEntry
from awi_transfer.preview import Category, category_of, decode_image

from ..i18n import human_size, tr
from ..models.file_model import FileModel, FilterProxy, Selection, matches
from .check_header import CheckHeader
from .tasks import Dispatcher, Worker, error_text

SEARCH_RESULT_LIMIT = 5000
THUMBNAIL_MAX_BYTES = 20 * 1024 * 1024
SIZE_FILTERS = (0, 1 << 20, 10 << 20, 100 << 20, 1 << 30)
DATE_FILTERS = (0, 7, 30, 365)


class ExplorerView(QWidget):
    selection_changed = Signal()
    entry_focused = Signal(object, object)  # source, entry or None
    location_changed = Signal()
    pin_requested = Signal(str, str)  # path, suggested name

    def __init__(self, browser: Worker, thumbnailer: Worker, dispatcher: Dispatcher, cache: Path) -> None:
        super().__init__()
        self.browser, self.thumbnailer, self.dispatcher, self.cache = browser, thumbnailer, dispatcher, cache
        self.source = None
        self.trail: list[SourceEntry] = []
        self.selection = Selection()
        self._generation = 0
        self._search_cancel: threading.Event | None = None
        self._thumb_cancel = threading.Event()
        self._thumb_requested: set[str] = set()

        self.model = FileModel(self.selection)
        self.proxy = FilterProxy()
        self.proxy.setSourceModel(self.model)
        self.model.selection_changed.connect(self.selection_changed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.scope_text = ""

        nav = QHBoxLayout()
        self.up_button = QPushButton(tr("explorer.up"))
        self.up_button.clicked.connect(self.go_up)
        nav.addWidget(self.up_button)
        self.crumbs = QHBoxLayout()
        nav.addLayout(self.crumbs)
        nav.addStretch()
        self.info_button = QPushButton("ⓘ")
        self.info_button.setAccessibleName(tr("explorer.info"))
        self.info_button.clicked.connect(self._show_scope)
        self.info_button.hide()
        nav.addWidget(self.info_button)
        self.pin_button = QPushButton(tr("explorer.pin"))
        self.pin_button.setToolTip(tr("explorer.pin_hint"))
        self.pin_button.clicked.connect(self._pin)
        nav.addWidget(self.pin_button)
        self.grid_check = QCheckBox(tr("explorer.grid"))
        self.grid_check.toggled.connect(self._toggle_grid)
        nav.addWidget(self.grid_check)
        layout.addLayout(nav)

        filters = QHBoxLayout()
        self.search = QLineEdit(placeholderText=tr("explorer.search"), clearButtonEnabled=True)
        self.search.setAccessibleName(tr("explorer.search"))
        filters.addWidget(self.search, 1)
        self.type_filter = QComboBox()
        self.type_filter.addItem(tr("explorer.filter.all_types"), "")
        for category in Category:
            self.type_filter.addItem(tr(f"explorer.filter.{category.value}"), category.value)
        self.size_filter = QComboBox()
        for size in SIZE_FILTERS:
            label = tr("explorer.filter.min_size", size=human_size(size)) if size else tr("explorer.filter.any_size")
            self.size_filter.addItem(label, size)
        self.date_filter = QComboBox()
        for days in DATE_FILTERS:
            label = tr("explorer.filter.days", days=days) if days else tr("explorer.filter.any_date")
            self.date_filter.addItem(label, days)
        for combo in (self.type_filter, self.size_filter, self.date_filter):
            combo.currentIndexChanged.connect(self._apply_filters)
            filters.addWidget(combo)
        self.search.textChanged.connect(self._apply_filters)
        self.deep_button = QPushButton(tr("explorer.search_deep"))
        self.deep_button.clicked.connect(self._toggle_deep_search)
        filters.addWidget(self.deep_button)
        self.clear_button = QPushButton(tr("explorer.clear_all"))
        self.clear_button.setToolTip(tr("explorer.clear_hint"))
        self.clear_button.clicked.connect(self.clear_all)
        self.clear_button.setEnabled(False)
        filters.addWidget(self.clear_button)
        layout.addLayout(filters)

        self.tree = QTreeView(sortingEnabled=True, rootIsDecorated=False, uniformRowHeights=True)
        self.header = CheckHeader(self.tree, self.shown_check_state)
        self.header.toggled.connect(self.toggle_all_shown)
        self.tree.setHeader(self.header)
        self.tree.setModel(self.proxy)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        header = self.header
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 80), (2, 90), (3, 130), (4, 180)):
            header.resizeSection(column, width)
        self.tree.setColumnHidden(4, True)

        self.grid = QListView()
        self.grid.setModel(self.proxy)
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setIconSize(QSize(96, 96))
        self.grid.setGridSize(QSize(130, 135))
        self.grid.setUniformItemSizes(True)
        self.grid.setWordWrap(True)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.grid.setSelectionModel(self.tree.selectionModel())

        self.views = QStackedWidget()
        for view in (self.tree, self.grid):
            view.setAccessibleName(tr("explorer.col.name"))
            view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            view.activated.connect(self._activate)
            self.views.addWidget(view)
        layout.addWidget(self.views, 1)
        self.tree.selectionModel().currentChanged.connect(self._focus_changed)

        footer = QHBoxLayout()
        self.message = QLabel(wordWrap=True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        footer.addWidget(self.message, 1)
        # The list header carries this box; the grid has no header, so it gets its own.
        self.grid_check_all = QCheckBox(tr("explorer.check_all"))
        self.grid_check_all.clicked.connect(lambda _: self.toggle_all_shown())
        self.grid_check_all.hide()
        footer.addWidget(self.grid_check_all)
        layout.addLayout(footer)
        self.model.selection_changed.connect(self._sync_check_boxes)
        self.selection_changed.connect(self._sync_check_boxes)
        for signal in (
            self.proxy.modelReset,
            self.proxy.rowsInserted,
            self.proxy.rowsRemoved,
            self.proxy.layoutChanged,
        ):
            signal.connect(self._sync_check_boxes)

        QShortcut(QKeySequence("Ctrl+F"), self, self.search.setFocus)
        QShortcut(QKeySequence("Ctrl+Shift+A"), self, self.toggle_all_shown)
        for view in (self.tree, self.grid):
            shortcut = QShortcut(QKeySequence("Backspace"), view, self.go_up)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)

        self._thumb_timer = QTimer(self, singleShot=True, interval=200)
        self._thumb_timer.timeout.connect(self._load_visible_thumbnails)
        self.grid.verticalScrollBar().valueChanged.connect(self._thumb_timer.start)

    def _pin(self) -> None:
        if self.source and self.source.can_copy and self.trail:
            name = self.trail[-1].name if len(self.trail) > 1 else self.source.label
            self.pin_requested.emit(self.source.explorer_path(self.trail), name)

    # -- navigation ------------------------------------------------------
    def set_source(self, source) -> None:
        if self.source is None or source is None or source.key != self.source.key:
            self.selection.entries.clear()
            self.selection_changed.emit()
        self.source = source
        self.search.clear()
        self.pin_button.setVisible(bool(source and source.can_copy))
        self.header.checkable = bool(source and source.can_copy)
        self.info_button.setVisible(source is not None)
        if source is None:
            self.trail = []
            self._reset_listing()
            return
        self.scope_text = self._scope_text(source)
        self.info_button.setToolTip(self.scope_text)
        self.trail = [source.root_entry()]
        self.reload()

    @staticmethod
    def _scope_text(source) -> str:
        root = getattr(source, "root", None)
        if root is None:
            return source.title
        return "\n".join(t for t in (f"{root.access_method} — {root.access_scope}", root.warning) if t)

    def _reset_listing(self) -> None:
        self._stop_search()
        self._thumb_cancel.set()
        self._thumb_cancel = threading.Event()
        self._thumb_requested.clear()
        self._generation += 1
        self.tree.setColumnHidden(4, True)
        self.model.set_rows([], bool(self.source and self.source.can_copy))
        self.entry_focused.emit(self.source, None)

    def reload(self) -> None:
        if not self.source:
            return
        self._reset_listing()
        self._rebuild_crumbs()
        self.message.setText(tr("explorer.loading"))
        generation, source, folder = self._generation, self.source, self.trail[-1]

        def done(rows: list[SourceEntry]) -> None:
            if generation != self._generation:
                return
            self.model.set_rows(rows, source.can_copy)
            self.message.setText(tr("explorer.items", count=len(rows)) if rows else tr("explorer.empty"))
            self.location_changed.emit()
            self._thumb_timer.start()

        def failed(exc: Exception) -> None:
            if generation == self._generation:
                self.message.setText(error_text(exc))
                self.location_changed.emit()

        self.browser.submit(lambda: source.list_children(folder), done, failed)

    def _rebuild_crumbs(self) -> None:
        while self.crumbs.count():
            widget = self.crumbs.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        first = max(0, len(self.trail) - 4)
        for index in range(first, len(self.trail)):
            name = self.trail[index].name or self.source.label
            if index == first and first:
                name = "… › " + name
            button = QPushButton((name[:28] + "…" if len(name) > 29 else name).replace("&", "&&"), flat=True)
            button.setToolTip(name)
            button.clicked.connect(lambda _=False, depth=index: self._go_to(depth))
            self.crumbs.addWidget(button)
        self.up_button.setEnabled(len(self.trail) > 1)

    def _go_to(self, depth: int) -> None:
        self.trail = self.trail[: depth + 1]
        self.search.clear()
        self.reload()

    def go_up(self) -> None:
        if len(self.trail) > 1:
            self._go_to(len(self.trail) - 2)

    def _activate(self, index: QModelIndex) -> None:
        entry = self.model.entry(self.proxy.mapToSource(index).row())
        if entry.is_directory and not self._search_cancel and self.tree.isColumnHidden(4):
            self.trail.append(entry)
            self.search.clear()
            self.reload()

    def _focus_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if current.isValid():
            self.entry_focused.emit(self.source, self.model.entry(self.proxy.mapToSource(current).row()))

    # -- selection -------------------------------------------------------
    def _show_scope(self) -> None:
        box = QMessageBox(QMessageBox.Icon.Information, tr("explorer.info"), "", parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(self.scope_text)
        box.exec()

    def shown_entries(self) -> list[SourceEntry]:
        rows = (self.proxy.mapToSource(self.proxy.index(r, 0)).row() for r in range(self.proxy.rowCount()))
        return [self.model.entry(r) for r in rows]

    def _is_checked(self, entry: SourceEntry) -> bool:
        return entry.ref in self.selection.entries or self.selection.covered_by_parent(entry)

    def shown_check_state(self) -> Qt.CheckState:
        shown = self.shown_entries()
        checked = sum(self._is_checked(e) for e in shown)
        if shown and checked == len(shown):
            return Qt.CheckState.Checked
        return Qt.CheckState.PartiallyChecked if checked else Qt.CheckState.Unchecked

    def toggle_all_shown(self) -> None:
        if self.model.checkable:
            everything = self.shown_check_state() == Qt.CheckState.Checked
            self.model.set_checked(self.shown_entries(), not everything)

    def _sync_check_boxes(self, *_: object) -> None:
        self.header.viewport().update()
        self.grid_check_all.setChecked(self.shown_check_state() == Qt.CheckState.Checked)
        self.clear_button.setEnabled(self._has_anything_to_clear())

    def _has_anything_to_clear(self) -> bool:
        text, category, size, days = self._filter_values()
        return bool(self.selection.entries or text or category or size or days)

    def clear_all(self) -> None:
        """Untick everything and reset the search box and filters."""
        searching = not self.tree.isColumnHidden(4)
        self.selection.entries.clear()
        for combo in (self.type_filter, self.size_filter, self.date_filter):
            combo.setCurrentIndex(0)
        self.search.clear()
        if searching:
            self.reload()  # leave the subfolder search results
        self.model.refresh_checks()
        self.selection_changed.emit()

    def selected_entries(self) -> list[SourceEntry]:
        return list(self.selection.entries.values())

    # -- filtering and search -------------------------------------------
    def _filter_values(self) -> tuple[str, str, int, int]:
        return (
            self.search.text().strip(),
            self.type_filter.currentData(),
            self.size_filter.currentData(),
            self.date_filter.currentData(),
        )

    def _apply_filters(self) -> None:
        self.proxy.set_filters(*self._filter_values())
        self._sync_check_boxes()
        self._thumb_timer.start()

    def _stop_search(self) -> None:
        if self._search_cancel:
            self._search_cancel.set()
            self._search_cancel = None
        self.deep_button.setText(tr("explorer.search_deep"))

    def _toggle_deep_search(self) -> None:
        if self._search_cancel:
            self._search_cancel.set()
            return
        if not self.source:
            return
        text, category, min_size, days = self._filter_values()
        if not (text or category or min_size or days):
            self.message.setText(tr("explorer.search_needs_filter"))
            self.search.setFocus()
            return
        self._reset_listing()
        cancel = self._search_cancel = threading.Event()
        self.deep_button.setText(tr("explorer.stop_search"))
        self.tree.setColumnHidden(4, False)
        generation, source, start = self._generation, self.source, self.trail[-1]

        def found(batch: list[SourceEntry]) -> None:
            if generation == self._generation:
                self.model.append_rows(batch)
                self.message.setText(tr("explorer.search_running", count=len(self.model.rows)))

        def work() -> bool:
            """Breadth-first search below the current folder. Returns True if incomplete."""
            queue, total, partial = deque([start]), 0, False
            while queue and not cancel.is_set() and not self.browser.closed.is_set():
                try:
                    children = source.list_children(queue.popleft())
                except Exception as exc:
                    if getattr(exc, "code", "") == "DEVICE_DISCONNECTED":
                        raise
                    partial = True
                    continue
                queue.extend(c for c in children if c.is_directory)
                batch = [c for c in children if matches(c, text.lower(), category, min_size, days)]
                batch = batch[: SEARCH_RESULT_LIMIT - total]
                total += len(batch)
                if batch:
                    self.dispatcher.post(lambda rows=batch: found(rows))
                if total >= SEARCH_RESULT_LIMIT:
                    return True
            return partial or cancel.is_set()

        def done(partial: bool) -> None:
            if generation == self._generation:
                self._search_cancel = None
                self.deep_button.setText(tr("explorer.search_deep"))
                suffix = tr("explorer.search_partial") if partial else ""
                self.message.setText(tr("explorer.search_results", count=len(self.model.rows), partial=suffix))

        def failed(exc: Exception) -> None:
            if generation == self._generation:
                self._stop_search()
                self.message.setText(error_text(exc))

        self.browser.submit(work, done, failed)

    # -- grid and lazy thumbnails ---------------------------------------
    def _toggle_grid(self, grid: bool) -> None:
        self.views.setCurrentIndex(1 if grid else 0)
        self.grid_check_all.setVisible(grid and self.model.checkable)
        self._thumb_timer.start()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._thumb_timer.start()

    def _load_visible_thumbnails(self) -> None:
        """Decode only what is on screen, one at a time."""
        if self.views.currentIndex() != 1 or not self.source:
            return
        area = self.grid.viewport().rect()
        for row in range(self.proxy.rowCount()):
            index = self.proxy.index(row, 0)
            if not self.grid.visualRect(index).intersects(area):
                continue
            entry = self.model.entry(self.proxy.mapToSource(index).row())
            if (
                entry.is_directory
                or entry.ref in self._thumb_requested
                or not entry.available
                or category_of(entry.extension) is not Category.IMAGE
                or entry.extension == "svg"
                or entry.size is None
                or entry.size > THUMBNAIL_MAX_BYTES
            ):
                continue
            self._thumb_requested.add(entry.ref)
            self._request_thumbnail(entry)

    def _request_thumbnail(self, entry: SourceEntry) -> None:
        source, cancel, generation = self.source, self._thumb_cancel, self._generation

        def work():
            if cancel.is_set():
                return None
            return decode_image(source.fetch(entry, self.cache, cancel), 96)

        def done(image) -> None:
            if image is None or generation != self._generation:
                return
            picture = QImage(image.rgba, image.width, image.height, image.width * 4, QImage.Format.Format_RGBA8888)
            self.model.set_thumbnail(entry.ref, QIcon(QPixmap.fromImage(picture.copy())))

        self.thumbnailer.submit(work, done)

    def shutdown(self) -> None:
        self._stop_search()
        self._thumb_cancel.set()
