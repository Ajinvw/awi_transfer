"""Picture and video display, and the full-screen viewer.

Video frames are painted by an ordinary widget. A native QVideoWidget embedded in a
panel often stays blank on Windows and misbehaves when made full screen.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..i18n import human_duration, tr

MAX_ZOOM = 12.0


class MediaSurface(QWidget):
    """Shows a still picture or video frames, fitted. Optionally zoomable and pannable."""

    double_clicked = Signal()

    def __init__(self, *, zoomable: bool = False, background: str | None = None) -> None:
        super().__init__()
        self.zoomable = zoomable
        self.background = background
        self.zoom = 1.0
        self.offset = QPointF()
        self._drag: QPointF | None = None
        self._frame = None
        self._picture = QPixmap()
        self.setMinimumSize(160, 120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:
        return QSize(320, 240)

    def set_pixmap(self, picture: QPixmap) -> None:
        self._frame, self._picture = None, picture
        self.reset_view()

    def set_frame(self, frame) -> None:
        """Keep only the newest frame; it is converted when painted, so slow PCs drop frames."""
        if frame.isValid():
            self._frame = frame
            self.update()

    def clear(self) -> None:
        self._frame, self._picture = None, QPixmap()
        self.reset_view()

    def current_image(self) -> QImage:
        if self._frame is not None:
            image = self._frame.toImage()  # applies the rotation stored in phone videos
            if not image.isNull():
                self._picture = QPixmap.fromImage(image)
            self._frame = None
        return self._picture.toImage()

    @property
    def has_picture(self) -> bool:
        return self._frame is not None or not self._picture.isNull()

    def picture_size(self) -> QSize:
        self.current_image()
        return self._picture.size()

    def reset_view(self) -> None:
        self.zoom, self.offset = 1.0, QPointF()
        self.update()

    def set_zoom(self, zoom: float) -> None:
        self.zoom = max(1.0, min(MAX_ZOOM, zoom))
        if self.zoom == 1.0:
            self.offset = QPointF()
        self.setCursor(Qt.CursorShape.OpenHandCursor if self.zoom > 1 else Qt.CursorShape.ArrowCursor)
        self.update()

    def target_rect(self) -> QRectF:
        """Where the picture is drawn: fitted (never enlarged at zoom 1), then zoomed and panned."""
        size = self._picture.size()
        if size.isEmpty():
            return QRectF()
        scale = min(self.width() / size.width(), self.height() / size.height())
        if not self.zoomable:
            scale = min(scale, 4.0)
        width, height = size.width() * scale * self.zoom, size.height() * scale * self.zoom
        return QRectF(
            (self.width() - width) / 2 + self.offset.x(), (self.height() - height) / 2 + self.offset.y(), width, height
        )

    def paintEvent(self, _event) -> None:
        if self._frame is not None:
            self.current_image()
        painter = QPainter(self)
        if self.background:
            painter.fillRect(self.rect(), QColor(self.background))
        if not self._picture.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(self.target_rect(), self._picture, QRectF(self._picture.rect()))

    def wheelEvent(self, event) -> None:
        if self.zoomable:
            self.set_zoom(self.zoom * (1.2 if event.angleDelta().y() > 0 else 1 / 1.2))

    def mousePressEvent(self, event) -> None:
        if self.zoomable and self.zoom > 1:
            self._drag = event.position() - self.offset
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None:
            self.offset = event.position() - self._drag
            self.update()

    def mouseReleaseEvent(self, _event) -> None:
        if self._drag is not None:
            self._drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, _event) -> None:
        self.double_clicked.emit()


class VideoControls(QWidget):
    """Play/pause, position, time and volume for one shared player."""

    def __init__(self, session: VideoSession) -> None:
        super().__init__()
        self.session = session
        player = session.player
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.position = QSlider(Qt.Orientation.Horizontal)
        self.position.setAccessibleName(tr("video.position"))
        layout.addWidget(self.position)
        row = QHBoxLayout()
        self.play_button = QPushButton(tr("video.play"))
        self.time_label = QLabel()
        self.volume = QSlider(Qt.Orientation.Horizontal, maximum=100)
        self.volume.setValue(round(session.audio.volume() * 100))
        self.volume.setAccessibleName(tr("video.volume"))
        self.volume.setToolTip(tr("video.volume"))
        self.volume.setMaximumWidth(110)
        row.addWidget(self.play_button)
        row.addWidget(self.time_label, 1)
        row.addWidget(QLabel("🔊"))
        row.addWidget(self.volume)
        layout.addLayout(row)
        self.row = row

        self.play_button.clicked.connect(session.toggle)
        self.volume.valueChanged.connect(lambda value: session.audio.setVolume(value / 100))
        self.position.sliderMoved.connect(player.setPosition)
        self.position.actionTriggered.connect(lambda _: player.setPosition(self.position.sliderPosition()))
        player.positionChanged.connect(self._sync)
        player.durationChanged.connect(self._sync)
        player.playbackStateChanged.connect(self._sync)
        self._sync()

    def _sync(self, *_: object) -> None:
        player = self.session.player
        duration, position = player.duration(), player.position()
        self.position.setRange(0, max(0, duration))
        if not self.position.isSliderDown():
            self.position.setValue(position)
        self.time_label.setText(f"{human_duration(position / 1000)} / {human_duration(duration / 1000)}")
        self.play_button.setText(tr("video.pause" if self.session.playing else "video.play"))


class VideoSession:
    """One media player whose frames can be shown on any number of surfaces."""

    def __init__(self, parent) -> None:
        # Imported lazily so that the app still starts if multimedia plugins are missing.
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink

        self._player_class = QMediaPlayer
        self.audio = QAudioOutput(parent)
        self.audio.setVolume(0.7)
        self.sink = QVideoSink(parent)
        self.player = QMediaPlayer(parent)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.sink)

    @property
    def playing(self) -> bool:
        return self.player.playbackState() == self._player_class.PlaybackState.PlayingState

    def load(self, path: Path) -> None:
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.pause()  # decodes and shows the first frame

    def toggle(self) -> None:
        if self.playing:
            self.player.pause()
        else:
            self.player.play()

    def failed(self, error) -> bool:
        return error != self._player_class.Error.NoError

    def stop(self) -> None:
        self.player.stop()
        self.player.setSource(QUrl())


class FullViewer(QDialog):
    """Full-screen picture or video. Esc, the Close button or a double click leaves it."""

    def __init__(
        self, parent: QWidget, title: str, *, picture: QPixmap | None = None, video: VideoSession | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.video = video
        self.setStyleSheet("QDialog { background: #000000; } QLabel { color: #f4f7ff; }")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(14, 8, 14, 8)
        name = QLabel()
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setText(title)
        top.addWidget(name, 1)
        if video is None:
            for label, handler in (
                (tr("viewer.zoom_out"), lambda: self.surface.set_zoom(self.surface.zoom / 1.4)),
                (tr("viewer.fit"), lambda: self.surface.reset_view()),
                (tr("viewer.zoom_in"), lambda: self.surface.set_zoom(self.surface.zoom * 1.4)),
            ):
                button = QPushButton(label)
                button.clicked.connect(handler)
                button.setAutoDefault(False)
                top.addWidget(button)
        self.close_button = QPushButton(tr("viewer.close"), objectName="primary")
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.close)
        top.addWidget(self.close_button)
        layout.addLayout(top)

        self.surface = MediaSurface(zoomable=video is None, background="#000000")
        self.surface.double_clicked.connect(self.close)
        layout.addWidget(self.surface, 1)
        self.controls: VideoControls | None = None
        if video is not None:
            self.controls = VideoControls(video)
            self.controls.setContentsMargins(14, 6, 14, 10)
            layout.addWidget(self.controls)
            video.sink.videoFrameChanged.connect(self.surface.set_frame)
            if (frame := video.sink.videoFrame()).isValid():
                self.surface.set_frame(frame)
            QShortcut(QKeySequence(Qt.Key.Key_Space), self, video.toggle)
        elif picture is not None:
            self.surface.set_pixmap(picture)

    def done(self, result: int) -> None:
        if self.video is not None:
            try:
                self.video.sink.videoFrameChanged.disconnect(self.surface.set_frame)
            except (RuntimeError, TypeError):
                pass
            self.video = None
        super().done(result)
