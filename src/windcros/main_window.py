"""Windcros main window: custom chrome, tabs, toolbar, find bar, download tray."""
from __future__ import annotations

from PyQt6 import sip
from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QColor, QIcon, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import (QApplication, QCompleter, QFileDialog, QHBoxLayout, QLabel,
                             QLineEdit, QMainWindow, QMessageBox, QPushButton, QStackedWidget,
                             QVBoxLayout, QWidget)

from . import __version__, icons
from .dialogs import AboutDialog, ClearDataDialog, ShortcutsDialog, certificate_dialog, confirm
from .pages import error_html
from .paths import assets_dir
from .tab import BrowserTab
from .tabbar import TabBar
from .theme import PALETTES, resolve_theme, stylesheet
from .url_utils import domain_of, favicon_url, human_bytes, is_internal, normalize_input


def system_is_dark() -> bool:
    palette = QApplication.palette()
    color = palette.color(QApplication.colorRole().Window) if hasattr(QApplication, "colorRole") else palette.window().color()
    return color.lightness() < 128


class TitleBar(QWidget):
    def __init__(self, window, parent=None):
        super().__init__(parent)
        self._window = window
        self._drag_pos = None
        self.setObjectName("titleBar")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self._window.isMaximized():
            self._drag_pos = event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and not self._window.isMaximized():
            self._window.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None

    def mouseDoubleClickEvent(self, event):
        self._window.toggle_maximized()


class ResizeGrip(QWidget):
    def __init__(self, edges, parent=None):
        super().__init__(parent)
        self._edges = edges
        self.on_press = None  # callable(edges, event), set by MainWindow

    def mousePressEvent(self, event):
        if self.on_press is not None:
            self.on_press(self._edges, event)
        else:
            super().mousePressEvent(event)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setStyleSheet("background: transparent;")
        self.setCursor(Qt.CursorShape.SizeFDiag if edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge)
                       else Qt.CursorShape.SizeBDiag if edges in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge)
                       else Qt.CursorShape.SizeHorCursor if edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge)
                       else Qt.CursorShape.SizeVerCursor)


