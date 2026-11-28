"""Main window: toolbar, device panel, explorer, preview, transfer monitor, history and status bar."""

from __future__ import annotations

import html
import logging
import threading
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QColor, QKeySequence, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from awi_transfer import (
    CollisionPolicy,
    ConnectionState,
    DeviceDescriptor,
    DeviceKind,
    DeviceSession,
    ErrorCode,
    JobState,
    TransferError,
    TransferJob,
    TransferManager,
    diagnostics,
)
from awi_transfer.core.planner import free_space
from awi_transfer.locations import (
    FOLDER_ADAPTER_ID,
    SourceLocation,
    load_locations,
    match_device,
    resolve_in_session,
    save_locations,
)
from awi_transfer.models.job import RESUMABLE_JOB_STATES
from awi_transfer.settings import AppSettings, apply_folder_template

from .. import theme
from ..i18n import human_size, tr
from ..models.sources import DeviceSource, LocalSource
from ..views import icons
from ..views.action_bar import ActionBar
from ..views.explorer import ExplorerView
from ..views.history_panel import HistoryPanel
from ..views.panel import Panel
from ..views.preview_panel import PreviewPanel
from ..views.tasks import Dispatcher, Worker, error_text
from ..views.transfer_panel import TransferPanel
from . import dialogs

log = logging.getLogger("awi_transfer.gui")
POLL_MS = 4000
ROLE = Qt.ItemDataRole.UserRole


