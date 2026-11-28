from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from awi_transfer import TransferManager
from awi_transfer.models.job import RESUMABLE_JOB_STATES

from ..i18n import human_time, tr

ACTIONS = ("resume", "retry", "summary", "compare", "export", "open", "delete")
UNFINISHED_ACTIONS = ("resume", "summary", "open", "delete")
COLUMNS = ("created", "device", "state", "files", "destination")


class HistoryPanel(QWidget):
    action = Signal(str, str)  # action, job id

    def __init__(
        self,
        manager: TransferManager,
        *,
        unfinished_only: bool = False,
        running_job: Callable[[], str] = lambda: "",
    ) -> None:
        """With ``unfinished_only`` it lists jobs that can be resumed, except the one now running."""
        super().__init__()
        self.manager = manager
        self.unfinished_only, self.running_job = unfinished_only, running_job
        layout = QVBoxLayout(self)
        self.empty = QLabel(tr("home.no_interrupted"), objectName="muted")
        self.empty.setVisible(False)
        layout.addWidget(self.empty)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([tr(f"history.col.{c}") for c in COLUMNS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.buttons: dict[str, QPushButton] = {}
        for name in UNFINISHED_ACTIONS if unfinished_only else ACTIONS:
            button = self.buttons[name] = QPushButton(tr(f"history.{name}"))
            if unfinished_only and name == "resume":
                button.setObjectName("primary")
            button.clicked.connect(lambda _=False, n=name: self._emit(n))
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        if unfinished_only:
            self.table.itemDoubleClicked.connect(lambda _: self._emit("resume"))
        self._update_buttons()

    def jobs(self) -> list:
        jobs = self.manager.list_jobs()
        if not self.unfinished_only:
            return jobs
        running = self.running_job()
        return [j for j in jobs if j.state in RESUMABLE_JOB_STATES and j.id != running]

    def refresh(self) -> None:
        selected = self.current_job()
        jobs = self.jobs()
        self.table.clearSelection()
        self.table.setRowCount(len(jobs))
        self.empty.setVisible(self.unfinished_only and not jobs)
        for row, job in enumerate(jobs):
            counts = self.manager.repository.counts(job.id)
            values = (
                human_time(job.created_at),
                str(job.device.get("display_name", "")),
                tr(f"state.{job.state.value}"),
                f"{counts['VERIFIED']} / {sum(counts.values())}",
                job.destination,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, job.id)
                item.setToolTip(job.message or value)
                self.table.setItem(row, column, item)
            if job.id == selected:
                self.table.selectRow(row)
        if self.unfinished_only and jobs and not self.current_job():
            self.table.selectRow(0)
        self._update_buttons()

    def current_job(self) -> str:
        items = self.table.selectedItems()
        return items[0].data(Qt.ItemDataRole.UserRole) if items else ""

    def _update_buttons(self) -> None:
        job_id = self.current_job()
        record = self.manager.repository.get_job(job_id) if job_id else None
        for name, button in self.buttons.items():
            enabled = record is not None
            if enabled and name == "resume":
                enabled = record.state not in ("COMPLETED", "COMPLETED_WITH_ERRORS")
            button.setEnabled(enabled)

    def _emit(self, name: str) -> None:
        if job_id := self.current_job():
            self.action.emit(name, job_id)
