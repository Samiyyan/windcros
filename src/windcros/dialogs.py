"""Native dialogs: about, shortcuts help, clear data, certificate warning."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox,
                             QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from . import __version__, icons
from .paths import assets_dir


def _logo_label(size=72):
    label = QLabel()
    path = assets_dir() / "logo.png"
    if path.exists():
        pix = QPixmap(str(path))
        if not pix.isNull():
            label.setPixmap(pix.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation))
    return label


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About Windcros")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        row = QHBoxLayout()
        row.addWidget(_logo_label(64))
        titles = QVBoxLayout()
        name = QLabel("Windcros")
        name.setStyleSheet("font-size:26px;font-weight:700;")
        titles.addWidget(name)
        titles.addWidget(QLabel(f"Version {__version__}"))
        row.addLayout(titles)
        layout.addLayout(row)
        layout.addWidget(QLabel("Explore without boundaries.\n"
                                "A modern open-source browser built with Python, PyQt6 and Chromium (Qt WebEngine)."))
        layout.addWidget(QLabel("Licensed under the MIT License."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class ShortcutsDialog(QDialog):
    ROWS = [
        ("New tab", "Ctrl+T"), ("Close tab", "Ctrl+W"), ("Next / previous tab", "Ctrl+Tab / Ctrl+Shift+Tab"),
        ("Switch to tab 1–9", "Ctrl+1 … Ctrl+9"), ("Address bar", "Ctrl+L"), ("Find in page", "Ctrl+F"),
        ("Reload", "Ctrl+R / F5"), ("Stop loading", "Esc"), ("Bookmark page", "Ctrl+D"),
        ("History", "Ctrl+H"), ("Downloads", "Ctrl+J"), ("Clear browsing data", "Ctrl+Shift+Delete"),
        ("Zoom in / out / reset", "Ctrl++ / Ctrl+- / Ctrl+0"), ("Back / forward", "Alt+← / Alt+→"),
        ("New window", "Ctrl+N"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keyboard shortcuts")
        self.resize(460, 520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        for label, keys in self.ROWS:
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            row.addStretch()
            k = QLabel(keys)
            k.setStyleSheet("font-weight:600;")
            row.addWidget(k)
            layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class ClearDataDialog(QDialog):
    """Choose what to clear; returns chosen options via .options."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Clear browsing data")
        self.setMinimumWidth(380)
        self.options = {"history": True, "downloads": True, "cookies_cache": True}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addWidget(QLabel("Choose what to remove:"))
        self._history = QCheckBox("Browsing history")
        self._history.setChecked(True)
        self._downloads = QCheckBox("Download list (files on disk are kept)")
        self._downloads.setChecked(True)
        self._cache = QCheckBox("Cached images, cookies and site data")
        self._cache.setChecked(True)
        for w in (self._history, self._downloads, self._cache):
            layout.addWidget(w)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        clear_btn = QPushButton("Clear data")
        clear_btn.setObjectName("dangerBtn")
        clear_btn.clicked.connect(self._accept)
        buttons.addButton(clear_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _accept(self):
        self.options = {
            "history": self._history.isChecked(),
            "downloads": self._downloads.isChecked(),
            "cookies_cache": self._cache.isChecked(),
        }
        self.accept()


def confirm(parent, title: str, text: str) -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(text)
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    return box.exec() == QMessageBox.StandardButton.Yes


def certificate_dialog(parent, host: str, error_text: str) -> bool:
    """Warn about a certificate problem; True only if user explicitly continues."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle("Privacy warning — certificate problem")
    box.setText(f"The identity of <b>{host}</b> could not be verified.")
    box.setInformativeText(error_text + "\n\nYour connection may not be private. "
                           "Only continue if you trust this site and understand the risk.")
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    box.button(QMessageBox.StandardButton.Yes).setText("Continue anyway")
    box.button(QMessageBox.StandardButton.No).setText("Go back")
    return box.exec() == QMessageBox.StandardButton.Yes
