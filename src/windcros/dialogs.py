"""Native dialogs: about, shortcuts help, clear data, certificate warning."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox,
                             QHBoxLayout, QLabel, QListWidget, QMessageBox, QProgressBar,
                             QPushButton, QVBoxLayout, QWidget)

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


class PermissionDialog(QDialog):
    def __init__(self, parent, host: str, label: str):
        super().__init__(parent)
        self.choice = None
        self.remember = True
        self.setWindowTitle("Permission requested")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        head = QLabel(f"Allow {host} to use your {label}?")
        head.setStyleSheet("font-size:17px;font-weight:700;")
        head.setWordWrap(True)
        layout.addWidget(head)
        layout.addWidget(QLabel(
            f"{host} is requesting access to your {label}. "
            "Only allow this if you trust the site."))
        self._remember = QCheckBox("Remember my decision for this site")
        self._remember.setChecked(True)
        layout.addWidget(self._remember)
        buttons = QHBoxLayout()
        buttons.addStretch()
        deny_btn = QPushButton("Block")
        deny_btn.clicked.connect(lambda: self._choose("deny"))
        buttons.addWidget(deny_btn)
        allow_btn = QPushButton("Allow")
        allow_btn.setObjectName("primaryBtn")
        allow_btn.clicked.connect(lambda: self._choose("allow"))
        buttons.addWidget(allow_btn)
        layout.addLayout(buttons)

    def _choose(self, choice):
        self.choice = choice
        self.remember = self._remember.isChecked()
        self.accept()


class StorageDetailsDialog(QDialog):
    """Shows captured site-storage writes; can clear the site's storage."""

    def __init__(self, parent, events, origin, notifications_enabled, on_clear, on_toggle):
        super().__init__(parent)
        self.setWindowTitle("Site storage details")
        self.resize(560, 380)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        title = QLabel(f"Storage activity — {origin}")
        title.setStyleSheet("font-size:16px;font-weight:700;")
        layout.addWidget(title)
        layout.addWidget(QLabel("Writes detected on this site in Windcros (local/session storage)."))
        self._list = QListWidget()
        if events:
            for ev in events:
                self._list.addItem(
                    f"{ev.get('when','')}  {ev.get('op','setItem')}  {ev.get('store','localStorage')}  "
                    f"“{ev.get('key','')}”  ({ev.get('size', 0)} bytes)")
        else:
            self._list.addItem("No storage writes detected yet.")
        layout.addWidget(self._list)
        self._toggle = QCheckBox("Show storage notifications")
        self._toggle.setChecked(bool(notifications_enabled))
        self._toggle.toggled.connect(on_toggle)
        layout.addWidget(self._toggle)
        buttons = QHBoxLayout()
        clear_btn = QPushButton("Clear local storage for this site")
        clear_btn.setObjectName("dangerBtn")
        def _clear():
            on_clear()
            clear_btn.setText("Cleared")
            clear_btn.setEnabled(False)
            self._list.clear()
            self._list.addItem("Local storage cleared for this site.")
        clear_btn.clicked.connect(_clear)
        buttons.addWidget(clear_btn)
        buttons.addStretch()
        close_btn = QPushButton("Close")
        close_btn.setObjectName("primaryBtn")
        close_btn.clicked.connect(self.accept)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)


class DiscordPromptDialog(QDialog):
    """Startup consent prompt for Discord Rich Presence."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.choice = None
        self.setWindowTitle("Discord Rich Presence")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(12)
        row = QHBoxLayout()
        row.addWidget(_logo_label(48))
        head = QLabel("Allow Discord Rich Presence?")
        head.setStyleSheet("font-size:19px;font-weight:700;")
        row.addWidget(head)
        layout.addLayout(row)
        layout.addWidget(QLabel(
            "Windcros can show what you're browsing in your Discord status "
            "(page title, and the site domain only if you allow it in Settings).\n\n"
            "Application ID: 1581973596123697154. "
            "Nothing is shared unless you click Allow, and you can turn it "
            "off any time in Settings → Discord Rich Presence."))
        self._remember = QCheckBox("Remember my decision")
        self._remember.setChecked(True)
        layout.addWidget(self._remember)
        buttons = QHBoxLayout()
        buttons.addStretch()
        deny_btn = QPushButton("Deny")
        deny_btn.clicked.connect(lambda: self._choose("deny"))
        buttons.addWidget(deny_btn)
        allow_btn = QPushButton("Allow")
        allow_btn.setObjectName("primaryBtn")
        allow_btn.clicked.connect(lambda: self._choose("allow"))
        buttons.addWidget(allow_btn)
        layout.addLayout(buttons)

    @property
    def remember(self) -> bool:
        return self._remember.isChecked()

    def _choose(self, choice: str) -> None:
        self.choice = choice
        self.accept()


class UpdateDialog(QDialog):
    """Small update window: release notes, download progress, install."""

    def __init__(self, parent, release: dict, on_download, on_cancel):
        super().__init__(parent)
        self._on_cancel = on_cancel
        self.setWindowTitle("Windcros update available")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(12)
        row = QHBoxLayout()
        row.addWidget(_logo_label(44))
        titles = QVBoxLayout()
        head = QLabel(f"Windcros {release.get('tag', '')} is available")
        head.setStyleSheet("font-size:18px;font-weight:700;")
        titles.addWidget(head)
        titles.addWidget(QLabel(release.get("published_at", "")[:10] or "New release"))
        row.addLayout(titles)
        layout.addLayout(row)
        body = (release.get("body") or "A new Windcros build is ready.")[:1800]
        notes = QLabel(body)
        notes.setWordWrap(True)
        layout.addWidget(notes)
        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setVisible(False)
        layout.addWidget(self._progress)
        self._status = QLabel("")
        self._status.setObjectName("dimLabel")
        layout.addWidget(self._status)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self._later_btn = QPushButton("Later")
        self._later_btn.clicked.connect(self._cancel_and_close)
        buttons.addWidget(self._later_btn)
        self._download_btn = QPushButton("Download & install")
        self._download_btn.setObjectName("primaryBtn")
        def _download():
            self._download_btn.setEnabled(False)
            self._later_btn.setText("Cancel")
            self._progress.setVisible(True)
            self._status.setText("Downloading…")
            on_download()
        self._download_btn.clicked.connect(_download)
        buttons.addWidget(self._download_btn)
        layout.addLayout(buttons)

    def _cancel_and_close(self) -> None:
        self._on_cancel()
        self.close()

    def set_progress(self, pct: int) -> None:
        self._progress.setValue(max(0, min(100, pct)))
        self._status.setText(f"Downloading… {pct}%" if pct >= 0 else "Downloading…")

    def set_status(self, text: str) -> None:
        self._status.setText(text)

    def set_failed(self, message: str) -> None:
        self._status.setText(f"Update failed: {message}")
        self._download_btn.setEnabled(True)
        self._later_btn.setText("Close")

    def closeEvent(self, event):
        self._on_cancel()
        super().closeEvent(event)
