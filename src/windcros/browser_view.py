"""WebEngine page/view: popups, certificate errors, custom context menu."""
from __future__ import annotations

from PyQt6.QtCore import QUrl, pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QMenu

from . import icons


class BrowserPage(QWebEnginePage):
    certificate_error_confirm = pyqtSignal(object, object)  # error, callback holder list

    def __init__(self, profile, parent=None):
        super().__init__(profile, parent)
        self.certificate_decision = None  # callable(error) -> bool, set by owner

    def acceptNavigationRequest(self, url, _nav_type, _is_main_frame) -> bool:
        # windcros:// pages are delivered via setHtml (see BrowserTab.load);
        # intercept main-frame navigations to them so Chromium never has
        # to pull the document through the scheme handler.
        if url.scheme() == "windcros":
            if __import__("os").environ.get("WINDCROS_DEBUG"):
                print("acceptNavigationRequest:", url.toString(), flush=True)
            callback = getattr(self, "navigation_interceptor", None)
            if callback is not None:
                callback(url.toString())
                return False
        return super().acceptNavigationRequest(url, _nav_type, _is_main_frame)

    def createWindow(self, window_type):
        # Owner replaces this via `popup_handler` attribute -> new tab.
        handler = getattr(self, "popup_handler", None)
        if handler is not None:
            return handler(window_type)
        return None

    def certificateError(self, error) -> bool:
        if self.certificate_decision is not None:
            try:
                return bool(self.certificate_decision(error))
            except Exception:
                return False
        return False


class BrowserView(QWebEngineView):
    """QWebEngineView with a Windcros context menu and link-hover reporting."""

    open_in_new_tab_requested = pyqtSignal(str)

    def __init__(self, profile, parent=None):
        super().__init__(parent)
        page = BrowserPage(profile, self)
        self.setPage(page)
        self.setZoomFactor(1.0)
        self._owner = None  # MainWindow sets popup_handler + menu actions

    @property
    def browser_page(self) -> BrowserPage:
        return self.page()  # type: ignore[return-value]

    def createWindow(self, window_type):
        handler = getattr(self.browser_page, "popup_handler", None)
        if handler is not None:
            return handler(window_type)
        return None

    # -- context menu ------------------------------------------------------
    def contextMenuEvent(self, event):
        hit_fn = getattr(self.page(), "hitTestContent", None)
        hit = hit_fn(event.pos()) if hit_fn is not None else None
        menu = QMenu(self)
        url = hit.linkUrl().toString() if hit else ""
        is_link = bool(url)
        media_url = hit.mediaUrl().toString() if hit and not hit.mediaUrl().isEmpty() else ""
        owner = self._owner

        def act(icon_name, text, slot, enabled=True):
            color = getattr(owner, "chrome_icon_color", lambda: "#dbe4ff")() if owner is not None else "#dbe4ff"
            a = QAction(icons.icon(icon_name, color, 16), text, menu)
            a.setEnabled(enabled)
            a.triggered.connect(slot)
            menu.addAction(a)
            return a

        hist = self.history()
        act("back", "Back", lambda: self.back(), hist.canGoBack())
        act("forward", "Forward", lambda: self.forward(), hist.canGoForward())
        act("reload", "Reload", self.reload)
        menu.addSeparator()
        if is_link:
            act("external", "Open link in new tab", lambda u=url: self.open_in_new_tab_requested.emit(u))
            act("copy", "Copy link address", lambda u=url: owner.copy_text(u) if owner else None)
            menu.addSeparator()
        if media_url:
            act("download", "Save media as…", lambda u=media_url: owner.download_url(u) if owner else None)
            menu.addSeparator()
        if hit and hit.isContentSelected():
            act("copy", "Copy", lambda: self.triggerPageAction(QWebEnginePage.WebAction.Copy))
        act("search", "Find in page…", lambda: owner.open_find() if owner else None)
        if owner is not None:
            act("bookmark", "Bookmark this page", owner.toggle_bookmark_current)
            act("download", "Save page as…", self.save_page)
        menu.addSeparator()
        act("info", "View page source", self.view_source)
        icon_color = getattr(owner, "chrome_icon_color", lambda: "#dbe4ff")() if owner is not None else "#dbe4ff"
        settings_action = QAction(icons.icon("settings", icon_color, 16), "Inspect element", menu)
        settings_action.triggered.connect(lambda: self.triggerPageAction(QWebEnginePage.WebAction.InspectElement))
        menu.addAction(settings_action)
        menu.exec(event.globalPos())

    def save_page(self) -> None:
        from PyQt6.QtCore import QStandardPaths
        from PyQt6.QtWidgets import QFileDialog
        from pathlib import Path
        default_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation) or str(Path.home())
        title = self.title() or "page"
        path, _ = QFileDialog.getSaveFileName(self, "Save page", str(Path(default_dir) / f"{title}.html"),
                                              "HTML files (*.html *.htm);;All files (*)")
        if path:
            from PyQt6.QtCore import QUrl as _QUrl
            fmt_enum = QWebEnginePage.SavePageFormat
            fmt = getattr(fmt_enum, "HtmlWithSingleFile", None)
            if fmt is None:
                fmt = getattr(fmt_enum, "SingleHtmlFile", 0)
            self.page().save(_QUrl.fromLocalFile(path), fmt)

    def view_source(self) -> None:
        url = self.url()
        if not url.isEmpty():
            source = QUrl(f"view-source:{url.toString()}")
            self.open_in_new_tab_requested.emit(source.toString())
