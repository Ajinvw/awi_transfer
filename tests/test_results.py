"""Results window (filters and row actions), selective retry and the Unfinished jobs tab."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from awi_transfer import ItemState, JobState
from awi_transfer_gui.views import results_table
from awi_transfer_gui.windows import dialogs
from test_gui import app, check, open_root, start, wait_for, window  # noqa: F401


def test_retry_only_the_chosen_items(rig):
    for name in ("a.jpg", "b.mp4"):
        rig.adapter.inject(f"DCIM/Camera/{name}", "denied", times=-1)
    job = rig.job()
    assert job.run().counts["FAILED"] == 2
    rig.adapter.faults.clear()
    chosen = rig.items(job)["DCIM/Camera/a.jpg"]
    assert job.retry_failed([chosen.id]) == 1
    result = job.run()
    assert result.counts["VERIFIED"] == 1 and result.counts["FAILED"] == 1
    assert rig.items(job)["DCIM/Camera/b.mp4"].state is ItemState.FAILED
    assert job.retry_failed([]) == 0


def failing_job(app, window):
    """Download folder: four copies succeed, one is cloud-only, one is made to fail."""
    window.adapter.inject("Download/zero-bytes.dat", "denied", times=-1)
    open_root(app, window)
    check(window, "Download")
    return start(app, window)


def test_results_counts_and_filters(app, window):
    job = failing_job(app, window)
    dialog = dialogs.SummaryDialog(window, job)
    assert dialog.headline.text() == "3 of 5 files copied successfully"
    assert "1 failed" in dialog.breakdown.text() and "1 not accessible" in dialog.breakdown.text()
    # With problems present it opens on the files that need attention.
    assert dialog.tiles["problems"].isChecked() and dialog.proxy.rowCount() == 2
    expected = {"all": 5, "copied": 3, "failed": 1, "unavailable": 1}
    for group, rows in expected.items():
        dialog.tiles[group].click()
        assert dialog.proxy.rowCount() == rows, group
        assert dialog.tiles[group].text().startswith(str(rows))
    dialog.tiles["all"].click()
    dialog.search.setText("zero")
    assert [i.relative_path for i in dialog.shown_items()] == ["Download/zero-bytes.dat"]


def test_row_buttons(app, window, monkeypatch):
    job = failing_job(app, window)
    dialog = dialogs.SummaryDialog(window, job)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.resize(1100, 660)
    dialog.show()
    dialog.search.setText("zero")
    app.processEvents()
    commands, boxes = [], []
    monkeypatch.setattr(results_table.subprocess, "Popen", lambda command, *a, **k: commands.append(command))
    monkeypatch.setattr(dialogs.QMessageBox, "exec", lambda self: boxes.append(self.text()) or 0)

    def click(button):
        cell = dialog.table.visualRect(dialog.proxy.index(0, 4))
        centre = dialog.delegate.button_rects(cell)[button].center()
        QTest.mouseClick(dialog.table.viewport(), Qt.MouseButton.LeftButton, pos=centre)

    click("details")
    assert "zero-bytes.dat" in boxes[-1] and "SOURCE_ACCESS_DENIED" in boxes[-1]
    click("show")  # nothing was copied, so the destination folder is shown
    assert commands[-1].startswith('explorer.exe "') and commands[-1].endswith('Download"')
    dialog.search.setText("notes")
    dialog.tiles["all"].click()
    app.processEvents()
    click("show")
    assert commands[-1].startswith('explorer.exe /select,"') and "notes" in commands[-1]
    click("retry")  # disabled on a copied file
    assert dialog.retry_ids is None
    dialog.search.setText("zero")
    app.processEvents()
    click("retry")
    assert dialog.retry_ids == [next(i.id for i in job.manifest if i.relative_path.endswith("zero-bytes.dat"))]
    assert not dialog.isVisible()


def test_retry_from_the_results_window_copies_that_file(app, window, monkeypatch):
    job = failing_job(app, window)
    window.adapter.faults.clear()
    opened = []

    def retry_first_time(dialog):
        opened.append(dialog)
        if len(opened) == 1:
            dialog.tiles["failed"].click()
            dialog.table.selectRow(0)
            assert dialog.retry_selected_button.isEnabled()
            dialog.retry_selected()
        return 0

    monkeypatch.setattr(dialogs.SummaryDialog, "exec", retry_first_time)
    window.show_results(job)
    wait_for(app, lambda: len(opened) == 2 and window.active_job is None)
    assert job.result().counts["VERIFIED"] == 4 and job.result().counts["UNAVAILABLE"] == 1
    assert (window.destination / "Download" / "zero-bytes.dat").exists()


def test_retry_is_disabled_while_another_transfer_runs(app, window):
    job = failing_job(app, window)
    dialog = dialogs.SummaryDialog(window, job, retry_allowed=False)
    dialog.retry_all()
    assert dialog.retry_ids is None and not dialog.retry_all_button.isEnabled()


def test_explorer_never_runs_a_copied_file(tmp_path, monkeypatch):
    from awi_transfer import ManifestItem

    program = tmp_path / "dangerous.exe"
    program.write_bytes(b"MZ")
    item = ManifestItem(
        id=1, job_id="j", source_ref="", root_id="r", source_path=("dangerous.exe",), relative_path="dangerous.exe",
        dest_relative="dangerous.exe", is_directory=False, size=2, modified_time=None, final_path=str(program),
    )  # fmt: skip
    commands = []
    monkeypatch.setattr(subprocess, "Popen", lambda command, *a, **k: commands.append((command, k)))
    assert results_table.view_in_explorer(tmp_path, item)
    command, options = commands[0]
    assert command == f'explorer.exe /select,"{Path(program)}"' and not options.get("shell")


def test_unfinished_jobs_have_their_own_tab(app, window):
    assert not hasattr(window, "home_jobs")
    titles = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert titles == ["Transfer monitor", "Job history", "Unfinished jobs"]
    window.adapter.read_delay = 0.02
    open_root(app, window, 1)
    check(window, "Movies")
    window.action_bar.start_button.click()
    job = window.last_job
    wait_for(app, lambda: job.progress.current_bytes > 0)
    window.cancel_transfer()
    wait_for(app, lambda: window.active_job is None)
    assert window.tabs.tabText(2) == "Unfinished jobs (1)"
    assert window.unfinished.table.rowCount() == 1 and window.unfinished.current_job() == job.job_id
    window.adapter.read_delay = 0
    window.unfinished.buttons["resume"].click()
    wait_for(app, lambda: job.state is JobState.COMPLETED and window.active_job is None)
    assert window.tabs.tabText(2) == "Unfinished jobs" and window.unfinished.table.rowCount() == 0
    assert window.history.table.rowCount() == 1
