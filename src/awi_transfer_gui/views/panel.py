"""A framed side panel with a titled header, used by the device list and the preview."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget


class Panel(QFrame):
    def __init__(self, title: str) -> None:
        super().__init__(objectName="panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        header = QFrame(objectName="panelHeader")
        self._header = QHBoxLayout(header)
        self._header.setContentsMargins(10, 4, 6, 4)
        label = QLabel(title, objectName="panelTitle")
        self._header.addWidget(label, 1)
        header.setMinimumHeight(38)
        outer.addWidget(header)
        content = QWidget()
        self.body = QVBoxLayout(content)
        self.body.setContentsMargins(6, 6, 6, 6)
        self.body.setSpacing(6)
        outer.addWidget(content, 1)

    def add_header_widget(self, widget: QWidget) -> None:
        self._header.addWidget(widget)
