"""Black, blue and white theme (dark by default) with a matching light variant."""

from __future__ import annotations

from importlib import resources

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

DARK = {
    "bg": "#04060c",
    "panel": "#0a0f1d",
    "raised": "#111a30",
    "hover": "#18254a",
    "border": "#1d2c52",
    "text": "#f4f7ff",
    "muted": "#93a7d1",
    "blue": "#2b6cff",
    "blue_hi": "#4d8dff",
    "blue_lo": "#1747b8",
    "cyan": "#38c6ff",
    "on_blue": "#ffffff",
    "ok": "#38c6ff",
    "warn": "#ffc14d",
    "bad": "#ff6b7d",
}
LIGHT = {
    "bg": "#f3f6fd",
    "panel": "#ffffff",
    "raised": "#eaf0fd",
    "hover": "#dbe6ff",
    "border": "#c7d4f0",
    "text": "#070d1c",
    "muted": "#4d5f86",
    "blue": "#1f5fe8",
    "blue_hi": "#3a76f5",
    "blue_lo": "#1747b8",
    "cyan": "#0b7fc4",
    "on_blue": "#ffffff",
    "ok": "#0b6fb4",
    "warn": "#a86400",
    "bad": "#c0283d",
}

#: The palette in use; custom-painted widgets read it while painting.
colors: dict[str, str] = dict(DARK)

_STYLE = """
QWidget { font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt; }
QMainWindow, QDialog, QMessageBox { background: %(bg)s; }
QToolTip { background: %(raised)s; color: %(text)s; border: 1px solid %(blue)s; padding: 6px; }

QToolBar { background: %(panel)s; border: 0; border-bottom: 2px solid %(blue)s; padding: 6px 8px; spacing: 4px; }
QToolButton { color: %(text)s; background: transparent; border: 1px solid transparent; border-radius: 8px;
    padding: 6px 12px; }
QToolButton:hover { background: %(hover)s; border-color: %(border)s; }
QToolButton:pressed { background: %(blue_lo)s; color: %(on_blue)s; }
QToolButton:focus { border-color: %(cyan)s; }
QToolButton:disabled { color: %(muted)s; }
QToolButton#primary { background: %(blue)s; color: %(on_blue)s; font-weight: 600; }
QToolButton#primary:hover { background: %(blue_hi)s; }
QToolButton#primary:disabled { background: %(raised)s; color: %(muted)s; }
QLabel#brand { font-size: 15pt; font-weight: 700; color: %(text)s; padding: 0 6px; }
QLabel#pill { background: %(raised)s; border: 1px solid %(border)s; border-radius: 11px; padding: 3px 12px;
    color: %(muted)s; }
QLabel#pill[state="ready"] { border-color: %(cyan)s; color: %(cyan)s; }
QLabel#pill[state="action"] { border-color: %(warn)s; color: %(warn)s; }
QLabel#section { font-size: 11pt; font-weight: 700; color: %(cyan)s; }

QTreeView, QListView, QListWidget, QTableWidget, QTreeWidget, QPlainTextEdit, QTextBrowser {
    background: %(panel)s; alternate-background-color: %(raised)s; border: 1px solid %(border)s;
    border-radius: 10px; selection-background-color: %(blue)s; selection-color: %(on_blue)s; outline: 0; }
QTreeView::item, QListWidget::item { padding: 4px 2px; }
QTreeView::item:hover, QListView::item:hover, QListWidget::item:hover { background: %(hover)s; }
QTreeView::item:selected, QListView::item:selected, QListWidget::item:selected, QTableWidget::item:selected {
    background: %(blue)s; color: %(on_blue)s; }
QHeaderView::section { background: %(raised)s; color: %(muted)s; border: 0; border-bottom: 2px solid %(blue)s;
    padding: 6px 8px; font-weight: 600; }
QTableCornerButton::section { background: %(raised)s; border: 0; }

QPushButton { background: %(raised)s; color: %(text)s; border: 1px solid %(border)s; border-radius: 8px;
    padding: 6px 16px; }
QPushButton:hover { background: %(hover)s; border-color: %(blue)s; }
QPushButton:pressed { background: %(blue_lo)s; color: %(on_blue)s; }
QPushButton:focus { border-color: %(cyan)s; }
QPushButton:default, QPushButton#primary { background: %(blue)s; color: %(on_blue)s; border-color: %(blue_hi)s;
    font-weight: 600; }
QPushButton:default:hover, QPushButton#primary:hover { background: %(blue_hi)s; }
QPushButton:disabled, QPushButton#primary:disabled { background: %(panel)s; color: %(muted)s;
    border-color: %(border)s; }
QPushButton:flat { background: transparent; border-color: transparent; color: %(cyan)s; padding: 4px 8px; }
QPushButton:flat:hover { background: %(hover)s; }

QLineEdit, QComboBox { background: %(panel)s; color: %(text)s; border: 1px solid %(border)s;
    border-radius: 8px; padding: 5px 9px; min-height: 20px; selection-background-color: %(blue)s;
    selection-color: %(on_blue)s; }
QLineEdit:focus, QComboBox:focus { border-color: %(cyan)s; }
QLineEdit:read-only { color: %(muted)s; }
QComboBox::drop-down { border: 0; width: 24px; }
QComboBox::down-arrow { image: url("%(chevron)s"); width: 11px; height: 11px; }
/* Spin boxes keep the native Fusion frame so that their arrows stay visible. */
QSpinBox QLineEdit { border: 0; padding: 0; min-height: 0; background: transparent; }
QComboBox QAbstractItemView { background: %(panel)s; border: 1px solid %(blue)s;
    selection-background-color: %(blue)s; selection-color: %(on_blue)s; }

QTreeView::indicator, QListView::indicator, QCheckBox::indicator { width: 15px; height: 15px; border-radius: 4px;
    border: 1px solid %(muted)s; background: %(bg)s; }
QTreeView::indicator:hover, QListView::indicator:hover, QCheckBox::indicator:hover { border-color: %(cyan)s; }
QTreeView::indicator:checked, QListView::indicator:checked, QCheckBox::indicator:checked {
    background: %(blue)s; border-color: %(cyan)s; image: url("%(check)s"); }
QCheckBox:focus { color: %(cyan)s; }

QTabWidget::pane { border: 1px solid %(border)s; border-radius: 10px; top: -1px; }
QTabBar::tab { background: transparent; color: %(muted)s; padding: 7px 18px; border: 0;
    border-bottom: 3px solid transparent; }
QTabBar::tab:hover { color: %(text)s; }
QTabBar::tab:selected { color: %(text)s; border-bottom-color: %(blue)s; font-weight: 600; }
QTabBar::tab:focus { border-bottom-color: %(cyan)s; }

QSplitter::handle { background: %(bg)s; }
QSplitter::handle:hover { background: %(blue_lo)s; }
QStatusBar { background: %(panel)s; color: %(muted)s; border-top: 1px solid %(border)s; }
QStatusBar QLabel { color: %(muted)s; padding: 0 8px; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle { background: %(border)s; border-radius: 4px; min-height: 28px; min-width: 28px; }
QScrollBar::handle:hover { background: %(blue)s; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QSlider::groove:horizontal { height: 5px; background: %(raised)s; border-radius: 2px; }
QSlider::sub-page:horizontal { background: %(blue)s; border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; margin: -5px 0; border-radius: 7px; background: %(on_blue)s;
    border: 2px solid %(blue)s; }

QLabel#headline { font-size: 17pt; font-weight: 700; color: %(text)s; }
QPushButton#filterTile { background: %(panel)s; padding: 8px 6px; border-radius: 10px; font-weight: 600; }
QPushButton#filterTile:checked { background: %(blue)s; color: %(on_blue)s; border-color: %(cyan)s; }
QPushButton#filterTile:disabled { color: %(muted)s; }
QTableView { background: %(panel)s; alternate-background-color: %(raised)s; border: 1px solid %(border)s;
    border-radius: 10px; selection-background-color: %(blue)s; selection-color: %(on_blue)s; outline: 0; }
QMenu { background: %(panel)s; color: %(text)s; border: 1px solid %(blue)s; padding: 4px; }
QMenu::item { padding: 6px 22px; border-radius: 5px; }
QMenu::item:selected { background: %(blue)s; color: %(on_blue)s; }
QMenu::item:disabled { color: %(muted)s; }
QFrame#panel { background: %(panel)s; border: 1px solid %(border)s; border-radius: 10px; }
QFrame#panelHeader { background: %(raised)s; border: 0; border-bottom: 2px solid %(blue)s;
    border-top-left-radius: 9px; border-top-right-radius: 9px; }
QLabel#panelTitle { color: %(muted)s; font-weight: 700; }
QFrame#panel QTreeWidget { border: 0; border-radius: 0; background: transparent; }
QFrame#actionBar { background: %(panel)s; border: 1px solid %(blue)s; border-radius: 10px; }
QPushButton[error="true"] { border: 2px solid %(bad)s; color: %(bad)s; }
QLabel#errorText { color: %(bad)s; font-weight: 600; }
QFrame#card { background: %(panel)s; border: 1px solid %(border)s; border-radius: 14px; }
QFrame#card:hover { border-color: %(blue)s; }
QFrame#tile { background: %(raised)s; border: 1px solid %(border)s; border-radius: 10px; }
QLabel#tileValue { font-size: 13pt; font-weight: 700; color: %(text)s; }
QLabel#tileCaption { font-size: 8pt; color: %(muted)s; }
QLabel#muted { color: %(muted)s; }
QScrollArea { border: 0; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
"""


