"""A single browser tab: WebEngine view + loading progress bar."""
from __future__ import annotations

from PyQt6.QtCore import QUrl, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QProgressBar, QVBoxLayout, QWidget

from .browser_view import BrowserView
from .profile import apply_page_settings
from .url_utils import is_internal


class BrowserTab(QWidget):
    title_changed = pyqtSignal()
    url_changed = pyqtSignal(str)
    icon_changed = pyqtSignal()
    load_started = pyqtSignal()

    def __init__(self, profile, settings, bridge, parent=None, internal_html_factory=None):
        super().__init__(parent)
        self._internal_factory = internal_html_factory
        self._last_internal_load = ("", 0.0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.progress = QProgressBar(self)
        self.progress.setRange(0, 100)
        self.progress.setValue(100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        layout.addWidget(self.progress)

        self.view = BrowserView(profile, self)
        apply_page_settings(self.view.page(), settings)
        # JS bridge: pages call windcros://bridge/<action> URLs, intercepted
        # in BrowserPage.acceptNavigationRequest (see MainWindow). No
        # QWebChannel — its client script is not served by this Qt build.
        layout.addWidget(self.view)

        self.view.setZoomFactor(1.0)
        self._zoom = 1.0

        self.view.titleChanged.connect(lambda _t: self.title_changed.emit())
        self.view.urlChanged.connect(self._on_url)
        self.view.iconChanged.connect(lambda _i: self.icon_changed.emit())
        self.view.loadStarted.connect(self._on_started)
        self.view.loadProgress.connect(self.progress.setValue)
        self.view.loadFinished.connect(lambda ok: self.progress.setValue(100))

    def _on_url(self, url: QUrl) -> None:
        self.url_changed.emit(url.toString())

    def _on_started(self) -> None:
        self.progress.setValue(0)
        self.load_started.emit()

    # -- properties ---------------------------------------------------------
    @property
    def url(self) -> str:
        return self.view.url().toString()

    @property
    def title(self) -> str:
        text = self.view.title().strip()
        if text:
            return text
        if is_internal(self.url):
            return {"newtab": "New Tab", "history": "History", "bookmarks": "Bookmarks",
                    "downloads": "Downloads", "settings": "Settings", "help": "Help"}.get(
                        QUrl(self.url).host(), "Windcros")
        return self.url or "New Tab"

    @property
    def icon(self) -> QIcon:
        ic = self.view.icon()
        if not ic.isNull():
            return ic
        return QIcon()

    # -- navigation ---------------------------------------------------------
    def load(self, url: str) -> None:
        if not url:
            return
        if is_internal(url) and self._internal_factory is not None:
            html = self._internal_factory(url)
            if html is not None:
                import time
                self._last_internal_load = (url, time.time())
                self.view.setHtml(html, QUrl(url))
                return
        self.view.setUrl(QUrl(url))

    def reload(self) -> None:
        if is_internal(self.url) and self._internal_factory is not None:
            self.load(self.url)
        else:
            self.view.reload()

    def stop(self) -> None:
        self.view.stop()

    def back(self) -> None:
        self.view.back()

    def forward(self) -> None:
        self.view.forward()

    def can_go_back(self) -> bool:
        return self.view.history().canGoBack()

    def can_go_forward(self) -> bool:
        return self.view.history().canGoForward()

    def is_loading(self) -> bool:
        return self.view.isLoading() if hasattr(self.view, "isLoading") else False

    def set_zoom(self, factor: float) -> None:
        self._zoom = max(0.25, min(5.0, factor))
        self.view.setZoomFactor(self._zoom)

    @property
    def zoom(self) -> float:
        return self._zoom

    def find_text(self, text: str, reverse: bool = False) -> None:
        from PyQt6.QtWebEngineCore import QWebEnginePage
        flags = QWebEnginePage.FindFlag.FindBackward if reverse else QWebEnginePage.FindFlag(0)
        self.view.findText(text, flags)
