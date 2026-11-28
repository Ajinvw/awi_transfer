"""Transfer monitor: queue, per-file and overall progress, controls and job log."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from awi_transfer import EventType, JobEvent, JobProgress, ManifestItem

from ..i18n import human_duration, human_size, tr
from ..theme import colors
from .animation import GlowBar, TransferAnimation

STATE_COLORS = {
    "VERIFIED": "ok", "COPYING": "text", "VERIFYING": "text", "RETRY_WAIT": "warn", "INTERRUPTED": "warn",
    "NEEDS_RECHECK": "warn", "UNAVAILABLE": "warn", "FAILED": "bad", "SKIPPED": "muted", "PENDING": "muted",
}  # fmt: skip
JOB_MODES = {
    "RUNNING": "active", "PLANNING": "active", "PAUSED": "paused", "COMPLETED": "done",
    "COMPLETED_WITH_ERRORS": "warning", "INTERRUPTED": "warning", "CANCELLED": "warning", "READY": "idle",
}  # fmt: skip


class StatTile(QFrame):
    def __init__(self, caption: str) -> None:
        super().__init__(objectName="tile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(0)
        self.value = QLabel("–", objectName="tileValue")
        self.value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.value)
        layout.addWidget(QLabel(caption, objectName="tileCaption"))

    def set(self, text: str) -> None:
        self.value.setText(text)
        self.value.setToolTip(text)


class QueueModel(QAbstractTableModel):
    COLUMNS = ("path", "size", "state", "retries", "error")

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[Any]] = []
        self.by_id: dict[int, int] = {}

    def load(self, items: list[ManifestItem]) -> None:
        self.beginResetModel()
        self.rows = [
            [i.relative_path, i.size, i.state.value, i.retries, i.error_message or i.note]
            for i in items
            if not i.is_directory or i.error_code
        ]
        ids = [i.id for i in items if not i.is_directory or i.error_code]
        self.by_id = {item_id: row for row, item_id in enumerate(ids)}
        self.endResetModel()

    def update_item(self, data: dict[str, Any]) -> None:
        row = self.by_id.get(data["item_id"])
        if row is None:
            return
        self.rows[row][2] = data["state"]
        if data["message"] or data["state"] in ("VERIFIED", "PENDING"):
            self.rows[row][4] = data["message"]
        self.dataChanged.emit(self.index(row, 0), self.index(row, 4))

    def add_retry(self, item_id: int) -> None:
        if (row := self.by_id.get(item_id)) is not None:
            self.rows[row][3] += 1
            self.dataChanged.emit(self.index(row, 3), self.index(row, 3))

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return tr(f"monitor.col.{self.COLUMNS[section]}")
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if role == Qt.ItemDataRole.ForegroundRole and index.column() == 2:
            name = STATE_COLORS.get(self.rows[index.row()][2])
            return QBrush(QColor(colors[name])) if name else None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            value = self.rows[index.row()][index.column()]
            return human_size(value) if index.column() == 1 else str(value)
        return None


class TransferPanel(QWidget):
    pause_clicked = Signal()
    resume_clicked = Signal()
    cancel_clicked = Signal()
    retry_clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        outer = QHBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        split = QSplitter(Qt.Orientation.Horizontal)
        outer.addWidget(split)

        left = QWidget()
        layout = QVBoxLayout(left)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(6)
        self.status = QLabel(tr("monitor.idle"), wordWrap=True, objectName="section")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.animation = TransferAnimation()
        self.animation.set_mode("idle", tr("monitor.idle_hint"))
        layout.addWidget(self.animation)
        self.current = QLabel(objectName="muted")
        self.current.setTextFormat(Qt.TextFormat.PlainText)
        self.current.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.details = QWidget()
        detail_layout = QVBoxLayout(self.details)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setSpacing(6)
        bars = QFormLayout()
        bars.setVerticalSpacing(5)
        self.file_bar, self.total_bar = GlowBar(), GlowBar()
        self.file_bar.setAccessibleName(tr("monitor.file"))
        self.total_bar.setAccessibleName(tr("monitor.overall"))
        detail_layout.addWidget(self.current)
        bars.addRow(tr("monitor.file"), self.file_bar)
        bars.addRow(tr("monitor.overall"), self.total_bar)
        detail_layout.addLayout(bars)
        tiles = QHBoxLayout()
        self.tiles = {name: StatTile(tr(f"monitor.tile.{name}")) for name in ("speed", "files", "data", "time")}
        for tile, stretch in zip(self.tiles.values(), (4, 3, 7, 5), strict=True):
            tiles.addWidget(tile, stretch)
        detail_layout.addLayout(tiles)
        self.details.hide()
        layout.addWidget(self.details)

        buttons = QHBoxLayout()
        self.pause_button = QPushButton(tr("monitor.pause"))
        self.resume_button = QPushButton(tr("monitor.resume"), objectName="primary")
        self.cancel_button = QPushButton(tr("monitor.cancel"))
        self.retry_button = QPushButton(tr("monitor.retry"))
        for button, signal in (
            (self.pause_button, self.pause_clicked),
            (self.resume_button, self.resume_clicked),
            (self.cancel_button, self.cancel_clicked),
            (self.retry_button, self.retry_clicked),
        ):
            button.clicked.connect(signal)
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        layout.addStretch()

        tabs = QTabWidget()
        self.queue = QueueModel()
        self.table = QTreeView(rootIsDecorated=False, uniformRowHeights=True, alternatingRowColors=True)
        self.table.setModel(self.queue)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.header().setStretchLastSection(True)
        self.table.header().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((280, 90, 120, 60)):
            self.table.header().resizeSection(column, width)
        self.log = QPlainTextEdit(readOnly=True, maximumBlockCount=2000)
        tabs.addTab(self.table, tr("monitor.queue"))
        tabs.addTab(self.log, tr("monitor.log"))

        split.addWidget(left)
        split.addWidget(tabs)
        split.setChildrenCollapsible(False)
        split.setStretchFactor(1, 1)
        split.setSizes([640, 660])
        self.set_controls(running=False)

    def set_controls(
        self, *, running: bool, paused: bool = False, resumable: bool = False, retry: bool = False
    ) -> None:
        self.pause_button.setEnabled(running and not paused)
        self.resume_button.setEnabled((running and paused) or (not running and resumable))
        self.cancel_button.setEnabled(running)
        self.retry_button.setEnabled(not running and retry)

    def reset(self, source_icon: str = "phone") -> None:
        self.queue.load([])
        self.log.clear()
        self.file_bar.setValue(0)
        self.total_bar.setValue(0)
        self.current.clear()
        for tile in self.tiles.values():
            tile.set("–")
        self.animation.set_mode("idle")
        self.animation.set_source(source_icon)
        self.details.show()

    def set_animations_enabled(self, enabled: bool) -> None:
        self.animation.set_animations_enabled(enabled)
        for bar in (self.file_bar, self.total_bar):
            bar.animations_enabled = enabled
            bar.set_active(bar.active)

    def show_state(self, state: str, text: str) -> None:
        """Match the headline, animation and bars to a job state."""
        self.status.setText(text)
        mode = JOB_MODES.get(state, "idle")
        caption = "" if mode == "active" else tr(f"state.{state}")
        self.animation.set_mode(mode, caption or self.animation.caption)
        for bar in (self.file_bar, self.total_bar):
            bar.set_active(mode == "active")

    def fail(self, message: str) -> None:
        self.status.setText(message)
        self.animation.set_mode("warning", message)
        for bar in (self.file_bar, self.total_bar):
            bar.set_active(False)

    def finish(self) -> None:
        """Drop the per-file display once no job is running."""
        self.current.clear()
        self.file_bar.setRange(0, 1000)
        self.file_bar.reset()
        for bar in (self.file_bar, self.total_bar):
            bar.set_active(False)
        self.tiles["speed"].set("–")

    def show_progress(self, p: JobProgress) -> None:
        self.current.setText(tr("monitor.current", path=p.current_file) if p.current_file else "")
        if p.current_size:
            self.file_bar.setRange(0, 1000)
            self.file_bar.setValue(int(1000 * min(1, p.current_bytes / p.current_size)))
        else:  # unknown size: show activity rather than inventing a percentage
            self.file_bar.setRange(0, 0 if p.current_size is None and p.current_item_id else 1000)
        done = p.done_bytes + p.current_bytes
        if p.total_bytes and not p.unknown_size_files:
            fraction = done / p.total_bytes
        else:
            fraction = p.done_files / p.total_files if p.total_files else 0
        fraction = min(1, fraction)
        self.total_bar.setValue(int(1000 * fraction))
        self.animation.set_progress(fraction, p.speed_bps)
        if self.animation.mode == "active":
            self.animation.caption = (
                tr(
                    "monitor.verifying" if p.phase != "copying" else "monitor.copying",
                    name=p.current_file.rsplit("/", 1)[-1],
                )
                if p.current_file
                else ""
            )
        estimate = tr("monitor.estimate") if p.unknown_size_files else ""
        self.tiles["speed"].set(f"{human_size(p.speed_bps)}/s")
        self.tiles["files"].set(f"{p.done_files} / {p.total_files}")
        self.tiles["data"].set(f"{human_size(done)} / {human_size(p.total_bytes)}{estimate}")
        remaining = human_duration(p.eta) if p.eta is not None else "–"
        self.tiles["time"].set(f"{human_duration(p.elapsed)} · {remaining}")

    def handle_event(self, event: JobEvent) -> None:
        if event.type is EventType.PLAN_PROGRESS:
            text = tr("setup.scanning", count=event.data["discovered"])
            self.status.setText(text)
            self.animation.caption = text
            self.animation.update()
        elif event.type is EventType.PROGRESS:
            self.show_progress(event.data["progress"])
        elif event.type is EventType.ITEM_STATE:
            self.queue.update_item(event.data)
            row = self.queue.by_id.get(event.data["item_id"])
            if event.data["state"] == "COPYING" and row is not None:
                self.table.scrollTo(self.queue.index(row, 0))
        elif event.type is EventType.RETRY:
            self.queue.add_retry(event.data["item_id"])
        elif event.type is EventType.LOG:
            self.log.appendPlainText(f"[{event.data['level']}] {event.data['message']}")
        elif event.type is EventType.JOB_STATE:
            text = tr(f"state.{event.data['state']}")
            if event.data["message"]:
                text = f"{text}. {event.data['message']}"
            self.show_state(event.data["state"], text)
