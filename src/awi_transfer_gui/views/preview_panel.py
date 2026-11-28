"""Read-only image and video preview. Uses a cached copy; the source is never modified."""

from __future__ import annotations

import html
import os
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFormLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from awi_transfer import SourceEntry
from awi_transfer.preview import MAX_SVG_BYTES, Category, PreviewError, category_of, decode_image, sanitize_svg

from ..i18n import human_size, human_time, tr
from .media import FullViewer, MediaSurface, VideoControls, VideoSession
from .panel import Panel
from .tasks import Worker, error_text

IMAGE_LIMIT = 200 * 1024 * 1024
FULL_VIEW_EDGE = 4096
CACHE_LIMIT = 1024 * 1024 * 1024


def prune_cache(folder: Path, limit: int = CACHE_LIMIT) -> None:
    """Delete the oldest cached previews so that large videos cannot fill the disk."""
    try:
        files = sorted((p for p in folder.iterdir() if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    total = 0
    for path in files:
        try:
            total += path.stat().st_size
            if total > limit:
                os.remove(path)
        except OSError:
            pass  # in use by the player


class VideoPlayer(QWidget):
    """The in-panel player: picture on top, controls below."""

    def __init__(self) -> None:
        super().__init__()
        self.session = VideoSession(self)
        self.player, self.audio = self.session.player, self.session.audio
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.surface = MediaSurface(background="#000000")
        self.session.sink.videoFrameChanged.connect(self.surface.set_frame)
        layout.addWidget(self.surface, 1)
        self.error = QLabel(wordWrap=True)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.hide()
        layout.addWidget(self.error)
        self.controls = VideoControls(self.session)
        layout.addWidget(self.controls)
        self.player.errorOccurred.connect(self._failed)

    def load(self, path: Path) -> None:
        self.error.hide()
        self.surface.clear()
        self.session.load(path)

    def toggle(self) -> None:
        self.session.toggle()

    def stop(self) -> None:
        self.session.stop()
        self.surface.clear()

    def _failed(self, error, message: str) -> None:
        if self.session.failed(error):
            self.error.setText(tr("preview.error.video", detail=message))
            self.error.show()


class PreviewPanel(Panel):
    def __init__(self, worker: Worker, cache: Path) -> None:
        super().__init__(tr("preview.title"))
        self.worker, self.cache = worker, cache
        self.auto_limit = 25 * 1024 * 1024
        self.video_auto_limit = 300 * 1024 * 1024
        #: While a transfer runs, large videos wait for a click so the copy is not slowed.
        self.is_busy: Callable[[], bool] = lambda: False
        self.source = None
        self.entry: SourceEntry | None = None
        self._cancel = threading.Event()
        self.video: VideoPlayer | None = None
        self.viewer: FullViewer | None = None
        self._showing = ""  # "image" or "video" once something is on screen

        self.full_button = QPushButton(tr("viewer.open"))
        self.full_button.setToolTip(tr("viewer.open_hint"))
        self.full_button.clicked.connect(self.open_full_view)
        self.add_header_widget(self.full_button)

        layout = self.body
        self.stack = QStackedWidget()
        self.message = QLabel(wordWrap=True, alignment=Qt.AlignmentFlag.AlignCenter)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.image = MediaSurface()
        self.image.double_clicked.connect(self.open_full_view)
        self.stack.addWidget(self.message)
        self.stack.addWidget(self.image)
        layout.addWidget(self.stack, 1)
        self.load_button = QPushButton(objectName="primary")
        self.load_button.clicked.connect(self._load)
        layout.addWidget(self.load_button)
        self.properties = QFormLayout()
        layout.addLayout(self.properties)
        self.extra: dict[str, str] = {}
        self.clear()

    def clear(self) -> None:
        self._cancel.set()
        self._cancel = threading.Event()
        if self.viewer:
            self.viewer.close()
        if self.video:
            self.video.stop()
        self.image.clear()
        self.entry = None
        self.extra = {}
        self._showing = ""
        self.full_button.setEnabled(False)
        self.load_button.hide()
        self._show_message(tr("preview.none"))
        self._show_properties()

    def _show_message(self, text: str) -> None:
        self.message.setText(text)
        self.stack.setCurrentWidget(self.message)

    def _show_properties(self) -> None:
        while self.properties.rowCount():
            self.properties.removeRow(0)
        if not self.entry:
            return
        rows = {
            tr("preview.prop.name"): self.entry.name,
            tr("preview.prop.size"): "" if self.entry.is_directory else human_size(self.entry.size),
            tr("preview.prop.modified"): human_time(self.entry.modified_time),
            tr("preview.prop.path"): self.entry.relative_path,
            **self.extra,
        }
        for key, value in rows.items():
            if value:
                label = QLabel(wordWrap=True)
                label.setTextFormat(Qt.TextFormat.PlainText)  # device text is never interpreted as HTML
                label.setText(value)
                label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                self.properties.addRow(html.escape(key) + ":", label)

    def show_entry(self, source, entry: SourceEntry | None) -> None:
        if entry is not None and entry == self.entry and source is self.source:
            return  # the same row again: do not restart a download or a playing video
        self.clear()
        if entry is None:
            return
        self.source, self.entry = source, entry
        self._show_properties()
        if entry.is_directory:
            self._show_message(tr("preview.folder"))
            return
        if not entry.available:
            self._show_message(entry.unavailable_reason or tr("explorer.unavailable"))
            return
        category = category_of(entry.extension)
        if category not in (Category.IMAGE, Category.VIDEO):
            self._show_message(tr("preview.unsupported"))
            return
        if category is Category.IMAGE:
            limit = MAX_SVG_BYTES if entry.extension == "svg" else IMAGE_LIMIT
            if entry.size is not None and entry.size > limit:
                self._show_message(tr("preview.error.too_large"))
                return
        if self._loads_automatically(source, entry, category):
            self._load()
        else:
            self.load_button.setText(tr("preview.load", size=human_size(entry.size)))
            self.load_button.show()
            self._show_message(tr("preview.click_to_load"))

    def _loads_automatically(self, source, entry: SourceEntry, category: Category) -> bool:
        if not source.can_copy:  # already on this PC
            return True
        if entry.size is None:
            return False
        if category is Category.VIDEO:
            return entry.size <= self.video_auto_limit and not self.is_busy()
        return entry.size <= self.auto_limit

    def _load(self) -> None:
        source, entry, cancel = self.source, self.entry, self._cancel
        if entry is None:
            return
        self.load_button.hide()
        self._show_message(tr("preview.loading", size=human_size(entry.size)))
        is_video = category_of(entry.extension) is Category.VIDEO
        reported = [-1]

        def progress(done_bytes: int) -> None:
            if not entry.size:
                return
            percent = min(100, int(done_bytes * 100 / entry.size))
            if percent != reported[0]:
                reported[0] = percent

                def show() -> None:
                    if cancel is self._cancel and not self._showing:
                        self.message.setText(
                            tr("preview.loading_percent", percent=percent, size=human_size(entry.size))
                        )

                self.worker.post(show)

        def work():
            if cancel.is_set():
                return None
            prune_cache(self.cache)
            path = source.fetch(entry, self.cache, cancel, progress)
            if is_video:
                return path
            if entry.extension == "svg":
                if path.stat().st_size > MAX_SVG_BYTES:
                    raise PreviewError("too_large")
                return path, sanitize_svg(path.read_bytes())
            return path, decode_image(path)

        def done(result) -> None:
            if cancel is not self._cancel or result is None:
                return
            if is_video:
                self._show_video(result)
                return
            self.path, decoded = result
            if isinstance(decoded, bytes):
                self._show_svg(decoded)
            else:
                self._show_picture(_pixmap(decoded))
                self.extra = {tr("preview.prop.dimensions"): f"{decoded.source_width} × {decoded.source_height}"}
                self.extra.update(decoded.info)
                self._show_properties()

        def failed(exc: Exception) -> None:
            if cancel is not self._cancel:
                return
            if isinstance(exc, PreviewError):
                self._show_message(tr(f"preview.error.{exc.reason}"))
            else:
                self._show_message(error_text(exc))
                self.load_button.setText(tr("preview.retry"))
                self.load_button.show()

        self.worker.submit(work, done, failed)

    def _show_picture(self, picture: QPixmap) -> None:
        self.image.set_pixmap(picture)
        self.stack.setCurrentWidget(self.image)
        self._showing = "image"
        self.full_button.setEnabled(True)

    def _show_svg(self, data: bytes) -> None:
        from PySide6.QtSvg import QSvgRenderer

        renderer = QSvgRenderer(QByteArray(data))
        if not renderer.isValid():
            self._show_message(tr("preview.error.corrupt"))
            return
        size = renderer.defaultSize()
        if size.isEmpty():
            size = QSize(600, 600)
        size.scale(1600, 1600, Qt.AspectRatioMode.KeepAspectRatio)
        picture = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        renderer.render(painter)
        painter.end()
        self.path = None  # the sanitised rendering is reused; the raw SVG is never reopened
        self._show_picture(QPixmap.fromImage(picture))

    def _show_video(self, path: Path) -> None:
        if self.video is None:
            try:
                self.video = VideoPlayer()
            except ImportError as exc:
                self._show_message(tr("preview.error.video", detail=str(exc)))
                return
            self.stack.addWidget(self.video)
        self.stack.setCurrentWidget(self.video)
        self._showing = "video"
        self.full_button.setEnabled(True)
        self.video.load(path)

    # -- full screen -----------------------------------------------------
    def make_viewer(self) -> FullViewer | None:
        if not self._showing or self.entry is None:
            return None
        if self._showing == "video":
            return FullViewer(self.window(), self.entry.name, video=self.video.session)
        viewer = FullViewer(self.window(), self.entry.name, picture=self.image._picture)
        if self.path is not None:
            self._sharpen(viewer, self.path)
        return viewer

    def _sharpen(self, viewer: FullViewer, path: Path) -> None:
        """Replace the panel-sized picture with a high-resolution one once decoded."""

        def done(decoded) -> None:
            if self.viewer is viewer:
                viewer.surface.set_pixmap(_pixmap(decoded))

        self.worker.submit(lambda: decode_image(path, FULL_VIEW_EDGE), done, lambda _exc: None)

    def open_full_view(self) -> None:
        if self.viewer:
            return
        self.viewer = self.make_viewer()
        if self.viewer is None:
            return
        self.viewer.finished.connect(self._viewer_closed)
        self.viewer.showFullScreen()

    def _viewer_closed(self, _result: int = 0) -> None:
        if self.viewer:
            self.viewer.deleteLater()
        self.viewer = None

    def shutdown(self) -> None:
        self.clear()


def _pixmap(decoded) -> QPixmap:
    image = QImage(decoded.rgba, decoded.width, decoded.height, decoded.width * 4, QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(image.copy())