class HeroBanner(QWidget):
    """Blue gradient header on the home page."""

    def __init__(self, title: str, subtitle: str) -> None:
        super().__init__()
        self.title, self.subtitle = title, subtitle
        self.setMinimumHeight(96)
        self.setAccessibleName(f"{title}. {subtitle}")

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(0, 0, -1, -1)
        gradient = QLinearGradient(area.topLeft(), area.bottomRight())
        for stop, color in ((0.0, "#2b6cff"), (0.55, "#14348f"), (1.0, "#050b1d")):
            gradient.setColorAt(stop, QColor(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRoundedRect(area, 16, 16)
        painter.setBrush(QColor(255, 255, 255, 18))
        painter.save()
        clip = QPainterPath()
        clip.addRoundedRect(area, 16, 16)
        painter.setClipPath(clip)
        for offset, radius in ((70, 80), (170, 46), (250, 24)):
            painter.drawEllipse(QPointF(area.right() - offset, area.top() + 18), radius, radius)
        painter.restore()
        icons.paint(painter, "logo", QRectF(18, area.center().y() - 28, 56, 56))
        font = painter.font()
        font.setPointSize(18)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        width = area.width() - 100
        painter.drawText(QRectF(90, 18, width, 32), Qt.AlignmentFlag.AlignVCenter, self.title)
        font.setPointSize(10)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor("#dbe8ff"))
        painter.drawText(QRectF(90, 52, width, 34), Qt.TextFlag.TextWordWrap, self.subtitle)


class MainWindow(QMainWindow):
    def __init__(self, manager: TransferManager) -> None:
        super().__init__()
        self.manager = manager
        self.settings = AppSettings.load(manager.repository)
        self.dispatcher = Dispatcher(self)
        # Separate threads keep browsing responsive; the SDK serialises device I/O.
        self.browser = Worker(self.dispatcher, "browse")
        self.previewer = Worker(self.dispatcher, "preview")
        self.thumbnailer = Worker(self.dispatcher, "thumbs")
        self.transferer = Worker(self.dispatcher, "transfer")
        self.sessions: dict[str, DeviceSession] = {}
        self.devices: list[DeviceDescriptor] = []
        self.roots: dict[str, list] = {}
        self.device_errors: dict[str, str] = {}
        self.active_job: TransferJob | None = None
        self.last_job: TransferJob | None = None
        self._refreshing = False
        self._remembered_policy: CollisionPolicy | None = None
        self._closing = threading.Event()

        cache = diagnostics.cache_dir(manager.data_dir)
        diagnostics.clear_preview_cache(manager.data_dir)
        self.setWindowTitle(tr("app.name"))
        self.setWindowIcon(icons.icon("logo"))
        self.resize(1320, 860)

        self._build_toolbar()
        left = Panel(tr("devices.title"))
        refresh_row = QHBoxLayout()
        self.refresh_button = QPushButton(icons.icon("refresh"), tr("toolbar.refresh"))
        self.refresh_button.setToolTip(f"{tr('toolbar.refresh').replace('&', '')} (F5)")
        self.refresh_button.clicked.connect(lambda: self.refresh_devices())
        refresh_row.addWidget(self.refresh_button)
        refresh_row.addStretch()
        left.body.addLayout(refresh_row)
        self.device_tree = QTreeWidget()
        self.device_tree.setHeaderHidden(True)
        self.device_tree.setAccessibleName(tr("devices.title"))
        self.device_tree.setTextElideMode(Qt.TextElideMode.ElideRight)  # each line shortens on its own
        self.device_tree.setIconSize(QSize(24, 24))
        self.device_tree.itemClicked.connect(self._tree_chosen)
        self.device_tree.itemActivated.connect(self._tree_chosen)
        left.body.addWidget(self.device_tree, 1)
        add = QPushButton(tr("locations.add"), objectName="primary")
        add.setToolTip(tr("locations.add_hint"))
        add.clicked.connect(lambda: self.add_location())
        left.body.addWidget(add)
        row = QHBoxLayout()
        reconnect = QPushButton(tr("devices.reconnect"))
        reconnect.setToolTip(tr("devices.reconnect_hint"))
        reconnect.clicked.connect(self.reconnect)
        self.remove_location_button = QPushButton(tr("locations.remove"))
        self.remove_location_button.clicked.connect(self.remove_location)
        self.remove_location_button.setEnabled(False)
        row.addWidget(reconnect)
        row.addWidget(self.remove_location_button)
        left.body.addLayout(row)
        self.device_tree.currentItemChanged.connect(
            lambda item, _old: self.remove_location_button.setEnabled(self._selected_location(item) is not None)
        )

        self.explorer = ExplorerView(self.browser, self.thumbnailer, self.dispatcher, cache)
        self.preview = PreviewPanel(self.previewer, cache)
        self._apply_preview_limits()
        self.preview.is_busy = lambda: self.active_job is not None
        self.action_bar = ActionBar()
        self.action_bar.destination_clicked.connect(self.choose_destination)
        self.action_bar.settings_clicked.connect(self.edit_transfer_settings)
        self.action_bar.start_clicked.connect(self.start_transfer)
        self.explorer.layout().addWidget(self.action_bar)
        self.explorer.selection_changed.connect(self.action_bar.clear_errors)
        self.explorer.entry_focused.connect(self.preview.show_entry)
        self.explorer.selection_changed.connect(self._update_status)
        self.explorer.location_changed.connect(self._update_status)
        self.explorer.pin_requested.connect(lambda path, name: self.add_location(path, name))
        self.centre = QStackedWidget()
        self.home = self._build_home()
        self.centre.addWidget(self.home)
        self.centre.addWidget(self.explorer)

        upper = QSplitter(Qt.Orientation.Horizontal)
        for widget in (left, self.centre, self.preview):
            upper.addWidget(widget)
        upper.setStretchFactor(1, 1)
        upper.setSizes([260, 730, 330])
        upper.setChildrenCollapsible(False)

        self.monitor = TransferPanel()
        self.monitor.pause_clicked.connect(self.pause_transfer)
        self.monitor.resume_clicked.connect(self.resume_transfer)
        self.monitor.cancel_clicked.connect(self.cancel_transfer)
        self.monitor.retry_clicked.connect(lambda: self.last_job and self.retry_job(self.last_job.job_id))
        self.history = HistoryPanel(manager)
        self.history.action.connect(self._history_action)
        self.unfinished = HistoryPanel(
            manager, unfinished_only=True, running_job=lambda: self.active_job.job_id if self.active_job else ""
        )
        self.unfinished.action.connect(self._history_action)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.monitor, tr("tabs.transfer"))
        self.tabs.addTab(self.history, tr("tabs.history"))
        self.tabs.addTab(self.unfinished, tr("tabs.unfinished"))

        vertical = self.vertical = QSplitter(Qt.Orientation.Vertical)
        vertical.addWidget(upper)
        vertical.addWidget(self.tabs)
        vertical.setStretchFactor(0, 1)
        vertical.setSizes([560, 300])
        self.setCentralWidget(vertical)

        self.status_selection = QLabel()
        self.status_free = QLabel()
        self.status_state = QLabel(tr("status.idle"))
        self.statusBar().addWidget(self.status_selection, 1)
        self.statusBar().addPermanentWidget(self.status_free)
        self.statusBar().addPermanentWidget(self.status_state)

        self.apply_appearance()
        try:
            manager.recover_interrupted_jobs()
            diagnostics.apply_retention(manager, self.settings.log_retention_days)
        except Exception:
            log.exception("startup maintenance failed")
        self._refresh_jobs()
        if self.unfinished.table.rowCount():  # offer to resume what was interrupted
            self.tabs.setCurrentWidget(self.unfinished)
        self._refresh_home()
        self._update_status()
        self.poll = QTimer(self, interval=POLL_MS)
        self.poll.timeout.connect(lambda: self.refresh_devices(quiet=True))
        self.poll.start()
        QTimer.singleShot(0, self.refresh_devices)

    # -- construction ----------------------------------------------------
    def _build_toolbar(self) -> None:
        bar = QToolBar()
        bar.setMovable(False)
        bar.setIconSize(QSize(22, 22))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(bar)
        mark = QLabel()
        mark.setPixmap(icons.pixmap("logo", 30))
        bar.addWidget(mark)
        bar.addWidget(QLabel(tr("app.name"), objectName="brand"))
        bar.addSeparator()

        def action(key: str, handler, shortcut: str = "", *, on_bar: bool = True) -> QAction:
            name = key.rsplit(".", 1)[-1]
            item = QAction(icons.icon(name), tr(key), self)
            if shortcut:
                item.setShortcut(QKeySequence(shortcut))
                item.setToolTip(f"{tr(key).replace('&', '')} ({shortcut})")
            item.triggered.connect(lambda _=False: handler())
            if on_bar:
                bar.addAction(item)
            else:
                self.addAction(item)  # keyboard shortcut only
            return item

        action("toolbar.home", self.show_home, "Alt+Home")
        action("toolbar.settings", self.show_settings, "Ctrl+,")
        action("toolbar.help", lambda: dialogs.show_help(self), "F1")
        action("toolbar.about", lambda: dialogs.show_about(self))
        action("toolbar.refresh", self.refresh_devices, "F5", on_bar=False)
        action("toolbar.start", self.start_transfer, "Ctrl+T", on_bar=False)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(spacer)
        self.connection = QLabel(tr("conn.checking"), objectName="pill")
        bar.addWidget(self.connection)
        # Toolbar buttons are skipped by Tab by default; make them reachable.
        for item in bar.actions():
            if widget := bar.widgetForAction(item):
                if item.text():
                    widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def _build_home(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)
        layout.addWidget(HeroBanner(tr("home.title"), tr("home.subtitle")))

        cards = QHBoxLayout()
        for icon_name, key in (("phone", "android"), ("phone", "iphone"), ("usb", "usb")):
            card = QFrame(objectName="card")
            box = QVBoxLayout(card)
            picture = QLabel()
            picture.setPixmap(icons.pixmap(icon_name, 40))
            box.addWidget(picture)
            box.addWidget(QLabel(tr(f"home.card.{key}.title"), objectName="section"))
            body = QLabel(tr(f"home.card.{key}.body"), wordWrap=True)
            body.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            box.addWidget(body, 1)
            cards.addWidget(card, 1)
        layout.addLayout(cards)

        layout.addWidget(QLabel(tr("home.scope"), wordWrap=True, objectName="muted"))
        layout.addWidget(QLabel(tr("home.status"), objectName="section"))
        self.home_devices = QLabel(wordWrap=True)
        self.home_devices.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.home_devices)
        layout.addStretch()
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(page)
        return scroll

    def apply_appearance(self) -> None:
        theme.apply(QApplication.instance(), self.settings.appearance)
        self.monitor.set_animations_enabled(self.settings.animations)

    # -- devices ---------------------------------------------------------
    def refresh_devices(self, quiet: bool = False) -> None:
        """Discover devices off the UI thread. Quiet polls skip while a job is running."""
        if self._refreshing or (quiet and (self.active_job or QApplication.activeModalWidget())):
            return
        self._refreshing = True
        if not quiet:
            self._set_connection("", tr("conn.checking"))
        known = dict(self.sessions)

        def work():
            devices = self.manager.discover_devices()
            sessions, roots, errors = {}, {}, {}
            for device in devices:
                if device.connection_state is not ConnectionState.READY:
                    errors[device.id] = device.status_message
                    continue
                session = known.get(device.id)
                try:
                    if session is None or not session.connected:
                        session = self.manager.connect(device.id)
                    sessions[device.id] = session
                    roots[device.id] = session.list_roots()
                except TransferError as exc:
                    errors[device.id] = exc.user_message
            return devices, sessions, roots, errors

        def done(result) -> None:
            self._refreshing = False
            self._apply_devices(*result, force=not quiet)

        def failed(exc: Exception) -> None:
            self._refreshing = False
            self._set_connection("", tr("conn.none"))
            self.home_devices.setText(error_text(exc))

        self.browser.submit(work, done, failed)

    def _apply_devices(self, devices, sessions, roots, errors, *, force: bool) -> None:
        def signature(items, root_map, error_map):
            return [
                (d.id, d.connection_state, tuple(r.id for r in root_map.get(d.id, [])), error_map.get(d.id))
                for d in items
            ]

        # A busy phone can look "not ready" while copying: never close the session the job is using.
        busy = self.active_job.session if self.active_job else None
        if busy and busy.connected:
            for device_id, session in self.sessions.items():
                if session is busy and sessions.get(device_id) is not busy:
                    sessions[device_id] = busy
                    roots[device_id] = self.roots.get(device_id, [])
                    errors.pop(device_id, None)
        changed = signature(devices, roots, errors) != signature(self.devices, self.roots, self.device_errors)
        for device_id, session in self.sessions.items():
            if sessions.get(device_id) is not session:
                session.close()
        self.devices, self.sessions, self.roots, self.device_errors = devices, sessions, roots, errors
        if changed or force:
            self._rebuild_tree()
            self._refresh_home()
        source = self.explorer.source
        if isinstance(source, DeviceSource) and source.session not in sessions.values():
            self.explorer.set_source(None)
            self.show_home()
        ready = sum(1 for s in sessions.values() if s.device.kind is not DeviceKind.FOLDER)
        if ready:
            self._set_connection("ready", tr("conn.ready", count=ready))
        elif any(d.connection_state is ConnectionState.NEEDS_ACTION for d in devices):
            self._set_connection("action", tr("conn.action"))
        else:
            self._set_connection("", tr("conn.none"))

    def _set_connection(self, state: str, text: str) -> None:
        self.connection.setText(text)
        self.connection.setProperty("state", state)
        self.connection.style().unpolish(self.connection)
        self.connection.style().polish(self.connection)

    def _rebuild_tree(self) -> None:
        self.device_tree.clear()
        hardware = [d for d in self.devices if d.adapter_id != FOLDER_ADAPTER_ID]
        for device in hardware:
            label = f"{device.display_name}\n{tr(f'devices.kind.{device.kind.value}')}"
            if model := device.model:
                label += f" · {model}"
            if device.id not in self.sessions:
                label += f" · {tr('devices.needs_action')}"
            parent = QTreeWidgetItem([label])
            parent.setIcon(0, icons.icon(icons.device_icon_name(device.kind.value)))
            parent.setToolTip(0, html.escape(self.device_errors.get(device.id, device.status_message)))
            self.device_tree.addTopLevelItem(parent)
            for root in self.roots.get(device.id, []):
                child = QTreeWidgetItem([root.label])
                child.setIcon(0, icons.icon("folder"))
                child.setData(0, ROLE, ("root", device.id, root.id))
                child.setToolTip(0, html.escape(f"{root.access_method}\n{root.access_scope}\n{root.warning}"))
                parent.addChild(child)
            parent.setExpanded(True)
        if not hardware:
            self.device_tree.addTopLevelItem(QTreeWidgetItem([tr("devices.none")]))
        self._add_location_items(hardware)
        local = QTreeWidgetItem([tr("devices.local")])
        local.setData(0, ROLE, ("local",))
        local.setIcon(0, icons.icon("computer"))
        self.device_tree.addTopLevelItem(local)

    # -- saved source locations -----------------------------------------
    def _add_location_items(self, hardware: list[DeviceDescriptor]) -> None:
        locations = load_locations(self.manager.repository)
        if not locations:
            return
        group = QTreeWidgetItem([tr("locations.group")])
        self.device_tree.addTopLevelItem(group)
        for location in locations:
            if location.kind == "folder":
                available = f"folder:{location.id}" in self.sessions
            else:
                device = match_device(location, hardware)
                available = device is not None and device.id in self.sessions
            text = location.name if available else f"{location.name}  ({tr('locations.offline')})"
            item = QTreeWidgetItem([text])
            item.setData(0, ROLE, ("location", location.id))
            item.setIcon(0, icons.icon("folder" if location.kind == "folder" else "phone"))
            item.setToolTip(0, html.escape(location.path))
            group.addChild(item)
        group.setExpanded(True)

    def _selected_location(self, item: QTreeWidgetItem | None) -> SourceLocation | None:
        data = item.data(0, ROLE) if item else None
        if not data or data[0] != "location":
            return None
        return next((x for x in load_locations(self.manager.repository) if x.id == data[1]), None)

    def add_location(self, path: str = "", name: str = "") -> None:
        dialog = dialogs.LocationDialog(self, path, name)
        if not dialog.exec() or dialog.location is None:
            return
        locations = load_locations(self.manager.repository)
        existing = next((x for x in locations if x.path.casefold() == dialog.location.path.casefold()), None)
        if existing:
            QMessageBox.information(self, tr("locations.add"), tr("locations.exists", name=existing.name))
            return
        save_locations(self.manager.repository, [*locations, dialog.location])
        self._rebuild_tree()
        self.refresh_devices()

    def remove_location(self) -> None:
        location = self._selected_location(self.device_tree.currentItem())
        if location is None:
            return
        answer = QMessageBox.question(self, tr("locations.remove"), tr("locations.remove_confirm", name=location.name))
        if answer != QMessageBox.StandardButton.Yes:
            return
        remaining = [x for x in load_locations(self.manager.repository) if x.id != location.id]
        save_locations(self.manager.repository, remaining)
        self.remove_location_button.setEnabled(False)
        self._rebuild_tree()
        self.refresh_devices()

    def _open_source(self, source) -> None:
        self.centre.setCurrentWidget(self.explorer)
        if not self.explorer.source or self.explorer.source.key != source.key:
            self.explorer.set_source(source)
        self._update_status()

    def _open_location(self, location: SourceLocation) -> None:
        warn = lambda text: QMessageBox.information(self, location.name, text)  # noqa: E731
        if location.kind == "folder":
            device_id = f"folder:{location.id}"
            session, roots = self.sessions.get(device_id), self.roots.get(device_id)
            if session and roots:
                self._open_source(DeviceSource(session, roots[0], label=location.name))
            else:
                warn(tr("locations.folder_missing", path=location.path))
            return
        device = match_device(location, [d for d in self.devices if d.adapter_id != FOLDER_ADAPTER_ID])
        session = self.sessions.get(device.id) if device else None
        if session is None:
            reason = self.device_errors.get(device.id, "") if device else ""
            warn(tr("locations.device_missing", device=location.device_parts[0], reason=reason))
            return
        roots = list(self.roots.get(session.device.id, []))
        self.statusBar().showMessage(tr("locations.opening", name=location.name))

        def work():
            return resolve_in_session(location, roots, session.root_entry, session.list_children)

        def done(result) -> None:
            self.statusBar().clearMessage()
            root, trail = result
            start = trail[-1] if len(trail) > 1 else None
            self._open_source(DeviceSource(session, root, start=start, label=location.name))

        def failed(exc: Exception) -> None:
            self.statusBar().clearMessage()
            warn(error_text(exc))

        self.browser.submit(work, done, failed)

    def _tree_chosen(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        data = item.data(0, ROLE)
        if not data:
            self.show_home()
            return
        if data[0] == "location":
            if location := self._selected_location(item):
                self._open_location(location)
            return
        if data[0] == "local":
            folder = self.settings.default_destination
            if self.last_job:
                folder = str(self.last_job.destination)
            if not folder or not Path(folder).is_dir():
                self.choose_destination()
                folder = self.settings.default_destination
                if not folder or not Path(folder).is_dir():
                    return
            source = LocalSource(Path(folder), folder)
        else:
            _, device_id, root_id = data
            session = self.sessions.get(device_id)
            root = next((r for r in self.roots.get(device_id, []) if r.id == root_id), None)
            if not session or not root:
                return
            source = DeviceSource(session, root)
        self._open_source(source)

    def reconnect(self) -> None:
        if self.active_job:
            self.refresh_devices()
            return
        self.explorer.set_source(None)
        self.show_home()
        sessions, self.sessions = self.sessions, {}
        for session in sessions.values():
            session.close()
        self.refresh_devices()

    # -- home and status -------------------------------------------------
    def show_home(self) -> None:
        self._refresh_home()
        self.centre.setCurrentWidget(self.home)

    def _refresh_home(self) -> None:
        lines = []
        for device in (d for d in self.devices if d.adapter_id != FOLDER_ADAPTER_ID):
            status = self.device_errors.get(device.id) or device.status_message
            lines.append(f"• {device.display_name} ({tr(f'devices.kind.{device.kind.value}')}): {status}")
        for detail in self.manager.registry.load_errors.values():
            lines.append(tr("home.adapter_error", detail=detail))
        self.home_devices.setText("\n".join(lines) or tr("devices.none"))

    def _refresh_jobs(self) -> None:
        """Update both job lists and the count on the Unfinished jobs tab."""
        self.history.refresh()
        self.unfinished.refresh()
        count = self.unfinished.table.rowCount()
        title = tr("tabs.unfinished_count", count=count) if count else tr("tabs.unfinished")
        self.tabs.setTabText(self.tabs.indexOf(self.unfinished), title)

    def _update_status(self) -> None:
        entries = self.explorer.selected_entries()
        files = [e for e in entries if not e.is_directory]
        folders = len(entries) - len(files)
        known = sum(e.size or 0 for e in files)
        partial = tr("status.selection_partial") if folders or any(e.size is None for e in files) else ""
        text = tr("status.selection", files=len(files), folders=folders, size=human_size(known), partial=partial)
        if self.explorer.source:
            text = tr("status.items", count=len(self.explorer.model.rows)) + "   |   " + text
        self.status_selection.setText(text)
        destination = self.settings.default_destination
        if not destination and self.last_job:
            destination = str(self.last_job.destination)
        free = free_space(Path(destination)) if destination else None
        self.status_free.setText(
            tr("status.free", size=human_size(free)) if free is not None else tr("status.free_unknown")
        )
        self._update_action_bar()

    def show_settings(self) -> None:
        dialog = dialogs.SettingsDialog(self, self.manager, self.settings)
        if dialog.exec():
            self.settings = dialog.settings
            self._apply_preview_limits()
            self.apply_appearance()
        self._refresh_jobs()
        self._update_status()

    # -- transfers -------------------------------------------------------
    def _busy(self) -> bool:
        if self.active_job:
            QMessageBox.information(self, tr("error.title"), tr("error.busy"))
            return True
        return False

    # -- destination, transfer settings and start -------------------------
    def _apply_preview_limits(self) -> None:
        self.preview.auto_limit = self.settings.auto_preview_mib * 1024 * 1024
        self.preview.video_auto_limit = self.settings.video_preview_mib * 1024 * 1024

    def _update_action_bar(self) -> None:
        source = self.explorer.source
        self.action_bar.setVisible(bool(source and source.can_copy))
        self.action_bar.set_destination(self.settings.default_destination)
        summary = f"{tr(f'policy.{self.settings.collision_policy}')} · {tr(f'verify.{self.settings.verify_mode}')}"
        self.action_bar.set_settings_ready(self.settings.transfer_settings_confirmed, summary)
        self.action_bar.start_button.setEnabled(self.active_job is None)

    def choose_destination(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, tr("setup.pick_folder"), self.settings.default_destination)
        if not chosen:
            return
        self.settings.default_destination = str(Path(chosen))
        self.settings.save(self.manager.repository)
        self.action_bar.clear_errors()
        self._update_status()

    def edit_transfer_settings(self) -> None:
        source = self.explorer.source
        dialog = dialogs.TransferSettingsDialog(
            self,
            self.settings,
            device=source.session.device.display_name if isinstance(source, DeviceSource) else "",
            root=source.label if source else "",
        )
        if dialog.exec():
            self.settings = dialog.settings
            self.settings.save(self.manager.repository)
            self.action_bar.clear_errors()
            self._update_status()

    def start_transfer(self) -> None:
        """Start at once when everything is set; otherwise point at what is missing."""
        source, entries = self.explorer.source, self.explorer.selected_entries()
        if not isinstance(source, DeviceSource) or self._busy():
            return
        problems = []
        destination = self.settings.default_destination.strip()
        if not entries:
            problems.append(tr("actions.need_selection"))
        if not destination:
            problems.append(tr("actions.need_destination"))
        if not self.settings.transfer_settings_confirmed:
            problems.append(tr("actions.need_settings"))
        if problems:
            self.action_bar.show_errors(
                " ".join(problems),
                destination=not destination,
                settings=not self.settings.transfer_settings_confirmed,
            )
            return
        self.action_bar.clear_errors()
        target = apply_folder_template(
            Path(destination),
            self.settings.folder_template,
            device=source.session.device.display_name,
            root=source.label,
        )
        options = self.settings.transfer_options()
        options.allow_low_space = not self.settings.warn_free_space
        try:
            if not Path(destination).is_absolute():
                raise TransferError(ErrorCode.DEST_PATH_INVALID, tr("actions.need_destination"))
            job = self.manager.create_job(entries, target, options, source.session)
        except (TransferError, OSError) as exc:
            self.action_bar.show_errors(error_text(exc), destination=True)
            return
        self.run_job(job)
        self._refresh_jobs()

    def _offer_low_space(self, job: TransferJob) -> None:
        summary = job.summary()
        question = tr("actions.low_space", need=human_size(summary.known_bytes), free=human_size(summary.free_bytes))
        if QMessageBox.question(self, tr("setup.low_space"), question) == QMessageBox.StandardButton.Yes:
            options = job.options
            options.allow_low_space = True
            job.update_options(options)
            self.run_job(job)

    def _resolve_collision(self, item, path: str) -> CollisionPolicy:
        """Called on the transfer thread; waits for the user's answer from the UI thread."""
        if self._remembered_policy:
            return self._remembered_policy
        answered = threading.Event()
        answer: list[CollisionPolicy] = []

        def prompt() -> None:
            if not self._closing.is_set():
                policy, remember = dialogs.ask_collision(self, path)
                if remember:
                    self._remembered_policy = policy
                answer.append(policy)
            answered.set()

        self.dispatcher.post(prompt)
        while not answered.wait(0.2):
            if self._closing.is_set():
                break
        return answer[0] if answer else CollisionPolicy.SKIP

    def run_job(self, job: TransferJob, *, confirm_identity: bool = False) -> None:
        if self._busy():
            return
        self.active_job = self.last_job = job
        self._remembered_policy = None
        job.collision_resolver = self._resolve_collision
        self.monitor.reset(icons.device_icon_name(str(job.record.device.get("kind", ""))))
        try:
            self.monitor.queue.load(list(job.manifest))
        except TransferError:
            pass
        loaded = {"queue": job.record.planned}

        def forward(event) -> None:
            def deliver() -> None:
                if self.active_job is job:
                    # The manifest of a job planned during run() appears with the first running state.
                    if not loaded["queue"] and event.data.get("state") == JobState.RUNNING:
                        loaded["queue"] = True
                        self.monitor.queue.load(list(job.manifest))
                        self._log_plan(job)
                    self.monitor.handle_event(event)
                    if event.data.get("state") in (JobState.PAUSED, JobState.RUNNING):
                        self.monitor.set_controls(running=True, paused=event.data["state"] == JobState.PAUSED)

            self.dispatcher.post(deliver)

        unsubscribe = job.events.subscribe(forward)
        self.monitor.set_controls(running=True)
        self.status_state.setText(tr("status.active"))
        self.tabs.setCurrentWidget(self.monitor)
        # Give the progress view room while copying.
        total = sum(self.vertical.sizes())
        if total and self.vertical.sizes()[1] < 420:
            self.vertical.setSizes([total - 420, 420])
        self.monitor.show_state(JobState.RUNNING, tr("state.RUNNING"))
        self._update_status()

        def finished() -> None:
            unsubscribe()
            self.active_job = None
            self.monitor.finish()
            self.status_state.setText(tr("status.idle"))
            self._refresh_jobs()
            self._refresh_home()
            self._update_status()

        def done(result) -> None:
            finished()
            self.monitor.queue.load(list(job.manifest))
            self.monitor.show_state(result.status.value, f"{tr(f'state.{result.status.value}')}. {result.message}")
            retry = bool(result.failures)
            resumable = result.status in RESUMABLE_JOB_STATES
            self.monitor.set_controls(running=False, resumable=resumable, retry=retry)
            self.refresh_devices()
            self.show_results(job)

        def failed(exc: Exception) -> None:
            finished()
            self.monitor.fail(error_text(exc))
            self.monitor.set_controls(running=False, resumable=True)
            if getattr(exc, "code", None) == ErrorCode.INSUFFICIENT_SPACE:
                self._offer_low_space(job)
            else:
                QMessageBox.warning(self, tr("error.title"), error_text(exc))

        self.transferer.submit(lambda: job.run(confirm_identity=confirm_identity), done, failed)

    def _log_plan(self, job: TransferJob) -> None:
        summary = job.summary()
        estimate = tr("monitor.estimate") if summary.is_estimate else ""
        self.monitor.log.appendPlainText(
            tr(
                "monitor.plan",
                files=summary.files,
                folders=summary.folders,
                size=human_size(summary.known_bytes) + estimate,
                unavailable=summary.unavailable,
                renamed=summary.renamed,
                conflicts=summary.existing_conflicts,
            )
        )

    def show_results(self, job: TransferJob) -> None:
        dialog = dialogs.SummaryDialog(self, job, retry_allowed=self.active_job is None)
        dialog.exec()
        if dialog.retry_ids:
            ids = dialog.retry_ids
            QTimer.singleShot(0, lambda: self.retry_job(job.job_id, ids))

    def pause_transfer(self) -> None:
        if self.active_job:
            self.active_job.pause()
            self.monitor.status.setText(tr("monitor.pausing"))
            self.monitor.set_controls(running=True, paused=True)

    def resume_transfer(self) -> None:
        if self.active_job:
            self.active_job.resume()
            self.monitor.set_controls(running=True)
        elif self.last_job:
            self.resume_job(self.last_job.job_id)

    def cancel_transfer(self) -> None:
        if self.active_job:
            self.active_job.cancel()

    def _with_job_device(self, job_id: str, ready) -> None:
        """Connect the device a job belongs to, asking when identity is ambiguous, then call ``ready``."""
        try:
            job = self.manager.load_job(job_id)
            saved = job.record.device
        except TransferError as exc:
            QMessageBox.warning(self, tr("error.title"), exc.user_message)
            return

        def work():
            devices = [d for d in self.manager.discover_devices() if d.connection_state is ConnectionState.READY]
            match = next(
                (d for d in devices if d.identity == saved.get("identity") and d.kind.value == saved.get("kind")), None
            )
            if match:
                return self.manager.connect(match.id), False
            candidates = [d for d in devices if d.kind.value == saved.get("kind")]
            if len(candidates) == 1:
                return self.manager.connect(candidates[0].id), True
            return None, False

        def done(result) -> None:
            session, ambiguous = result
            if session is None:
                QMessageBox.information(
                    self, tr("error.title"), tr("resume.no_device", device=saved.get("display_name", ""))
                )
                return
            if ambiguous:
                question = tr(
                    "resume.confirm_identity",
                    connected=session.device.display_name,
                    device=saved.get("display_name", ""),
                )
                answer = QMessageBox.question(self, tr("error.title"), question)
                if answer != QMessageBox.StandardButton.Yes:
                    session.close()
                    return
            try:
                job.attach(session, confirm_identity=ambiguous)
                ready(job)
            except TransferError as exc:
                QMessageBox.warning(self, tr("error.title"), exc.user_message)

        self.browser.submit(work, done, lambda exc: QMessageBox.warning(self, tr("error.title"), error_text(exc)))

    def resume_job(self, job_id: str) -> None:
        if not self._busy():
            self._with_job_device(job_id, self.run_job)

    def retry_job(self, job_id: str, item_ids: list[int] | None = None) -> None:
        if self._busy():
            return

        def ready(job: TransferJob) -> None:
            # Re-listing failed folders touches the device, so it runs off the UI thread.
            def done(count: int) -> None:
                if count:
                    self.run_job(job)
                else:
                    QMessageBox.information(self, tr("error.title"), tr("resume.nothing_failed"))

            self.transferer.submit(
                lambda: job.retry_failed(item_ids),
                done,
                lambda exc: QMessageBox.warning(self, tr("error.title"), error_text(exc)),
            )

        self._with_job_device(job_id, ready)

    def _history_action(self, action: str, job_id: str) -> None:
        if action == "resume":
            self.resume_job(job_id)
            return
        if action == "retry":
            self.retry_job(job_id)
            return
        try:
            job = self.manager.load_job(job_id)
            if action == "summary":
                self.show_results(job)
            elif action == "export":
                dialogs.export_report(self, job)
            elif action == "open":
                dialogs.open_folder(job.destination)
            elif action == "compare":
                self._compare(job)
            elif action == "delete":
                if self.active_job and self.active_job.job_id == job_id:
                    self._busy()
                    return
                answer = QMessageBox.question(self, tr("history.delete"), tr("history.delete_confirm"))
                if answer == QMessageBox.StandardButton.Yes:
                    self.manager.delete_job(job_id)
                    if self.last_job and self.last_job.job_id == job_id:
                        self.last_job = None
                        self.monitor.set_controls(running=False)
                    self._refresh_jobs()
                    self._refresh_home()
        except TransferError as exc:
            QMessageBox.warning(self, tr("error.title"), exc.user_message)

    def _compare(self, job: TransferJob) -> None:
        self.statusBar().showMessage(tr("compare.running"))

        def done(results) -> None:
            self.statusBar().clearMessage()
            bad = [r for r in results if r.status != "ok"]
            box = QMessageBox(QMessageBox.Icon.Information, tr("compare.title"), "", parent=self)
            box.setText(tr("compare.result", total=len(results), ok=len(results) - len(bad), bad=len(bad)))
            if bad:
                box.setDetailedText("\n".join(f"{r.status}: {r.destination}" for r in bad[:2000]))
            box.exec()

        def failed(exc: Exception) -> None:
            self.statusBar().clearMessage()
            QMessageBox.warning(self, tr("compare.title"), error_text(exc))

        self.previewer.submit(job.compare_destination, done, failed)

    # -- shutdown --------------------------------------------------------
    def closeEvent(self, event: QCloseEvent) -> None:
        if self.active_job:
            answer = QMessageBox.question(self, tr("app.name"), tr("quit.confirm"))
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.shutdown()
        event.accept()

    def shutdown(self) -> None:
        if self._closing.is_set():
            return
        self.poll.stop()
        if self.active_job:
            self.active_job.cancel()  # before releasing any waiting collision prompt
        self._closing.set()
        self.explorer.shutdown()
        self.preview.shutdown()
        for worker in (self.transferer, self.browser, self.previewer, self.thumbnailer):
            worker.shutdown()
        diagnostics.clear_preview_cache(self.manager.data_dir)
        self.manager.close()
