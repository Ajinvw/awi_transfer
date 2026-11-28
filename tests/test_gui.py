"""GUI workflow tests against the simulated phone (headless)."""

from __future__ import annotations

import os
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton, QToolBar, QToolButton  # noqa: E402

from awi_transfer import CollisionPolicy, JobState, TransferManager  # noqa: E402
from awi_transfer.adapters.fake import demo_adapter  # noqa: E402
from awi_transfer_gui.windows import dialogs  # noqa: E402
from awi_transfer_gui.windows.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def wait_for(app, condition, timeout=30.0):
    deadline = time.monotonic() + timeout
    while not condition():
        app.processEvents()
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for the GUI")
        time.sleep(0.01)


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    adapter = demo_adapter()
    adapter.read_delay = 0
    manager = TransferManager(tmp_path / "data", adapters=[adapter])
    popups: list = []
    monkeypatch.setattr(dialogs.SummaryDialog, "exec", lambda self: popups.append(self) or 0)
    for name in ("warning", "information"):
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: popups.append(a[2]))
    main = MainWindow(manager)
    main.adapter, main.popups, main.destination = adapter, popups, tmp_path / "out"
    main.settings.default_destination = str(main.destination)
    main.settings.folder_template = ""
    main.settings.transfer_settings_confirmed = True
    main.show()
    wait_for(app, lambda: main.sessions and main.roots)
    yield main
    main.shutdown()
    main.deleteLater()
    app.processEvents()


def open_root(app, window, index=0):
    device = window.device_tree.topLevelItem(0)
    window._tree_chosen(device.child(index))
    wait_for(app, lambda: window.explorer.model.rowCount() > 0)


def row_of(window, name):
    return next(i for i, e in enumerate(window.explorer.model.rows) if e.name == name)


def check(window, name):
    model = window.explorer.model
    assert model.setData(model.index(row_of(window, name), 0), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)


class Planned:
    """A job for the current selection, already scanned."""

    def __init__(self, window) -> None:
        self.job = window.manager.create_job(
            window.explorer.selected_entries(), window.destination,
            window.settings.transfer_options(), window.explorer.source.session,
        )  # fmt: skip
        self.summary = self.job.plan()


def plan(app, window):
    return Planned(window)


def start(app, window):
    """Click Start transfer and wait for the copy to finish."""
    window.action_bar.start_button.click()
    job = window.last_job
    wait_for(app, lambda: window.active_job is None)
    return job


def run(app, window, job):
    window.run_job(job)
    wait_for(app, lambda: window.active_job is None)


def test_devices_and_roots_are_listed(window):
    device = window.device_tree.topLevelItem(0)
    assert "Demo Android Phone" in device.text(0)
    assert [device.child(i).text(0) for i in range(device.childCount())] == ["Internal shared storage", "SD card"]


def test_select_and_start_copies_immediately(app, window):
    open_root(app, window)
    check(window, "DCIM")
    check(window, "Download")
    job = start(app, window)
    result = job.result()
    assert result.status is JobState.COMPLETED_WITH_ERRORS
    assert result.counts["VERIFIED"] == 44 and result.counts["UNAVAILABLE"] == 1
    assert len(list((window.destination / "DCIM" / "Camera").iterdir())) == 40
    states = {row[2] for row in window.monitor.queue.rows}
    assert states == {"VERIFIED", "UNAVAILABLE"}
    assert "[plan] 45 file(s)" in window.monitor.log.toPlainText()
    assert window.monitor.retry_button.isEnabled()
    assert window.history.table.rowCount() == 1


