"""Preview panel: automatic loading, painted video frames and the full-screen viewer."""

from __future__ import annotations

import glob
import os

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest

from awi_transfer import SourceEntry
from awi_transfer_gui.views.media import MediaSurface
from test_gui import app, open_root, row_of, wait_for, window  # noqa: F401


def video_entry(size):
    return SourceEntry(ref="v", name="clip.mov", is_directory=False, root_id="internal", path=("clip.mov",), size=size)


def test_videos_and_images_load_without_a_click(app, window):
    open_root(app, window)
    panel = window.preview
    source = window.explorer.source
    mib = 1024 * 1024
    from awi_transfer.preview import Category

    assert panel._loads_automatically(source, video_entry(200 * mib), Category.VIDEO)
    assert not panel._loads_automatically(source, video_entry(900 * mib), Category.VIDEO)
    assert not panel._loads_automatically(source, video_entry(None), Category.VIDEO)
    panel.is_busy = lambda: True  # a running copy is not slowed by large downloads
    assert not panel._loads_automatically(source, video_entry(200 * mib), Category.VIDEO)


def test_image_full_view_opens_zooms_and_closes(app, window):
    open_root(app, window)
    window.explorer._activate(
        window.explorer.proxy.mapFromSource(window.explorer.model.index(row_of(window, "Pictures"), 0))
    )
    wait_for(app, lambda: any(e.name == "red.jpg" for e in window.explorer.model.rows))
    panel = window.preview
    assert not panel.full_button.isEnabled()
    entry = window.explorer.model.entry(row_of(window, "red.jpg"))
    panel.show_entry(window.explorer.source, entry)
    wait_for(app, lambda: panel.full_button.isEnabled())
    panel.full_button.click()
    viewer = panel.viewer
    assert viewer is not None and viewer.isVisible() and viewer.surface.has_picture
    wait_for(app, lambda: viewer.surface.picture_size().width() == 640)
    viewer.surface.set_zoom(3)
    assert viewer.surface.zoom == 3
    viewer.surface.reset_view()
    QTest.keyClick(viewer, Qt.Key.Key_Escape)
    wait_for(app, lambda: panel.viewer is None)
    panel.open_full_view()
    panel.viewer.close_button.click()
    wait_for(app, lambda: panel.viewer is None)
    assert panel.stack.currentWidget() is panel.image, "the panel keeps its picture"


def test_picture_is_fitted_with_its_aspect_ratio(app):
    surface = MediaSurface(zoomable=True)
    surface.resize(400, 400)
    surface.set_pixmap(QPixmap(200, 100))
    rect = surface.target_rect()
    assert (rect.width(), rect.height()) == (400, 200) and rect.topLeft() == QPointF(0, 100)


CLIPS = glob.glob(r"C:\Windows\WinSxS\amd64_microsoft-windows-c..st.appxmain.desktop_*\oobe-intro.mp4")


@pytest.mark.skipif(not CLIPS or os.environ.get("CI") == "true", reason="no local sample video")
def test_video_shows_first_frame_and_full_view_shares_the_player(app, window, tmp_path):
    from awi_transfer_gui.models.sources import LocalSource

    panel = window.preview
    clip = CLIPS[-1]
    folder = os.path.dirname(clip)
    entry = SourceEntry(
        ref=clip, name="oobe-intro.mp4", is_directory=False, root_id="local",
        path=("oobe-intro.mp4",), size=os.path.getsize(clip),
    )  # fmt: skip
    panel.show_entry(LocalSource(folder, "sample"), entry)
    wait_for(app, lambda: panel.video is not None and panel.video.surface.has_picture)
    assert panel.video.surface.picture_size().width() > 100
    panel.open_full_view()
    viewer = panel.viewer
    wait_for(app, lambda: viewer.surface.has_picture)
    panel.video.session.audio.setMuted(True)
    viewer.controls.play_button.click()
    wait_for(app, lambda: panel.video.player.position() > 300)
    viewer.close()
    wait_for(app, lambda: panel.viewer is None)
    assert panel.video.surface.has_picture
