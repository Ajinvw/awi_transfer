"""Transfer setup, collision, summary, settings, diagnostics, help and about dialogs."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableView,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from awi_transfer import (
    CollisionPolicy,
    TransferError,
    TransferJob,
    TransferManager,
    VerifyMode,
    __version__,
    diagnostics,
)
from awi_transfer.locations import SourceLocation, parse_location
from awi_transfer.settings import AppSettings, apply_folder_template

from .. import theme
from ..i18n import human_size, tr
from ..views import shell_picker
from ..views.results_table import (
    GROUPS,
    PROBLEM_GROUPS,
    ActionDelegate,
    ItemRole,
    ResultsFilter,
    ResultsModel,
    can_retry,
    group_of,
    view_in_explorer,
)


def policy_combo(current: str) -> QComboBox:
    combo = QComboBox()
    for policy in CollisionPolicy:
        combo.addItem(tr(f"policy.{policy.value}"), policy.value)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


def verify_combo(current: str) -> QComboBox:
    combo = QComboBox()
    for mode in VerifyMode:
        combo.addItem(tr(f"verify.{mode.value}"), mode.value)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


def folder_row(edit: QLineEdit, parent: QWidget) -> QWidget:
    widget = QWidget()
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    button = QPushButton(tr("setup.browse"))

    def browse() -> None:
        if path := QFileDialog.getExistingDirectory(parent, tr("setup.pick_folder"), edit.text()):
            edit.setText(str(Path(path)))

    button.clicked.connect(browse)
    layout.addWidget(edit, 1)
    layout.addWidget(button)
    return widget


class TransferSettingsDialog(QDialog):
    """How to copy: existing files, verification and sub-folder naming."""

    def __init__(self, parent: QWidget, settings: AppSettings, *, device: str = "", root: str = "") -> None:
        super().__init__(parent)
        self.settings = replace(settings)
        self._device, self._root = device or "My device", root or "Storage"
        self.setWindowTitle(tr("transfer.title"))
        self.setMinimumWidth(640)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("transfer.intro"), wordWrap=True))
        form = QFormLayout()
        self.collision = policy_combo(settings.collision_policy)
        form.addRow(tr("setup.collision"), self.collision)
        self.verify = verify_combo(settings.verify_mode)
        form.addRow(tr("setup.verify"), self.verify)
        self.template = QLineEdit(settings.folder_template)
        form.addRow(tr("setup.template"), self.template)
        form.addRow("", QLabel(tr("setup.template_hint"), wordWrap=True))
        self.example = QLineEdit(readOnly=True)
        form.addRow(tr("setup.final"), self.example)
        self.timestamps = QCheckBox(tr("settings.timestamps"))
        self.timestamps.setChecked(settings.preserve_timestamps)
        form.addRow("", self.timestamps)
        self.keep_going = QCheckBox(tr("settings.continue"))
        self.keep_going.setChecked(settings.continue_on_error)
        form.addRow("", self.keep_going)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        save = buttons.addButton(tr("transfer.save"), QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("primary")
        save.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.template.textChanged.connect(self._update_example)
        self._update_example()

    def _update_example(self) -> None:
        base = Path(self.settings.default_destination or tr("transfer.your_destination"))
        target = apply_folder_template(base, self.template.text(), device=self._device, root=self._root)
        self.example.setText(str(target))
        self.example.setCursorPosition(0)

    def accept(self) -> None:
        self.settings = replace(
            self.settings,
            collision_policy=self.collision.currentData(),
            verify_mode=self.verify.currentData(),
            folder_template=self.template.text().strip(),
            preserve_timestamps=self.timestamps.isChecked(),
            continue_on_error=self.keep_going.isChecked(),
            transfer_settings_confirmed=True,
        )
        super().accept()


class LocationDialog(QDialog):
    """Name a source location chosen in the Windows folder dialog or typed as a path."""

    def __init__(self, parent: QWidget, path: str = "", name: str = "") -> None:
        super().__init__(parent)
        self.location: SourceLocation | None = None
        self.setWindowTitle(tr("locations.add"))
        self.setMinimumWidth(620)
        layout = QVBoxLayout(self)
        intro = QLabel(tr("locations.intro"), wordWrap=True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.path = QLineEdit(path, placeholderText=tr("locations.placeholder"))
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addWidget(self.path, 1)
        browse = QPushButton(tr("setup.browse"))
        browse.clicked.connect(self._browse)
        row_layout.addWidget(browse)
        form.addRow(tr("locations.path"), row)
        self.name = QLineEdit(name)
        self.name.setMaxLength(60)
        form.addRow(tr("locations.name"), self.name)
        layout.addLayout(form)
        self.error = QLabel(wordWrap=True)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        save = buttons.addButton(tr("locations.save"), QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("primary")
        save.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse(self) -> None:
        try:
            chosen = shell_picker.pick_folder(int(self.winId()), tr("locations.pick_title"))
        except OSError as exc:
            self.error.setText(str(exc))
            return
        if chosen:
            self.path.setText(chosen)
            self.error.clear()
            if not self.name.text().strip():
                self.name.setText(chosen.rstrip("\\/").rsplit("\\", 1)[-1])

    def accept(self) -> None:
        try:
            location = parse_location(self.path.text(), self.name.text())
        except TransferError as exc:
            self.error.setText(exc.user_message)
            return
        if location.kind == "folder" and not Path(location.path).is_dir():
            self.error.setText(tr("locations.folder_missing", path=location.path))
            return
        self.location = location
        super().accept()


def ask_collision(parent: QWidget, path: str) -> tuple[CollisionPolicy, bool]:
    box = QMessageBox(QMessageBox.Icon.Question, tr("collision.title"), "", parent=parent)
    box.setTextFormat(box.textFormat().PlainText)
    box.setText(tr("collision.text", path=path))
    skip = box.addButton(tr("collision.skip"), QMessageBox.ButtonRole.RejectRole)
    overwrite = box.addButton(tr("collision.overwrite"), QMessageBox.ButtonRole.DestructiveRole)
    rename = box.addButton(tr("collision.rename"), QMessageBox.ButtonRole.AcceptRole)
    remember = QCheckBox(tr("collision.all"))
    box.setCheckBox(remember)
    box.setDefaultButton(skip)
    box.setEscapeButton(skip)
    box.exec()
    clicked = box.clickedButton()
    policy = CollisionPolicy.SKIP
    if clicked is overwrite:
        policy = CollisionPolicy.OVERWRITE
    elif clicked is rename:
        policy = CollisionPolicy.RENAME
    return policy, remember.isChecked()


class ResultBar(QWidget):
    """One bar split by outcome."""

    def __init__(self, counts: dict[str, int]) -> None:
        super().__init__()
        self.counts = counts
        self.setFixedHeight(14)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(area, 7, 7)
        painter.setClipPath(clip)
        painter.fillRect(area, QColor(theme.colors["raised"]))
        total, left = sum(self.counts.values()), 0.0
        for group, color in GROUPS:
            if total and self.counts.get(group):
                width = area.width() * self.counts[group] / total
                fill = "blue" if group == "copied" else color
                painter.fillRect(QRectF(left, 0, width + 0.5, area.height()), QColor(theme.colors[fill]))
                left += width


class SummaryDialog(QDialog):
    """What happened to every file, with filtering and per-row actions."""

    def __init__(self, parent: QWidget, job: TransferJob, *, retry_allowed: bool = True) -> None:
        super().__init__(parent)
        self.job = job
        #: Set when the user asks to retry; the caller runs it after the dialog closes.
        self.retry_ids: list[int] | None = None
        self.retry_allowed = retry_allowed
        result = job.result()
        self.model = ResultsModel(list(job.manifest))
        self.setWindowTitle(tr("summary.title"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1100, 660)
        layout = QVBoxLayout(self)

        # Files only: folder problems are listed in the table and mentioned separately.
        counts = dict.fromkeys((g for g, _ in GROUPS), 0)
        folder_problems = 0
        for item in self.model.items:
            if item.is_directory:
                folder_problems += group_of(item) in PROBLEM_GROUPS
            else:
                counts[group_of(item)] += 1
        total = result.total_files
        self.headline = QLabel(tr("results.headline", copied=counts["copied"], total=total), objectName="headline")
        layout.addWidget(self.headline)
        parts = [tr(f"results.part.{g}", count=counts[g]) for g, _ in GROUPS[1:] if counts[g]]
        if folder_problems:
            parts.append(tr("results.part.folders", count=folder_problems))
        line = [tr(f"state.{result.status.value}"), human_size(result.verified_bytes)]
        self.breakdown = QLabel(" · ".join(line + parts), wordWrap=True, objectName="muted")
        layout.addWidget(self.breakdown)
        notes = [result.message] if result.message else []
        if not job.record.planned:
            notes.append(tr("summary.partial_scan"))
        for text in notes:
            note = QLabel(wordWrap=True, objectName="errorText")
            note.setTextFormat(Qt.TextFormat.PlainText)
            note.setText(text)
            layout.addWidget(note)
        layout.addWidget(ResultBar(counts))

        tiles = QHBoxLayout()
        self.tiles: dict[str, QPushButton] = {}
        self.group_buttons = QButtonGroup(self)
        rows = {g: sum(group_of(i) == g for i in self.model.items) for g, _ in GROUPS}
        rows["all"] = len(self.model.items)
        rows["problems"] = sum(rows[g] for g in PROBLEM_GROUPS)
        for group in ("all", "problems", *(g for g, _ in GROUPS)):
            if group in ("recheck", "pending", "skipped") and not rows[group]:
                continue
            tile = QPushButton(f"{rows[group]}\n{tr(f'results.filter.{group}')}", objectName="filterTile")
            tile.setCheckable(True)
            tile.setAutoDefault(False)
            tile.setEnabled(group == "all" or rows[group] > 0)
            tile.clicked.connect(lambda _=False, g=group: self.show_group(g))
            self.group_buttons.addButton(tile)
            self.tiles[group] = tile
            tiles.addWidget(tile, 1)
        layout.addLayout(tiles)

        self.search = QLineEdit(placeholderText=tr("results.search"), clearButtonEnabled=True)
        self.search.setAccessibleName(tr("results.search"))
        self.search.textChanged.connect(lambda _: self.show_group(self.proxy.group))
        layout.addWidget(self.search)

        self.proxy = ResultsFilter()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for column, width in ((0, 330), (1, 90), (2, 130), (4, 290)):
            header.resizeSection(column, width)
        self.delegate = ActionDelegate(self.table, retry_allowed)
        self.delegate.triggered.connect(self.row_action)
        self.table.setItemDelegateForColumn(4, self.delegate)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.doubleClicked.connect(lambda index: self.row_action("details", index.data(ItemRole)))
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_buttons())
        layout.addWidget(self.table, 1)
        self.empty = QLabel(tr("results.empty"), objectName="muted")
        layout.addWidget(self.empty)
        layout.addWidget(QLabel(tr("summary.scope"), wordWrap=True, objectName="muted"))

        bottom = QHBoxLayout()

        def button(key: str, handler, *, primary: bool = False) -> QPushButton:
            made = QPushButton(tr(key))
            if primary:
                made.setObjectName("primary")
            made.setAutoDefault(False)
            made.clicked.connect(lambda _=False: handler())
            bottom.addWidget(made)
            return made

        self.retry_all_button = button("results.retry_all", self.retry_all, primary=True)
        self.retry_all_button.setText(tr("results.retry_all", count=rows["problems"]))
        self.retry_selected_button = button("results.retry_selected", self.retry_selected)
        self.show_button = button("results.view_in_explorer", self.show_selected)
        bottom.addStretch()
        button("history.export", lambda: export_report(self, job))
        button("history.open", lambda: open_folder(job.destination))
        button("results.close", self.reject)
        layout.addLayout(bottom)

        # Start on the problems if there are any, otherwise on everything.
        self.show_group("problems" if rows["problems"] else "all")

    # -- filtering and selection -----------------------------------------
    def show_group(self, group: str) -> None:
        self.tiles[group].setChecked(True)
        self.proxy.set_filter(group, self.search.text())
        self.empty.setVisible(self.proxy.rowCount() == 0)
        self._update_buttons()

    def shown_items(self) -> list:
        return [self.proxy.index(row, 0).data(ItemRole) for row in range(self.proxy.rowCount())]

    def selected_items(self) -> list:
        return [index.data(ItemRole) for index in self.table.selectionModel().selectedRows()]

    def _update_buttons(self) -> None:
        selected = self.selected_items()
        self.retry_all_button.setEnabled(self.retry_allowed and any(can_retry(i) for i in self.model.items))
        self.retry_selected_button.setEnabled(self.retry_allowed and any(can_retry(i) for i in selected))
        self.show_button.setEnabled(len(selected) == 1)

    # -- actions -----------------------------------------------------------
    def _retry(self, items: list) -> None:
        ids = [i.id for i in items if can_retry(i)]
        if ids and self.retry_allowed:
            self.retry_ids = ids
            self.accept()

    def retry_all(self) -> None:
        self._retry(self.model.items)

    def retry_selected(self) -> None:
        self._retry(self.selected_items())

    def show_selected(self) -> None:
        if len(selected := self.selected_items()) == 1:
            self.row_action("show", selected[0])

    def row_action(self, action: str, item) -> None:
        if action == "retry":
            self._retry([item])
        elif action == "show":
            if not view_in_explorer(self.job.destination, item):
                QMessageBox.information(self, tr("summary.title"), tr("results.no_folder"))
        elif action == "details":
            box = QMessageBox(QMessageBox.Icon.Information, tr("results.details_title"), "", parent=self)
            box.setTextFormat(Qt.TextFormat.PlainText)  # names from a device are never read as HTML
            box.setText(self.details_text(item))
            box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            box.exec()

    def details_text(self, item) -> str:
        target = item.final_path or str(self.job.destination / item.dest_relative)
        return tr(
            "results.details",
            source=item.relative_path,
            destination=target,
            status=tr(f"results.status.{group_of(item)}"),
            size=human_size(item.size),
            retries=item.retries,
            error=item.error_message or "–",
            code=item.error_code or "–",
            note=item.note or "–",
            sha=item.sha256 or "–",
        )

    def _context_menu(self, position) -> None:
        index = self.table.indexAt(position)
        if not index.isValid():
            return
        item = index.data(ItemRole)
        menu = QMenu(self)
        retry = menu.addAction(tr("results.action.retry"), lambda: self.retry_selected())
        retry.setEnabled(self.retry_selected_button.isEnabled())
        menu.addAction(tr("results.view_in_explorer"), lambda: self.row_action("show", item))
        menu.addAction(tr("results.copy_source"), lambda: QApplication.clipboard().setText(item.relative_path))
        menu.addAction(
            tr("results.copy_destination"),
            lambda: QApplication.clipboard().setText(item.final_path or str(self.job.destination / item.dest_relative)),
        )
        menu.addAction(tr("results.action.details"), lambda: self.row_action("details", item))
        menu.exec(self.table.viewport().mapToGlobal(position))


def open_folder(path: Path) -> None:
    if Path(path).is_dir():
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def export_report(parent: QWidget, job: TransferJob) -> None:
    default = f"awi-transfer-report-{job.job_id[:8]}.csv"
    path, _ = QFileDialog.getSaveFileName(parent, tr("export.title"), default, "CSV (*.csv);;JSON (*.json)")
    if not path:
        return
    try:
        job.export_report(Path(path))
    except OSError as exc:
        QMessageBox.warning(parent, tr("export.title"), str(exc))
        return
    QMessageBox.information(parent, tr("export.title"), tr("export.done", path=path))


class DiagnosticsDialog(QDialog):
    def __init__(self, parent: QWidget, manager: TransferManager, redacted: bool) -> None:
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle(tr("diagnostics.title"))
        self.resize(760, 560)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("diagnostics.note"), wordWrap=True))
        self.redact = QCheckBox(tr("diagnostics.redact"))
        self.redact.setChecked(redacted)
        self.redact.toggled.connect(self._render)
        layout.addWidget(self.redact)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        save = buttons.addButton(tr("diagnostics.save"), QDialogButtonBox.ButtonRole.AcceptRole)
        save.clicked.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.files: dict[str, str] = {}
        self._render()

    def _render(self) -> None:
        self.files = diagnostics.collect(self.manager, redacted=self.redact.isChecked())
        self.tabs.clear()
        for name, text in self.files.items():
            view = QPlainTextEdit(readOnly=True)
            view.setPlainText(text)
            self.tabs.addTab(view, name)

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, tr("diagnostics.title"), "awi-diagnostics.zip", "ZIP (*.zip)")
        if path:
            try:
                diagnostics.export_bundle(self.files, Path(path))
            except OSError as exc:
                QMessageBox.warning(self, tr("diagnostics.title"), str(exc))
                return
            self.accept()


class SettingsDialog(QDialog):
    def __init__(self, parent: QWidget, manager: TransferManager, settings: AppSettings) -> None:
        super().__init__(parent)
        self.manager = manager
        self.settings = replace(settings)
        self.setWindowTitle(tr("settings.title"))
        self.setMinimumWidth(620)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.destination = QLineEdit(settings.default_destination)
        form.addRow(tr("settings.destination"), folder_row(self.destination, self))
        self.template = QLineEdit(settings.folder_template)
        form.addRow(tr("settings.template"), self.template)
        self.collision = policy_combo(settings.collision_policy)
        form.addRow(tr("settings.collision"), self.collision)
        self.verify = verify_combo(settings.verify_mode)
        form.addRow(tr("settings.verify"), self.verify)

        def spin(label: str, value: int, low: int, high: int) -> QSpinBox:
            box = QSpinBox(minimum=low, maximum=high, value=value)
            form.addRow(tr(label), box)
            return box

        def check(label: str, value: bool) -> QCheckBox:
            box = QCheckBox(tr(label))
            box.setChecked(value)
            form.addRow("", box)
            return box

        self.retries = spin("settings.retries", settings.retry_count, 0, 20)
        self.chunk = spin("settings.chunk", settings.chunk_size_kib, 4, 16384)
        self.timestamps = check("settings.timestamps", settings.preserve_timestamps)
        self.keep_going = check("settings.continue", settings.continue_on_error)
        self.warn = check("settings.warn_space", settings.warn_free_space)
        self.appearance = QComboBox()
        for value in ("dark", "light"):
            self.appearance.addItem(tr(f"settings.appearance.{value}"), value)
        self.appearance.setCurrentIndex(max(0, self.appearance.findData(settings.appearance)))
        form.addRow(tr("settings.appearance"), self.appearance)
        self.animations = check("settings.animations", settings.animations)
        self.auto_preview = spin("settings.auto_preview", settings.auto_preview_mib, 0, 200)
        self.video_preview = spin("settings.video_preview", settings.video_preview_mib, 0, 4096)
        form.addRow(QLabel(f"<b>{tr('settings.privacy')}</b>"))
        form.addRow(QLabel(tr("settings.privacy_note"), wordWrap=True))
        self.log_days = spin("settings.log_days", settings.log_retention_days, 1, 365)
        self.redact = check("settings.redact", settings.redact_diagnostics)
        layout.addLayout(form)

        row = QHBoxLayout()
        for label, handler in (
            ("settings.clear_cache", self._clear_cache),
            ("settings.clear_logs", self._clear_logs),
            ("settings.diagnostics", self._diagnostics),
        ):
            button = QPushButton(tr(label))
            button.clicked.connect(handler)
            row.addWidget(button)
        layout.addLayout(row)
        self.feedback = QLabel()
        layout.addWidget(self.feedback)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _clear_cache(self) -> None:
        diagnostics.clear_preview_cache(self.manager.data_dir)
        self.feedback.setText(tr("settings.done"))

    def _clear_logs(self) -> None:
        answer = QMessageBox.question(self, tr("settings.title"), tr("settings.clear_logs_confirm"))
        if answer == QMessageBox.StandardButton.Yes:
            diagnostics.clear_logs(self.manager)
            self.feedback.setText(tr("settings.done"))

    def _diagnostics(self) -> None:
        DiagnosticsDialog(self, self.manager, self.redact.isChecked()).exec()

    def accept(self) -> None:
        self.settings = replace(
            self.settings,
            default_destination=self.destination.text().strip(),
            folder_template=self.template.text().strip(),
            collision_policy=self.collision.currentData(),
            verify_mode=self.verify.currentData(),
            retry_count=self.retries.value(),
            chunk_size_kib=self.chunk.value(),
            preserve_timestamps=self.timestamps.isChecked(),
            continue_on_error=self.keep_going.isChecked(),
            warn_free_space=self.warn.isChecked(),
            appearance=self.appearance.currentData(),
            animations=self.animations.isChecked(),
            log_retention_days=self.log_days.value(),
            redact_diagnostics=self.redact.isChecked(),
            auto_preview_mib=self.auto_preview.value(),
            video_preview_mib=self.video_preview.value(),
            transfer_settings_confirmed=True,
        )
        self.settings.save(self.manager.repository)
        super().accept()


def text_dialog(parent: QWidget, title: str, body: str) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.resize(620, 480)
    layout = QVBoxLayout(dialog)
    browser = QTextBrowser()
    browser.setHtml(body)
    layout.addWidget(browser)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.exec()


def show_help(parent: QWidget) -> None:
    text_dialog(parent, tr("help.title"), tr("help.body"))


def show_about(parent: QWidget) -> None:
    text_dialog(parent, tr("about.title"), tr("about.body", version=__version__))