class MainWindow(QMainWindow):
    def __init__(self, services, initial_urls=None, parent=None):
        super().__init__(parent)
        self.services = services
        self.db = services.db
        self.settings = services.settings
        self.profile = services.profile
        self.downloads = services.download_manager
        self.bridge = services.make_bridge(self)
        self._resolved_theme = services.resolved_theme()
        self._updating_address = False
        self._showing_error: set[int] = set()
        self._session_timer = QTimer(self)
        self._session_timer.setSingleShot(True)
        self._session_timer.timeout.connect(self._save_session)
        self._download_reload_timer = QTimer(self)
        self._download_reload_timer.setSingleShot(True)
        self._download_reload_timer.timeout.connect(self._maybe_reload_downloads_page)

        self.setWindowTitle("Windcros")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.resize(1280, 800)
        self.setMinimumSize(720, 480)
        logo = assets_dir() / "icon-256.png"
        if logo.exists():
            self.setWindowIcon(QIcon(str(logo)))

        self._build_ui()
        self._build_shortcuts()
        self._apply_stylesheet()
        self.downloads.changed.connect(self._on_downloads_changed)
        self.downloads.started.connect(lambda name: self._toast(f"Downloading {name}"))
        self._on_downloads_changed()

        urls = [u for u in (initial_urls or []) if u]
        session_tabs = []
        if self.settings.get("restore_session"):
            session = self.settings.get("session") or {}
            session_tabs = [t for t in session.get("tabs", []) if t]
        if urls:
            for url in urls:
                self.add_tab(normalize_input(url, self.settings.search_template), activate=True)
        elif session_tabs:
            active = int((self.settings.get("session") or {}).get("active", 0))
            for url in session_tabs:
                self.add_tab(url, activate=False)
            self.switch_tab(min(active, self.tab_count() - 1))
        else:
            self.add_tab(self.settings.get("homepage") or "windcros://newtab", activate=True)
        self.refresh_bookmarks_bar()
        self._restore_geometry()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("chrome")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Title bar ---------------------------------------------------------
        self._title_bar = TitleBar(self, central)
        title_layout = QHBoxLayout(self._title_bar)
        title_layout.setContentsMargins(12, 4, 8, 0)
        title_layout.setSpacing(6)
        logo_label = QLabel(self._title_bar)
        logo_path = assets_dir() / "logo.png"
        if logo_path.exists():
            pix = QPixmap(str(logo_path))
            logo_label.setPixmap(pix.scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        title_layout.addWidget(logo_label)
        app_label = QLabel("Windcros", self._title_bar)
        app_label.setObjectName("appTitle")
        title_layout.addWidget(app_label)

        self.tab_bar = TabBar(self._title_bar)
        self.tab_bar.tab_selected.connect(lambda i: self.switch_tab(i))
        self.tab_bar.tab_closed.connect(lambda i: self.close_tab(i))
        self.tab_bar.new_tab_requested.connect(lambda: self.add_tab("windcros://newtab"))
        self.tab_bar.tab_context.connect(self._tab_context_menu)
        self.tab_bar.tabs_reordered.connect(self._reorder_tab)
        title_layout.addWidget(self.tab_bar, 1)

        self._max_btn = self._window_button("maximize", self.toggle_maximized, "Maximize")
        min_btn = self._window_button("minimize", self.showMinimized, "Minimize")
        close_btn = self._window_button("close", self.close, "Close", object_name="windowBtnClose")
        for b in (min_btn, self._max_btn, close_btn):
            title_layout.addWidget(b)
        root.addWidget(self._title_bar)

        # Toolbar -------------------------------------------------------------
        toolbar = QWidget(central)
        toolbar.setObjectName("toolbar")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(10, 8, 10, 8)
        tb.setSpacing(4)
        self._back_btn = self._icon_button("back", "Back (Alt+←)", lambda: self._current_tab() and self._current_tab().back())
        self._fwd_btn = self._icon_button("forward", "Forward (Alt+→)", lambda: self._current_tab() and self._current_tab().forward())
        self._reload_btn = self._icon_button("reload", "Reload (Ctrl+R)", self._reload_or_stop)
        self._home_btn = self._icon_button("home", "Home", self.go_home)
        for b in (self._back_btn, self._fwd_btn, self._reload_btn, self._home_btn):
            tb.addWidget(b)

        self._address = QLineEdit(toolbar)
        self._address.setObjectName("addressBar")
        self._address.setPlaceholderText("Search or enter address…")
        self._address.returnPressed.connect(self._address_submitted)
        self._address.focusInEvent = self._address_focus_in  # replaced below via event filter style
        self._address.installEventFilter(self)
        self._lock_action = QAction(icons.icon("search", "#9aa3c7", 16), "Site information", self._address)
        self._lock_action.triggered.connect(self._show_site_info)
        self._address.addAction(self._lock_action, QLineEdit.ActionPosition.LeadingPosition)
        self._star_action = QAction(icons.icon("star", "#9aa3c7", 16), "Bookmark this page (Ctrl+D)", self._address)
        self._star_action.triggered.connect(self.toggle_bookmark_current)
        self._address.addAction(self._star_action, QLineEdit.ActionPosition.TrailingPosition)
        from PyQt6.QtCore import QStringListModel
        self._completer_model = QStringListModel(self)
        self._completer = QCompleter(self._completer_model, self._address)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._address.setCompleter(self._completer)
        tb.addWidget(self._address, 1)

        self._downloads_btn = self._icon_button("download", "Downloads (Ctrl+J)", self._toggle_download_tray)
        self._profile_btn = self._icon_button("globe", "Profile & data", lambda: self.navigate_current("windcros://settings"))
        self._menu_btn = self._icon_button("menu", "Menu", self._open_main_menu)
        tb.addWidget(self._downloads_btn)
        tb.addWidget(self._profile_btn)
        tb.addWidget(self._menu_btn)
        root.addWidget(toolbar)

        # Bookmarks bar ---------------------------------------------------------
        self._bookmarks_bar = QWidget(central)
        self._bookmarks_bar.setObjectName("bookmarkBar")
        self._bookmarks_bar.setVisible(bool(self.settings.get("show_bookmarks_bar")))
        bm_layout = QHBoxLayout(self._bookmarks_bar)
        bm_layout.setContentsMargins(12, 4, 12, 4)
        bm_layout.setSpacing(2)
        self._bm_buttons_layout = bm_layout
        root.addWidget(self._bookmarks_bar)

        # Tabs stack ------------------------------------------------------------
        self._stack = QStackedWidget(central)
        root.addWidget(self._stack, 1)

        # Overlays (find bar, download tray, toast, link status) --------------
        self._find_bar = self._build_find_bar(central)
        self._download_tray = self._build_download_tray(central)
        self._toast_label = QLabel(central)
        self._toast_label.setObjectName("toastLabel")
        self._toast_label.hide()
        self._toast_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._link_label = QLabel(central)
        self._link_label.setObjectName("toastLabel")
        self._link_label.hide()
        self._link_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._toast_label.hide)

        self._grips: list[ResizeGrip] = []
        grip_specs = [
            Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge,
            Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.TopEdge,
            Qt.Edge.LeftEdge | Qt.Edge.BottomEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge,
        ]
        for edges in grip_specs:
            grip = ResizeGrip(edges, central)
            grip.on_press = lambda ed, e: self._start_system_resize(ed, e)
            self._grips.append(grip)

    def _build_find_bar(self, parent) -> QWidget:
        bar = QWidget(parent)
        bar.setObjectName("findBar")
        bar.hide()
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)
        self._find_edit = QLineEdit(bar)
        self._find_edit.setPlaceholderText("Find in page")
        self._find_edit.setFixedWidth(220)
        self._find_edit.textChanged.connect(self._do_find)
        self._find_edit.returnPressed.connect(lambda: self._find_step(False))
        layout.addWidget(self._find_edit)
        self._find_count = QLabel("", bar)
        layout.addWidget(self._find_count)
        for name, tip, slot in (("back", "Previous (Shift+Enter)", lambda: self._find_step(True)),
                                ("forward", "Next (Enter)", lambda: self._find_step(False))):
            btn = QPushButton(bar)
            btn.setObjectName("iconBtn")
            btn.setIcon(icons.icon(name, "#cdd6f4", 16))
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            layout.addWidget(btn)
        close_btn = QPushButton(bar)
        close_btn.setObjectName("iconBtn")
        close_btn.setIcon(icons.icon("close", "#cdd6f4", 16))
        close_btn.setToolTip("Close (Esc)")
        close_btn.clicked.connect(self._close_find)
        layout.addWidget(close_btn)
        return bar

    def _build_download_tray(self, parent) -> QWidget:
        tray = QWidget(parent)
        tray.setObjectName("downloadTray")
        tray.hide()
        tray.setFixedWidth(420)
        layout = QVBoxLayout(tray)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        header = QHBoxLayout()
        title = QLabel("Downloads")
        title.setStyleSheet("font-size:16px;font-weight:700;")
        header.addWidget(title)
        header.addStretch()
        view_all = QPushButton("View all")
        view_all.setObjectName("iconBtn")
        view_all.clicked.connect(lambda: (self._download_tray.hide(), self.navigate_current("windcros://downloads")))
        header.addWidget(view_all)
        layout.addLayout(header)
        self._tray_body = QVBoxLayout()
        layout.addLayout(self._tray_body)
        return tray

    def _window_button(self, icon_name, slot, tip, object_name="windowBtn"):
        btn = QPushButton(self._title_bar)
        btn.setObjectName(object_name)
        btn.setIcon(icons.icon(icon_name, "#cdd6f4", 16))
        btn.setToolTip(tip)
        btn.setFixedSize(42, 28)
        btn.clicked.connect(slot)
        return btn

    def _icon_button(self, icon_name, tip, slot):
        btn = QPushButton()
        btn.setObjectName("iconBtn")
        btn.setIcon(icons.icon(icon_name, "#cdd6f4", 19))
        btn.setToolTip(tip)
        btn.setFixedSize(36, 36)
        btn.clicked.connect(slot)
        return btn

    def _start_system_resize(self, edges, event) -> None:
        handle = self.windowHandle()
        if handle is not None:
            try:
                handle.startSystemResize(edges)
                return
            except Exception:
                pass
        event.ignore()

    def eventFilter(self, obj, event) -> bool:
        if obj is self._address:
            from PyQt6.QtCore import QEvent
            if event.type() == QEvent.Type.FocusIn and not self._updating_address:
                self._address.selectAll()
                self._refresh_completer()
            if event.type() == QEvent.Type.FocusOut and not self._address.hasFocus():
                tab = self._current_tab()
                if tab is not None:
                    QTimer.singleShot(0, lambda: self._sync_address(tab.url))
        return super().eventFilter(obj, event)

    def _address_focus_in(self, event):  # kept for compatibility; real work in eventFilter
        super().focusInEvent(event)

    # -------------------------------------------------------------- styling
    def _apply_stylesheet(self) -> None:
        self._resolved_theme = self.services.resolved_theme()
        self.setStyleSheet(stylesheet(self._resolved_theme))
        self.tab_bar.set_new_button_icon("#eef1ff")
        is_max = self.isMaximized()
        self._max_btn.setIcon(icons.icon("restore" if is_max else "maximize", "#cdd6f4", 16))
        self._refresh_tab_bar()
        self.refresh_bookmarks_bar()
        self._update_toolbar_state()

    def apply_theme_mode(self, mode: str) -> None:
        if mode not in ("dark", "light", "system"):
            return
        self.settings.set("theme", mode)
        for window in QApplication.topLevelWidgets():
            if isinstance(window, MainWindow):
                window._apply_stylesheet()
        tab = self._current_tab()
        if tab is not None and is_internal(tab.url):
            tab.reload()
        self._toast(f"Theme: {mode.title()}")

    def apply_wallpaper(self, name: str) -> None:
        if name not in ("sunset", "ocean", "forest", "aurora", "gradient"):
            return
        self.settings.update({"wallpaper": name, "custom_wallpaper": ""})
        tab = self._current_tab()
        if tab is not None and tab.url == "windcros://newtab":
            tab.reload()

    def choose_wallpaper_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose wallpaper", "", "Images (*.png *.jpg *.jpeg *.webp *.svg)")
        if not path:
            return
        dest_dir = self.services.data_dir / "wallpapers"
        dest_dir.mkdir(parents=True, exist_ok=True)
        suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ".png"
        dest = dest_dir / f"custom{suffix}"
        from shutil import copyfile
        copyfile(path, dest)
        self.settings.set("custom_wallpaper", str(dest))
        tab = self._current_tab()
        if tab is not None and tab.url == "windcros://newtab":
            tab.reload()
        self._toast("Custom wallpaper applied")

    # -------------------------------------------------------------- tabs
    @property
    def _tabs(self) -> list[BrowserTab]:
        return [self._stack.widget(i) for i in range(self._stack.count())]  # type: ignore[return-value]

    def tab_count(self) -> int:
        return self._stack.count()

    def _current_tab(self) -> BrowserTab | None:
        widget = self._stack.currentWidget()
        return widget if isinstance(widget, BrowserTab) else None

    def add_tab(self, url: str = "windcros://newtab", activate: bool = True) -> BrowserTab:
        tab = BrowserTab(self.profile, self.settings, self.bridge, self._stack,
                         internal_html_factory=self.services.handler.render_page)
        tab.view._owner = self
        tab.view.browser_page.popup_handler = lambda _wt, _tab=tab: self._popup_page()

        def _intercept_nav(url_str, _tab=tab):
            import time
            last_url, last_ts = _tab._last_internal_load
            if url_str == last_url and time.time() - last_ts < 1.0:
                return  # our own setHtml() navigation — ignore
            _tab.load(url_str)

        tab.view.browser_page.navigation_interceptor = _intercept_nav
        tab.view.browser_page.certificate_decision = self._certificate_decision
        tab.view.open_in_new_tab_requested.connect(lambda u: self.add_tab(normalize_input(u, self.settings.search_template) if not u.startswith("view-source:") else u))
        tab.view.page().linkHovered.connect(lambda u: self._show_link(u, tab))
        tab.view.page().findTextFinished.connect(
            lambda result, _tab=tab: self._on_find_result(result, _tab))
        tab.title_changed.connect(lambda _tab=tab: self._on_tab_changed(_tab))
        tab.url_changed.connect(lambda _u, _tab=tab: self._on_tab_changed(_tab))
        tab.icon_changed.connect(lambda _tab=tab: self._refresh_tab_bar())
        tab.load_started.connect(self._update_toolbar_state)
        tab.view.loadFinished.connect(lambda ok, _tab=tab: self._on_load_finished(ok, _tab))
        self._stack.addWidget(tab)
        tab.load(url)
        self._refresh_tab_bar()
        if activate:
            self.switch_tab(self._stack.indexOf(tab))
            if is_internal(url) and "newtab" in url:
                self._address.setFocus(Qt.FocusReason.OtherFocusReason)
        self._schedule_session_save()
        return tab

    def _popup_page(self):
        tab = self.add_tab("windcros://newtab", activate=True)
        return tab.view.page()

    def switch_tab(self, index: int) -> None:
        if 0 <= index < self._stack.count():
            self._stack.setCurrentIndex(index)
            self._refresh_tab_bar()
            tab = self._current_tab()
            if tab is not None:
                self._sync_address(tab.url)
                self._update_toolbar_state()
                self.setWindowTitle(f"{tab.title} — Windcros" if not is_internal(tab.url) or "newtab" not in tab.url else "Windcros")
            self._schedule_session_save()

    def close_tab(self, index: int) -> None:
        if index < 0 or index >= self._stack.count():
            return
        if self._stack.count() == 1:
            self.close()
            return
        widget = self._stack.widget(index)
        self._stack.removeWidget(widget)
        widget.deleteLater()
        current = min(index, self._stack.count() - 1)
        self.switch_tab(current)

    def _reorder_tab(self, source: int, target: int) -> None:
        tabs = self._tabs
        if not (0 <= source < len(tabs) and 0 <= target < len(tabs)):
            return
        current = self._current_tab()
        tab = tabs.pop(source)
        tabs.insert(target, tab)
        # QStackedWidget has no public move; rebuild order.
        for t in tabs:
            self._stack.removeWidget(t)
        for t in tabs:
            self._stack.addWidget(t)
        if current is not None:
            self._stack.setCurrentWidget(current)
        self._refresh_tab_bar()
        self._schedule_session_save()

    def _refresh_tab_bar(self) -> None:
        if __import__("os").environ.get("WINDCROS_DEBUG"):
            print("refresh tab bar, tabs:", self.tab_count(), flush=True)
        data = [(t.title, t.icon) for t in self._tabs]
        self.tab_bar.rebuild(data, self._stack.currentIndex())

    def _tab_context_menu(self, index: int, pos) -> None:
        from PyQt6.QtWidgets import QMenu
        if not (0 <= index < self._stack.count()):
            return
        self.switch_tab(index)
        tab = self._current_tab()
        menu = QMenu(self)
        menu.addAction("New tab", lambda: self.add_tab("windcros://newtab"))
        if tab is not None:
            menu.addAction(icons.icon("copy", "#cdd6f4", 16), "Duplicate tab", lambda: self.add_tab(tab.url))
            menu.addAction(icons.icon("reload", "#cdd6f4", 16), "Reload tab", tab.reload)
        menu.addSeparator()
        if tab is not None:
            menu.addAction(icons.icon("bookmark", "#cdd6f4", 16), "Bookmark this tab", self.toggle_bookmark_current)
        menu.addAction(icons.icon("close", "#cdd6f4", 16), "Close tab", lambda: self.close_tab(index))
        menu.addAction("Close other tabs", self._close_other_tabs)
        menu.exec(pos)

    def _close_other_tabs(self) -> None:
        keep = self._stack.currentIndex()
        for i in reversed(range(self._stack.count())):
            if i != keep:
                widget = self._stack.widget(i)
                self._stack.removeWidget(widget)
                widget.deleteLater()
        self.switch_tab(0)

    # -------------------------------------------------------------- navigation
    def navigate_current(self, url: str) -> None:
        tab = self._current_tab()
        if tab is None:
            self.add_tab(normalize_input(url, self.settings.search_template))
            return
        tab.load(normalize_input(url, self.settings.search_template))

    def submit_search(self, query: str) -> None:
        self.navigate_current(query)

    def _address_submitted(self) -> None:
        text = self._address.text()
        self._completer.popup().hide()
        self.navigate_current(text)
        self._address.clearFocus()

    def reload_current(self) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.reload()

    def go_home(self) -> None:
        self.navigate_current(self.settings.get("homepage") or "windcros://newtab")

    def _reload_or_stop(self) -> None:
        tab = self._current_tab()
        if tab is None:
            return
        if tab.progress.value() < 100:
            tab.stop()
        else:
            tab.reload()

    def _sync_address(self, url: str) -> None:
        self._updating_address = True
        if is_internal(url) and url.rstrip("/").endswith("newtab"):
            self._address.setText("")
            self._lock_action.setIcon(icons.icon("search", "#9aa3c7", 16))
        elif is_internal(url):
            self._address.setText(url)
            self._lock_action.setIcon(icons.icon("search", "#9aa3c7", 16))
        else:
            self._address.setText(url)
            self._lock_action.setIcon(icons.icon("lock", "#2ee59d", 16))
        self._update_star()
        self._updating_address = False

    def _update_star(self) -> None:
        tab = self._current_tab()
        bookmarked = tab is not None and self.db.is_bookmarked(tab.url)
        self._star_action.setIcon(icons.icon("star", "#ffd60a" if bookmarked else "#9aa3c7", 16, filled=bookmarked))

    def _update_toolbar_state(self) -> None:
        if __import__("os").environ.get("WINDCROS_DEBUG"):
            print("update_toolbar_state", flush=True)
        tab = self._current_tab()
        has = tab is not None
        self._back_btn.setEnabled(has and tab.can_go_back())
        self._fwd_btn.setEnabled(has and tab.can_go_forward())
        loading = has and tab.progress.value() < 100
        self._reload_btn.setIcon(icons.icon("close" if loading else "reload", "#cdd6f4", 19))
        self._reload_btn.setToolTip("Stop loading" if loading else "Reload (Ctrl+R)")

    def _show_site_info(self) -> None:
        tab = self._current_tab()
        if tab is None:
            return
        url = tab.url
        if is_internal(url):
            QMessageBox.information(self, "Windcros page", f"{url}\n\nThis is a built-in Windcros page.")
            return
        secure = "Secure HTTPS connection" if url.startswith("https://") else "Not encrypted (HTTP)"
        bookmarked = "Bookmarked ✓" if self.db.is_bookmarked(url) else "Not bookmarked yet (Ctrl+D)"
        QMessageBox.information(self, "Site information",
                                f"{url}\n\nDomain: {domain_of(url) or '—'}\n{secure}\n{bookmarked}")

    def _refresh_completer(self) -> None:
        entries = [r["url"] for r in self.db.history(limit=300)]
        entries += [b["url"] for b in self.db.bookmarks()]
        seen: list[str] = []
        for e in entries:
            if e not in seen:
                seen.append(e)
        self._completer_model.setStringList(seen)

    # -------------------------------------------------------------- tab events
    def _on_tab_changed(self, tab: BrowserTab) -> None:
        if __import__("os").environ.get("WINDCROS_DEBUG"):
            print("on_tab_changed url=", tab.url, "title=", tab.title, flush=True)
        if tab is self._current_tab():
            self._sync_address(tab.url)
            self._update_toolbar_state()
            self.setWindowTitle(f"{tab.title} — Windcros" if tab.url != "windcros://newtab" else "Windcros")
        self._refresh_tab_bar()
        self._schedule_session_save()

    def _on_load_finished(self, ok: bool, tab: BrowserTab) -> None:
        if __import__("os").environ.get("WINDCROS_DEBUG"):
            print("loadFinished ok=", ok, "url=", tab.url, flush=True)
        self._update_toolbar_state()
        if tab is self._current_tab():
            self._update_star()
        if ok:
            was_error_page = id(tab) in self._showing_error
            self._showing_error.discard(id(tab))
            if not was_error_page and tab.url.startswith(("http://", "https://")):
                self.db.add_history(tab.url, tab.title)
                self._refresh_completer()
            if tab is self._current_tab():
                self._sync_address(tab.url)
        else:
            url = tab.url
            if url.startswith(("http://", "https://")) and id(tab) not in self._showing_error:
                self._showing_error.add(id(tab))
                tab.view.setHtml(error_html(url, self._resolved_theme), QUrl(url))
        self._schedule_session_save()

    def toggle_bookmark_current(self) -> None:
        tab = self._current_tab()
        if tab is None or not tab.url.startswith(("http://", "https://")):
            self._toast("Only web pages can be bookmarked")
            return
        added = self.db.toggle_bookmark(tab.url, tab.title)
        self._update_star()
        self.refresh_bookmarks_bar()
        self._toast("Bookmarked ✓" if added else "Bookmark removed")

    def refresh_bookmarks_bar(self) -> None:
        self._bookmarks_bar.setVisible(bool(self.settings.get("show_bookmarks_bar")))
        # clear old buttons (immediate delete avoids zombie widgets)
        while self._bm_buttons_layout.count():
            item = self._bm_buttons_layout.takeAt(0)
            if item.widget() is not None:
                w = item.widget()
                w.hide()
                w.setParent(None)
                sip.delete(w)
        for bm in self.db.bookmarks()[:24]:
            btn = QPushButton((bm.get("title") or bm["url"])[:34])
            btn.setObjectName("bookmarkBtn")
            btn.setToolTip(bm["url"])
            btn.clicked.connect(lambda _c=False, u=bm["url"]: self.navigate_current(u))
            self._bm_buttons_layout.addWidget(btn)
        self._bm_buttons_layout.addStretch(1)

    # -------------------------------------------------------------- bridge API
    def add_shortcut(self, name: str, url: str) -> None:
        name = name.strip()
        url = url.strip()
        if not name or not url:
            return
        shortcuts = list(self.settings.get("shortcuts", []))
        shortcuts.append({"name": name, "url": normalize_input(url, self.settings.search_template)})
        self.settings.set("shortcuts", shortcuts)

    def delete_history(self, entry_id: int) -> None:
        self.db.delete_history(entry_id)

    def clear_history(self) -> None:
        self.db.clear_history()
        self._refresh_completer()

    def delete_bookmark(self, bookmark_id: int) -> None:
        self.db.delete_bookmark(bookmark_id)
        self._update_star()
        self.refresh_bookmarks_bar()

    def set_search_engine(self, name: str) -> None:
        if name in ("google", "duckduckgo", "bing", "brave", "custom"):
            self.settings.set("search_engine", name)
            self._toast("Search engine updated")

    def set_custom_search_url(self, url: str) -> None:
        self.settings.set("custom_search_url", url.strip())
        self._toast("Custom search URL saved")

    def set_homepage(self, url: str) -> None:
        cleaned = normalize_input(url.strip(), self.settings.search_template) if url.strip() else "windcros://newtab"
        self.settings.set("homepage", cleaned)
        self._toast("Homepage updated")

    def browse_download_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Download folder", str(self.settings.download_dir))
        if path:
            self.settings.set("download_dir", path)
            self._toast("Download folder updated")

    def set_bool_setting(self, key: str, value: bool) -> None:
        self.settings.set(key, bool(value))
        if key == "show_bookmarks_bar":
            self.refresh_bookmarks_bar()
        elif key == "enable_javascript":
            for tab in self._tabs:
                from .profile import apply_page_settings
                apply_page_settings(tab.view.page(), self.settings)
            self._toast("JavaScript setting applied — reload the page")
        elif key in ("disable_gpu", "block_third_party_cookies"):
            self._toast("This setting applies after restart")

    def _clear_profile_site_data(self) -> None:
        for method_name in ("clearHttpCache", "clearAllVisitedLinks"):
            try:
                getattr(self.profile, method_name)()
            except Exception:
                pass
        try:
            cookie_store = self.profile.cookieStore()
            if cookie_store is not None:
                cookie_store.deleteAllCookies()
        except Exception:
            pass

    def clear_browsing_data_full(self) -> None:
        self.db.clear_all_browsing_data()
        self._clear_profile_site_data()
        self._refresh_completer()
        self._toast("Browsing data cleared")

    def copy_text(self, text: str) -> None:
        QApplication.clipboard().setText(text)

    def download_url(self, url: str) -> None:
        try:
            self.profile.download(QUrl(url))
        except Exception:
            self.add_tab(url)

    # -------------------------------------------------------------- find
    def open_find(self) -> None:
        self._find_bar.show()
        self._place_overlays()
        self._find_edit.selectAll()
        self._find_edit.setFocus()

    def _do_find(self, text: str) -> None:
        tab = self._current_tab()
        if tab is not None and text:
            tab.find_text(text)

    def _find_step(self, reverse: bool) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.find_text(self._find_edit.text(), reverse=reverse)

    def _close_find(self) -> None:
        self._find_bar.hide()
        tab = self._current_tab()
        if tab is not None:
            tab.view.findText("")
            tab.view.setFocus()

    def _on_find_result(self, result, tab: BrowserTab) -> None:
        if tab is self._current_tab() and self._find_bar.isVisible():
            try:
                self._find_count.setText(f"{result.activeMatch()} / {result.occurences()}")
            except Exception:
                self._find_count.setText("")

    # -------------------------------------------------------------- downloads tray
    def _toggle_download_tray(self) -> None:
        if self._download_tray.isVisible():
            self._download_tray.hide()
        else:
            self._rebuild_download_tray()
            self._download_tray.show()
            self._place_overlays()

    def _on_downloads_changed(self) -> None:
        count = self.downloads.active_count()
        self._downloads_btn.setIcon(icons.icon("download", "#1fb6ff" if count else "#cdd6f4", 19))
        self._downloads_btn.setToolTip(f"Downloads ({count} active)" if count else "Downloads (Ctrl+J)")
        if self._download_tray.isVisible():
            self._rebuild_download_tray()
        self._download_reload_timer.start(1200)

    def _maybe_reload_downloads_page(self) -> None:
        tab = self._current_tab()
        if tab is not None and tab.url == "windcros://downloads":
            tab.reload()

    def _rebuild_download_tray(self) -> None:
        # clear previous rows
        while self._tray_body.count():
            item = self._tray_body.takeAt(0)
            if item.widget():
                w = item.widget()
                w.hide()
                w.setParent(None)
                sip.delete(w)
        records = self.downloads.records()[:6]
        if not records:
            empty = QLabel("No downloads yet")
            empty.setObjectName("dimLabel")
            self._tray_body.addWidget(empty)
            return
        from PyQt6.QtWidgets import QProgressBar as _PB
        for rec in records:
            row = QWidget()
            layout = QVBoxLayout(row)
            layout.setContentsMargins(0, 4, 0, 4)
            total, received = rec.get("total_bytes") or -1, rec.get("received_bytes") or 0
            pct = int(received * 100 / total) if total > 0 else 0
            state = rec.get("state", "")
            title = QLabel(rec.get("filename") or rec.get("path") or "download")
            title.setStyleSheet("font-weight:600;")
            info = QLabel(f"{state} · {human_bytes(received)}" + (f" / {human_bytes(total)}" if total > 0 else ""))
            info.setObjectName("dimLabel")
            bar = _PB()
            bar.setRange(0, 100)
            bar.setValue(pct if state != "completed" else 100)
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            layout.addWidget(title)
            layout.addWidget(bar)
            layout.addWidget(info)
            buttons_row = QHBoxLayout()
            if state == "in_progress":
                b = QPushButton("Pause"); b.clicked.connect(lambda _c=False, i=rec["id"]: self.downloads.pause(i)); buttons_row.addWidget(b)
                b = QPushButton("Cancel"); b.clicked.connect(lambda _c=False, i=rec["id"]: self.downloads.cancel(i)); buttons_row.addWidget(b)
            elif state == "paused":
                b = QPushButton("Resume"); b.clicked.connect(lambda _c=False, i=rec["id"]: self.downloads.resume(i)); buttons_row.addWidget(b)
            if state == "completed":
                b = QPushButton("Open file"); b.clicked.connect(lambda _c=False, i=rec["id"]: self.downloads.open_file(i)); buttons_row.addWidget(b)
            b = QPushButton("Show in folder"); b.clicked.connect(lambda _c=False, i=rec["id"]: self.downloads.open_folder(i)); buttons_row.addWidget(b)
            buttons_row.addStretch()
            layout.addLayout(buttons_row)
            self._tray_body.addWidget(row)

    # -------------------------------------------------------------- menu / shortcuts
    def _open_main_menu(self) -> None:
        from PyQt6.QtWidgets import QMenu
        menu = QMenu(self)
        def add(icon_name, text, slot, shortcut=""):
            a = QAction(icons.icon(icon_name, "#cdd6f4", 16), text, menu)
            if shortcut:
                a.setShortcut(shortcut)
            a.triggered.connect(slot)
            menu.addAction(a)
            return a
        tab = self._current_tab()
        add("plus", "New tab", lambda: self.add_tab("windcros://newtab"), "Ctrl+T")
        add("external", "New window", self._new_window, "Ctrl+N")
        menu.addSeparator()
        add("bookmark", "Bookmarks", lambda: self.navigate_current("windcros://bookmarks"), "Ctrl+Shift+O")
        add("clock", "History", lambda: self.navigate_current("windcros://history"), "Ctrl+H")
        add("download", "Downloads", lambda: self.navigate_current("windcros://downloads"), "Ctrl+J")
        menu.addSeparator()
        add("find", "Find in page…", self.open_find, "Ctrl+F")
        add("zoom-in", "Zoom in", lambda: self._zoom_by(1.1), "Ctrl++")
        add("zoom-in", "Zoom out", lambda: self._zoom_by(1 / 1.1), "Ctrl+-")
        add("monitor", "Reset zoom", lambda: self._set_zoom(1.0), "Ctrl+0")
        menu.addSeparator()
        theme_menu = menu.addMenu(icons.icon("sun", "#cdd6f4", 16), "Theme")
        for mode, icon_name in (("dark", "moon"), ("light", "sun"), ("system", "monitor")):
            a = QAction(icons.icon(icon_name, "#cdd6f4", 16), mode.title(), theme_menu)
            a.triggered.connect(lambda _c=False, m=mode: self.apply_theme_mode(m))
            theme_menu.addAction(a)
        add("settings", "Settings", lambda: self.navigate_current("windcros://settings"), "Ctrl+,")
        add("trash", "Clear browsing data…", self._clear_data_dialog, "Ctrl+Shift+Delete")
        menu.addSeparator()
        add("zap", "Keyboard shortcuts", lambda: ShortcutsDialog(self).exec())
        add("info", f"About Windcros {__version__}", lambda: AboutDialog(self).exec())
        pos = self._menu_btn.mapToGlobal(self._menu_btn.rect().bottomLeft())
        menu.setMinimumWidth(260)
        menu.exec(QPoint(pos.x() - 200, pos.y() + 6))

    def _new_window(self) -> None:
        if self.services.new_window is not None:
            self.services.new_window("windcros://newtab")

    def _clear_data_dialog(self) -> None:
        dialog = ClearDataDialog(self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        opts = dialog.options
        if opts.get("history"):
            self.db.clear_history()
        if opts.get("downloads"):
            self.db.clear_downloads()
        if opts.get("cookies_cache"):
            self._clear_profile_site_data()
        self._refresh_completer()
        self._update_star()
        self._toast("Selected browsing data cleared")

    def _zoom_by(self, factor: float) -> None:
        tab = self._current_tab()
        if tab is not None:
            self._set_zoom(tab.zoom * factor)

    def _set_zoom(self, factor: float) -> None:
        tab = self._current_tab()
        if tab is not None:
            tab.set_zoom(factor)
            self._toast(f"Zoom {int(tab.zoom * 100)}%")

    def _build_shortcuts(self) -> None:
        def sc(keys, slot):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(slot)
            return shortcut
        sc("Ctrl+T", lambda: self.add_tab("windcros://newtab"))
        sc("Ctrl+W", lambda: self.close_tab(self._stack.currentIndex()))
        sc("Ctrl+Tab", lambda: self.switch_tab((self._stack.currentIndex() + 1) % self.tab_count() if self.tab_count() else 0))
        sc("Ctrl+Shift+Tab", lambda: self.switch_tab((self._stack.currentIndex() - 1) % self.tab_count() if self.tab_count() else 0))
        for i in range(1, 10):
            sc(f"Ctrl+{i}", lambda idx=i: self.switch_tab(min(idx - 1, self.tab_count() - 1)) if self.tab_count() else None)
        sc("Ctrl+L", self._focus_address)
        sc("Ctrl+F", self.open_find)
        sc("Ctrl+R", self.reload_current)
        sc("F5", self.reload_current)
        sc("Ctrl+D", self.toggle_bookmark_current)
        sc("Ctrl+H", lambda: self.navigate_current("windcros://history"))
        sc("Ctrl+J", lambda: self.navigate_current("windcros://downloads"))
        sc("Ctrl+N", self._new_window)
        sc("Ctrl+Shift+Delete", self._clear_data_dialog)
        sc("Ctrl+Plus", lambda: self._zoom_by(1.1))
        sc("Ctrl+Equal", lambda: self._zoom_by(1.1))
        sc("Ctrl+Minus", lambda: self._zoom_by(1 / 1.1))
        sc("Ctrl+0", lambda: self._set_zoom(1.0))
        sc("Alt+Left", lambda: self._current_tab() and self._current_tab().back())
        sc("Alt+Right", lambda: self._current_tab() and self._current_tab().forward())
        sc("Alt+Home", self.go_home)
        sc("Esc", self._escape_pressed)

    def _escape_pressed(self) -> None:
        if self._find_bar.isVisible():
            self._close_find()
        elif self._download_tray.isVisible():
            self._download_tray.hide()
        else:
            tab = self._current_tab()
            if tab is not None and tab.progress.value() < 100:
                tab.stop()

    def _focus_address(self) -> None:
        self._address.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._address.selectAll()

    # -------------------------------------------------------------- misc
    def _certificate_decision(self, error) -> bool:
        try:
            url = error.url().toString()
            host = domain_of(url) or url
            description = error.errorDescription() if hasattr(error, "errorDescription") else "Certificate error"
        except Exception:
            host, description = "this site", "Certificate error"
        return certificate_dialog(self, host, str(description))

    def _show_link(self, url: str, tab: BrowserTab) -> None:
        if tab is not self._current_tab() or not url:
            self._link_label.hide()
            return
        self._link_label.setText(url)
        self._link_label.adjustSize()
        self._place_overlays()

    def _toast(self, text: str) -> None:
        self._toast_label.setText(text)
        self._toast_label.adjustSize()
        self._toast_label.show()
        self._place_overlays()
        self._toast_timer.start(2200)

    def _place_overlays(self) -> None:
        if self._find_bar.isVisible():
            w = self._find_bar.sizeHint().width()
            self._find_bar.resize(max(w, 380), self._find_bar.sizeHint().height())
            x = (self.width() - self._find_bar.width()) // 2
            y = self.height() - self._find_bar.height() - 18
            self._find_bar.move(max(8, x), max(8, y))
            self._find_bar.raise_()
        if self._download_tray.isVisible():
            self._download_tray.adjustSize()
            x = self.width() - self._download_tray.width() - 12
            y = self._title_bar.height() + 44
            self._download_tray.move(max(8, x), y)
            self._download_tray.raise_()
        self._toast_label.move((self.width() - self._toast_label.width()) // 2,
                               self.height() - self._toast_label.height() - 64)
        self._toast_label.raise_()
        if self._link_label.text():
            self._link_label.show()
            self._link_label.move(12, self.height() - self._link_label.height() - 12)
            self._link_label.raise_()
        else:
            self._link_label.hide()

    def _schedule_session_save(self) -> None:
        self._session_timer.start(400)

    def _save_session(self) -> None:
        tabs = [t.url for t in self._tabs if t.url]
        self.settings.set("session", {"tabs": tabs, "active": self._stack.currentIndex()})

    def _restore_geometry(self) -> None:
        # Session only restores tabs (per Settings); window geometry per-launch default.
        pass

    def toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._apply_stylesheet()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_overlays()
        self._place_grips()

    def showEvent(self, event):
        super().showEvent(event)
        self._place_grips()
        self._place_overlays()

    def _place_grips(self) -> None:
        if getattr(self, "_grips", None) is None:
            return
        w, h, t = self.width(), self.height(), 8
        rects = {
            Qt.Edge.LeftEdge: (0, t, t, h - 2 * t),
            Qt.Edge.RightEdge: (w - t, t, t, h - 2 * t),
            Qt.Edge.TopEdge: (t, 0, w - 2 * t, t),
            Qt.Edge.BottomEdge: (t, h - t, w - 2 * t, t),
            Qt.Edge.LeftEdge | Qt.Edge.TopEdge: (0, 0, t, t),
            Qt.Edge.RightEdge | Qt.Edge.TopEdge: (w - t, 0, t, t),
            Qt.Edge.LeftEdge | Qt.Edge.BottomEdge: (0, h - t, t, t),
            Qt.Edge.RightEdge | Qt.Edge.BottomEdge: (w - t, h - t, t, t),
        }
        for grip in self._grips:
            x, y, gw, gh = rects.get(grip._edges, (0, 0, t, t))
            grip.setGeometry(x, y, gw, gh)
            grip.raise_()

    def closeEvent(self, event):
        self._save_session()
        super().closeEvent(event)


from PyQt6.QtCore import QPoint  # noqa: E402  (used by menu positioning)