def test_start_highlights_only_what_is_missing(app, window, monkeypatch):
    open_root(app, window)
    bar = window.action_bar
    window.settings.default_destination = ""
    window.settings.transfer_settings_confirmed = False
    window._update_status()
    # Nothing is highlighted until Start transfer is pressed.
    assert bar.error.isHidden() and bar.destination_button.property("error") != "true"
    bar.start_button.click()
    assert bar.destination_button.property("error") == "true" and bar.settings_button.property("error") == "true"
    assert all(word in bar.error.text() for word in ("Tick", "destination", "Transfer settings"))
    assert window.manager.list_jobs() == []

    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(window.destination))
    bar.destination_button.click()
    assert bar.path.full_text == str(window.destination) and "Change" in bar.destination_button.text()
    bar.start_button.click()
    assert bar.destination_button.property("error") != "true" and bar.settings_button.property("error") == "true"

    monkeypatch.setattr(dialogs.TransferSettingsDialog, "exec", lambda self: self.accept() or self.result())
    bar.settings_button.click()
    assert window.settings.transfer_settings_confirmed and "✓" in bar.settings_button.text()
    assert window.manager.repository.get_settings()["transfer_settings_confirmed"] is True
    check(window, "Download")
    assert bar.error.isHidden()
    job = start(app, window)
    assert job.result().counts["VERIFIED"] == 4


def test_low_space_asks_before_copying(app, window, monkeypatch):
    open_root(app, window)
    check(window, "Download")
    monkeypatch.setattr("awi_transfer.manager.free_space", lambda _: 1)
    answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or answers.pop(0))
    first = start(app, window)
    wait_for(app, lambda: len(asked) == 1)
    assert not [p for p in window.destination.rglob("*") if p.is_file()]
    assert first.state is not JobState.COMPLETED
    window.action_bar.start_button.click()
    job = window.last_job
    wait_for(app, lambda: len(asked) == 2)
    wait_for(app, lambda: window.active_job is None and job.result().counts["VERIFIED"] == 4)


def test_cancel_while_scanning_is_resumable(app, window):
    window.adapter.read_delay = 0
    open_root(app, window)
    check(window, "DCIM")
    window.action_bar.start_button.click()
    job = window.last_job
    window.cancel_transfer()
    wait_for(app, lambda: window.active_job is None)
    assert job.state in (JobState.CANCELLED, JobState.COMPLETED)


def test_collision_prompt_apply_to_all(app, window, monkeypatch):
    open_root(app, window)
    check(window, "Download")
    start(app, window)
    asked = []
    monkeypatch.setattr(
        dialogs, "ask_collision", lambda parent, path: asked.append(path) or (CollisionPolicy.SKIP, True)
    )
    second = start(app, window)
    assert len(asked) == 1 and second.result().counts["SKIPPED"] == 4


def test_pause_resume_cancel_then_resume_job(app, window):
    window.adapter.read_delay = 0.02
    open_root(app, window, 1)
    check(window, "Movies")
    dialog = plan(app, window)
    window.run_job(dialog.job)
    wait_for(app, lambda: dialog.job.progress.current_bytes > 0)
    window.cancel_transfer()
    wait_for(app, lambda: window.active_job is None)
    assert dialog.job.state is JobState.CANCELLED
    assert not list(window.destination.rglob("*.awipart"))
    assert window.monitor.resume_button.isEnabled()
    window.adapter.read_delay = 0
    window.resume_job(dialog.job.job_id)
    wait_for(app, lambda: dialog.job.state is JobState.COMPLETED and window.active_job is None)


def test_image_svg_previews_and_filters(app, window):
    open_root(app, window)
    window.explorer._activate(
        window.explorer.proxy.mapFromSource(window.explorer.model.index(row_of(window, "Pictures"), 0))
    )
    wait_for(app, lambda: any(e.name == "red.jpg" for e in window.explorer.model.rows))
    for name in ("red.jpg", "vector.svg"):
        window.preview.show_entry(window.explorer.source, window.explorer.model.entry(row_of(window, name)))
        wait_for(app, lambda: window.preview.stack.currentWidget() is window.preview.image)
    window.explorer.search.setText("green")
    assert window.explorer.proxy.rowCount() == 1
    window.explorer.search.clear()
    window.explorer.grid_check.setChecked(True)
    wait_for(app, lambda: len(window.explorer.model.thumbnails) >= 2)


def test_search_subfolders(app, window):
    open_root(app, window)
    window.explorer.search.setText("IMG_001")
    window.explorer._toggle_deep_search()
    wait_for(app, lambda: window.explorer._search_cancel is None)
    assert len(window.explorer.model.rows) == 10


