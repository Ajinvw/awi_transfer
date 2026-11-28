"""Bottom bar of the explorer: destination, transfer settings and Start transfer."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from ..i18n import tr


class ElidedLabel(QLabel):
    """A one-line label that shortens long paths in the middle."""

    def __init__(self) -> None:
        super().__init__(objectName="muted")
        self.full_text = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_full_text(self, text: str) -> None:
        self.full_text = text
        self.setToolTip(text)
        self._elide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(self.full_text, Qt.TextElideMode.ElideMiddle, max(0, self.width())))


def _mark(button: QPushButton, error: bool) -> None:
    button.setProperty("error", "true" if error else "false")
    button.style().unpolish(button)
    button.style().polish(button)


class ActionBar(QFrame):
    destination_clicked = Signal()
    settings_clicked = Signal()
    start_clicked = Signal()

    def __init__(self) -> None:
        super().__init__(objectName="actionBar")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(4)
        self.error = QLabel(wordWrap=True, objectName="errorText")
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.hide()
        outer.addWidget(self.error)
        row = QHBoxLayout()
        self.destination_button = QPushButton()
        self.destination_button.clicked.connect(self.destination_clicked)
        row.addWidget(self.destination_button)
        self.path = ElidedLabel()
        row.addWidget(self.path, 1)
        self.settings_button = QPushButton()
        self.settings_button.clicked.connect(self.settings_clicked)
        row.addWidget(self.settings_button)
        self.start_button = QPushButton(tr("actions.start"), objectName="primary")
        self.start_button.clicked.connect(self.start_clicked)
        row.addWidget(self.start_button)
        outer.addLayout(row)
        self.set_destination("")
        self.set_settings_ready(False, "")

    def set_destination(self, path: str) -> None:
        self.destination_button.setText(tr("actions.change_destination" if path else "actions.add_destination"))
        self.path.set_full_text(path or tr("actions.no_destination"))

    def set_settings_ready(self, ready: bool, summary: str) -> None:
        self.settings_button.setText(tr("actions.settings_ready" if ready else "actions.settings"))
        self.settings_button.setToolTip(summary if ready else tr("actions.settings_needed"))

    def show_errors(self, message: str, *, destination: bool = False, settings: bool = False) -> None:
        _mark(self.destination_button, destination)
        _mark(self.settings_button, settings)
        self.error.setText("⚠ " + message)
        self.error.show()

    def clear_errors(self) -> None:
        _mark(self.destination_button, False)
        _mark(self.settings_button, False)
        self.error.hide()
        self.error.clear()