def apply(app: QApplication, appearance: str) -> None:
    """Apply "dark" (default) or "light" to the whole application."""
    tokens = LIGHT if appearance == "light" else DARK
    colors.clear()
    colors.update(tokens)
    app.styleHints().setColorScheme(Qt.ColorScheme.Light if appearance == "light" else Qt.ColorScheme.Dark)

    palette = QPalette()
    roles = QPalette.ColorRole
    for role, name in (
        (roles.Window, "bg"), (roles.Base, "panel"), (roles.AlternateBase, "raised"), (roles.Button, "raised"),
        (roles.WindowText, "text"), (roles.Text, "text"), (roles.ButtonText, "text"), (roles.Highlight, "blue"),
        (roles.HighlightedText, "on_blue"), (roles.PlaceholderText, "muted"), (roles.ToolTipBase, "raised"),
        (roles.ToolTipText, "text"), (roles.Link, "cyan"),
    ):  # fmt: skip
        palette.setColor(role, QColor(tokens[name]))
    for role in (roles.WindowText, roles.Text, roles.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(tokens["muted"]))
    app.setPalette(palette)

    folder = resources.files("awi_transfer_gui") / "resources"
    images = {name: str(folder / f"{name}.svg").replace("\\", "/") for name in ("check", "chevron")}
    app.setStyleSheet(_STYLE % {**tokens, **images})