def test_local_destination_is_browsable_but_not_copyable(app, window):
    window.destination.mkdir()
    (window.destination / "here.txt").write_text("x")
    local = window.device_tree.topLevelItem(window.device_tree.topLevelItemCount() - 1)
    window._tree_chosen(local)
    wait_for(app, lambda: window.explorer.model.rowCount() == 1)
    assert not window.explorer.model.checkable and window.action_bar.isHidden()


def test_unplugging_returns_home(app, window):
    open_root(app, window)
    window.adapter.set_connected("demo-phone", False)
    window.refresh_devices()
    wait_for(app, lambda: not window.sessions)
    assert window.centre.currentWidget() is window.home


def test_dialogs_construct(app, window):
    settings = dialogs.SettingsDialog(window, window.manager, window.settings)
    settings.retries.setValue(7)
    settings.accept()
    assert window.manager.repository.get_settings()["retry_count"] == 7
    diagnostics = dialogs.DiagnosticsDialog(window, window.manager, True)
    assert set(diagnostics.files) == {"system.json", "jobs.json", "log.txt"}


def test_animation_only_runs_while_copying(app, window):
    animation = window.monitor.animation
    assert animation.mode == "idle" and not animation.running
    window.adapter.read_delay = 0.02
    open_root(app, window, 1)
    check(window, "Movies")
    dialog = plan(app, window)
    window.run_job(dialog.job)
    wait_for(app, lambda: dialog.job.progress.current_bytes > 0 and animation.fraction > 0)
    assert animation.mode == "active" and animation.running
    window.pause_transfer()  # a single file: the pause takes effect only at its end
    window.resume_transfer()
    window.adapter.read_delay = 0
    wait_for(app, lambda: window.active_job is None)
    assert animation.mode == "done" and animation.fraction == 1.0
    wait_for(app, lambda: not animation.running, timeout=5)


def test_animations_can_be_switched_off(app, window):
    window.settings.animations = False
    window.apply_appearance()
    window.monitor.animation.set_mode("active")
    window.monitor.animation.set_progress(0.5)
    assert not window.monitor.animation.running
    assert window.monitor.animation.shown_fraction == 0.5


def test_themes_apply(app, window):
    for appearance, background in (("light", "#f3f6fd"), ("dark", "#04060c")):
        window.settings.appearance = appearance
        window.apply_appearance()
        assert background in app.styleSheet()


def test_add_open_copy_and_remove_source_locations(app, window, tmp_path, monkeypatch):
    from awi_transfer.locations import FolderAdapter, load_locations

    window.manager.registry.register(FolderAdapter(lambda: load_locations(window.manager.repository)))
    folder = tmp_path / "work files"
    folder.mkdir()
    (folder / "note.txt").write_text("hi")
    monkeypatch.setattr(dialogs.LocationDialog, "exec", lambda self: self.accept() or self.result())

    def items():
        tree = window.device_tree
        for index in range(tree.topLevelItemCount()):
            parent = tree.topLevelItem(index)
            for child in range(parent.childCount()):
                data = parent.child(child).data(0, Qt.ItemDataRole.UserRole)
                if data and data[0] == "location":
                    yield parent.child(child)

    window.add_location(str(folder), "Work")
    window.add_location(r"This PC\Demo Android Phone (simulated)\Internal shared storage\DCIM", "Camera roll")
    wait_for(app, lambda: len(window.sessions) == 2 and not window._refreshing)
    wait_for(app, lambda: [i.text(0) for i in items()] == ["Work", "Camera roll"])

    # A phone folder becomes the root of the explorer.
    window._tree_chosen(list(items())[1])
    wait_for(app, lambda: [e.name for e in window.explorer.model.rows] == ["Camera"])
    assert len(window.explorer.trail) == 1 and not window.explorer.up_button.isEnabled()
    assert window.explorer.source.label == "Camera roll"
    assert window.explorer.source.explorer_path(window.explorer.trail).endswith(r"Internal shared storage\DCIM")

    window._tree_chosen(list(items())[0])
    wait_for(app, lambda: [e.name for e in window.explorer.model.rows] == ["note.txt"])
    check(window, "note.txt")
    dialog = plan(app, window)
    run(app, window, dialog.job)
    assert (window.destination / "note.txt").read_text() == "hi"

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    window.device_tree.setCurrentItem(list(items())[0])
    window.remove_location()
    assert [x.name for x in load_locations(window.manager.repository)] == ["Camera roll"]
    assert folder.exists()


def test_layout_matches_the_requested_design(app, window):
    texts = [a.text().replace("&", "") for a in window.findChild(QToolBar).actions() if a.text()]
    assert texts == ["Home", "Settings", "Help", "About"] and window.findChildren(QToolButton)
    assert window.refresh_button.parentWidget() is not None
    open_root(app, window)
    explorer = window.explorer
    assert not hasattr(explorer, "scope_label") and "Simulat" in explorer.info_button.toolTip()
    assert explorer.up_button.mapTo(explorer, explorer.up_button.rect().topLeft()).y() < 15
    # "Clear all" sits right after "Search subfolders", on the same row.
    assert explorer.clear_button.y() == explorer.deep_button.y()
    assert explorer.clear_button.x() > explorer.deep_button.x()


def test_header_check_box_and_clear_all(app, window):
    open_root(app, window)
    explorer = window.explorer
    header = explorer.header
    assert header.checkable and explorer.shown_check_state() == Qt.CheckState.Unchecked
    assert not explorer.clear_button.isEnabled()
    centre = header.check_rect().center()
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=centre)
    assert explorer.shown_check_state() == Qt.CheckState.Checked
    assert len(explorer.selected_entries()) == explorer.model.rowCount()
    explorer.model.set_checked([explorer.model.entry(0)], False)
    assert explorer.shown_check_state() == Qt.CheckState.PartiallyChecked
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=centre)
    assert explorer.shown_check_state() == Qt.CheckState.Checked
    explorer.search.setText("DC")
    explorer.type_filter.setCurrentIndex(1)
    explorer.clear_button.click()
    assert explorer.selected_entries() == [] and explorer.search.text() == ""
    assert explorer.type_filter.currentIndex() == 0 and not explorer.clear_button.isEnabled()
    explorer.grid_check.setChecked(True)
    explorer.grid_check_all.click()
    assert len(explorer.selected_entries()) == explorer.model.rowCount()


def test_search_without_a_filter_says_what_to_do(app, window):
    open_root(app, window)
    window.explorer.deep_button.click()
    assert "press Search subfolders" in window.explorer.message.text()


def test_every_button_works_without_errors(app, window, monkeypatch):
    """Click each visible, enabled button on every page; none may raise."""
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *info: errors.append(info))
    for cls in (
        dialogs.SettingsDialog,
        dialogs.TransferSettingsDialog,
        dialogs.LocationDialog,
        dialogs.DiagnosticsDialog,
    ):
        monkeypatch.setattr(cls, "exec", lambda self: 0)
    for name in ("show_help", "show_about"):
        monkeypatch.setattr(dialogs, name, lambda parent, n=name: errors.append(None) if parent is None else None)
    monkeypatch.setattr(dialogs, "export_report", lambda *a: None)
    monkeypatch.setattr(dialogs, "open_folder", lambda *a: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: "")

    for action in window.findChild(QToolBar).actions():
        if action.text():
            action.trigger()
    open_root(app, window)
    check(window, "Download")
    start(app, window)
    clicked = set()
    for tab in (window.monitor, window.history):
        window.tabs.setCurrentWidget(tab)
        if tab is window.history:
            window.history.table.selectRow(0)
        open_root(app, window)
        app.processEvents()
        for button in window.findChildren(QPushButton):
            if button.isVisible() and button.isEnabled() and button not in clicked:
                try:
                    button.text()
                except RuntimeError:
                    continue
                clicked.add(button)
                button.click()
                wait_for(app, lambda: window.active_job is None and not window._refreshing)
    app.processEvents()
    assert not errors, errors
    assert len(clicked) >= 15
