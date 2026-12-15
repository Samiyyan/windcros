"""Windcros main window: native OS frame, tab strip, toolbar, overlays.

The window uses the operating system's own title bar and window buttons
(rounded corners on Windows 11, Snap Layouts, accessibility, etc.).
Only the tab strip + toolbar below it are custom-drawn.
"""
from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import parse_qs, unquote_plus, urlparse

from PyQt6 import sip
from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QColor, QIcon, QKeySequence, QPixmap
from PyQt6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QListWidget,
                             QLineEdit, QMainWindow, QMessageBox, QPushButton, QStackedWidget,
                             QVBoxLayout, QWidget)

from . import __version__, icons, updater
from .search_suggestions import SuggestionProvider
from .update_checker import UpdateChecker
from .dialogs import (AboutDialog, ClearDataDialog, PermissionDialog, ShortcutsDialog,
                      certificate_dialog, confirm)
from .pages import WALLPAPERS, error_html
from .paths import assets_dir
from .browser_view import BrowserView
from .profile import apply_page_settings
from .tab import BrowserTab
from .tabbar import TabBar
from .theme import PALETTES, resolve_theme, stylesheet
from .url_utils import domain_of, favicon_url, human_bytes, is_internal, normalize_input


def _enum_bits(value) -> int:
    try:
        return int(value)
    except TypeError:
        return int(value.value)


_SHIFT_BIT = _enum_bits(Qt.KeyboardModifier.ShiftModifier)
_PLUS_KEY = _enum_bits(Qt.Key.Key_Plus)
_EQUAL_KEY = _enum_bits(Qt.Key.Key_Equal)


def _norm_shortcut_code(packed: int) -> int:
    base = packed & 0x01FFFFFF
    mods = packed & ~0x01FFFFFF & ~_SHIFT_BIT
    if base in (_PLUS_KEY, _EQUAL_KEY):
        base = _EQUAL_KEY
    return base | mods


def _sequence_code(text: str) -> int:
    _CTRL = Qt.KeyboardModifier.ControlModifier
    special = {
        "Ctrl+Plus": (Qt.Key.Key_Plus, _CTRL),
        "Ctrl+Equal": (Qt.Key.Key_Equal, _CTRL),
        "Ctrl+Minus": (Qt.Key.Key_Minus, _CTRL),
    }
    if text in special:
        key, mods = special[text]
        return _norm_shortcut_code(_enum_bits(key) | _enum_bits(mods))
    combo = QKeySequence(text)[0]
    try:
        packed = int(combo.toCombined())
    except Exception:
        packed = _enum_bits(combo.key()) | _enum_bits(combo.keyboardModifiers())
    return _norm_shortcut_code(packed)


_ESC_CODE = _sequence_code("Esc")

_FEATURE_LABELS = {
    "geolocation": "location",
    "mediaaudiocapture": "microphone",
    "mediavideocapture": "camera",
    "mediaaudiovideocapture": "camera and microphone",
    "notifications": "notifications",
    "clipboardread": "clipboard read access",
    "clipboardwrite": "clipboard write access",
    "midisysex": "MIDI devices",
    "pointerlock": "pointer lock",
    "displaycapture": "screen sharing",
}


def _feature_label(key: str) -> str:
    return _FEATURE_LABELS.get(key, key or "a device feature")


def system_is_dark() -> bool:
    palette = QApplication.palette()
    color = palette.color(QApplication.colorRole().Window) if hasattr(QApplication, "colorRole") else palette.window().color()
    return color.lightness() < 128


STORAGE_HOOK_SCRIPT = """
(function () {
  try {
    if (window.__windcrosHooked) return true;
    window.__windcrosHooked = true;
    window.__windcrosStorageEvents = [];
    function wrap(store, label) {
      try {
        var orig = store.setItem;
        store.setItem = function (k, v) {
          // Metadata only (key + length): copying full values into the
          // poll queue made chatty/heavy pages allocate heavily and
          // shipped big arrays over runJavaScript every 10s.
          try {
            var q = window.__windcrosStorageEvents;
            q.push({op: 'setItem', store: label, key: String(k), size: String(v).length});
            if (q.length > 50) q.splice(0, q.length - 50);
          } catch (e) {}
          return orig.call(store, k, v);
        };
      } catch (e) {}
    }
    wrap(window.localStorage, 'local storage');
    try { wrap(window.sessionStorage, 'session storage'); } catch (e) {}
    return true;
  } catch (e) { return false; }
})()
"""

STORAGE_POLL_SCRIPT = """
(function () {
  var e = window.__windcrosStorageEvents || [];
  window.__windcrosStorageEvents = [];
  return e;
})()
"""


class MainWindow(QMainWindow):
    def __init__(self, services, initial_urls=None, parent=None):
        super().__init__(parent)
        self.services = services
        self.db = services.db
        self.settings = services.settings
        self.profile = services.profile
        self.downloads = services.download_manager
        self.bridge = services.make_bridge(self)
        self.downloads.ask_callback = self._ask_download_location
        self._storage_events: list[dict] = []
        self._storage_last_origin = ""
        self._hooked_tab_ids: set[int] = set()
        self._storage_last_shown: dict[str, float] = {} 
        self._resolved_theme = services.resolved_theme()
        self._tracked_icon_buttons: list[tuple] = []
        self._updating_address = False
        self._address_editing = False
        self._showing_error: set[int] = set()
        self._popup_windows: set = set()
        self._completer_dirty = True
        self._bookmarked_urls: set | None = None
        self._overlay_scheduled = False
        self._address_suggester = SuggestionProvider(self)
        self._address_suggester.suggestions_ready.connect(self._on_address_suggestions)
        self._newtab_suggester = SuggestionProvider(self)
        self._newtab_suggester.suggestions_ready.connect(self._on_newtab_suggestions)
        self._suggest_seq = 0
        self._suggest_query = ""
        self._newtab_suggest_seq = 0
        self._newtab_suggest_query = ""
        self._suggest_debounce = QTimer(self)
        self._suggest_debounce.setSingleShot(True)
        self._suggest_debounce.setInterval(180)
        self._suggest_debounce.timeout.connect(self._fetch_address_suggestions)
        self._suggest_entries: list[str] = []
        self._load_watchdogs: dict[int, QTimer] = {}
        self._db_error_seen = ""
        self._settings_error_seen = ""
        _handler = getattr(services, "handler", None)
        if _handler is not None and hasattr(_handler, "search_ready"):
            _handler.search_ready.connect(self._on_search_results_ready)
        self._session_timer = QTimer(self)
        self._session_timer.setSingleShot(True)
        self._session_timer.timeout.connect(self._save_session)
        self._download_reload_timer = QTimer(self)
        self._download_reload_timer.setSingleShot(True)
        self._download_reload_timer.timeout.connect(self._maybe_reload_downloads_page)
        self._storage_timer = QTimer(self)
        self._storage_timer.setInterval(10000)
        self._storage_timer.timeout.connect(self._poll_storage_events)
        self._discord_timer = QTimer(self)
        self._discord_timer.setSingleShot(True)
        self._discord_timer.setInterval(700)
        self._discord_timer.timeout.connect(self._do_discord_update)
        self._updater = UpdateChecker(self)
        self._updater.update_available.connect(self._on_update_available)
        self._updater.check_failed.connect(self._on_update_check_failed)
        self._updater.download_progress.connect(self._on_update_progress)
        self._updater.download_finished.connect(self._on_update_downloaded)
        self._updater.download_failed.connect(self._on_update_download_failed)
        self._pending_release: dict | None = None
        self._update_dialog = None
        self._manual_update_check = False
        self._storage_timer.start()

        self.setWindowTitle("Windcros")
        self.setWindowFlags(Qt.WindowType.Window)
        self.resize(1280, 800)
        self.setMinimumSize(720, 480)
        logo = assets_dir() / "icon-256.png"
        if logo.exists():
            self.setWindowIcon(QIcon(str(logo)))

        self._build_ui()
        self._build_shortcuts()
        self._apply_stylesheet()
        self.downloads.changed.connect(self._on_downloads_changed)
        self.downloads.started.connect(
            lambda name: self._toast(f"Downloading {name}", "windcros://downloads"))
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
            if self.settings.get("startup_mode") == "newtab":
                self.add_tab("windcros://newtab", activate=True)
            else:
                self.add_tab(self.settings.get("homepage") or "windcros://newtab", activate=True)
        self.refresh_bookmarks_bar()
        self._restore_geometry()
        if not self.settings.get("discord_decided", False):
            QTimer.singleShot(700, self._maybe_prompt_discord)
        if self.settings.get("auto_check_updates", True) and (self.settings.get("update_repo") or "").strip():
            QTimer.singleShot(3000, lambda: self.check_for_updates(manual=False))

    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("chrome")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._title_bar = QWidget(central)
        self._title_bar.setObjectName("titleBar")
        title_layout = QHBoxLayout(self._title_bar)
        title_layout.setContentsMargins(6, 1, 8, 1)
        title_layout.setSpacing(6)
        self.tab_bar = TabBar(self._title_bar)
        self.tab_bar.tab_selected.connect(lambda i: self.switch_tab(i))
        self.tab_bar.tab_closed.connect(lambda i: self.close_tab(i))
        self.tab_bar.new_tab_requested.connect(lambda: self.add_tab("windcros://newtab"))
        self.tab_bar.tab_context.connect(self._tab_context_menu)
        self.tab_bar.tabs_reordered.connect(self._reorder_tab)
        title_layout.addWidget(self.tab_bar, 1)

        root.addWidget(self._title_bar)

        toolbar = QWidget(central)
        toolbar.setObjectName("toolbar")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(8, 5, 8, 5)
        tb.setSpacing(2)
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
        self._address.focusInEvent = self._address_focus_in
        self._address.installEventFilter(self)
        self._lock_action = QAction(icons.icon("search", "#9aa3c7", 16), "Site information", self._address)
        self._lock_action.triggered.connect(self._show_site_info)
        self._address.addAction(self._lock_action, QLineEdit.ActionPosition.LeadingPosition)
        self._star_action = QAction(icons.icon("star", "#9aa3c7", 16), "Bookmark this page (Ctrl+D)", self._address)
        self._star_action.triggered.connect(self.toggle_bookmark_current)
        self._address.addAction(self._star_action, QLineEdit.ActionPosition.TrailingPosition)
        self._address.textChanged.connect(self._on_address_text_changed)
        self._suggest_popup = QListWidget(central)
        self._suggest_popup.setObjectName("suggestPopup")
        self._suggest_popup.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._suggest_popup.hide()
        self._suggest_popup.itemClicked.connect(
            lambda item: self._pick_suggestion(item.text()))
        self._address.setMaximumWidth(780)
        self._address.setMinimumWidth(280)
        tb.addStretch(1)
        tb.addWidget(self._address, 3)
        tb.addStretch(1)

        self._downloads_btn = self._icon_button("download", "Downloads (Ctrl+J)", self._toggle_download_tray)
        self._profile_btn = self._icon_button("globe", "Profile & data", lambda: self.navigate_current("windcros://settings"))
        self._profile_btn.setObjectName("profileBtn")
        self._menu_btn = self._icon_button("menu", "Menu", self._open_main_menu)
        tb.addWidget(self._downloads_btn)
        tb.addWidget(self._profile_btn)
        tb.addWidget(self._menu_btn)
        root.addWidget(toolbar)

        self._bookmarks_bar = QWidget(central)
        self._bookmarks_bar.setObjectName("bookmarkBar")
        self._bookmarks_bar.setVisible(bool(self.settings.get("show_bookmarks_bar")))
        bm_layout = QHBoxLayout(self._bookmarks_bar)
        bm_layout.setContentsMargins(12, 4, 12, 4)
        bm_layout.setSpacing(2)
        self._bm_buttons_layout = bm_layout
        root.addWidget(self._bookmarks_bar)

        self._stack = QStackedWidget(central)
        root.addWidget(self._stack, 1)

        self._find_bar = self._build_find_bar(central)
        self._download_tray = self._build_download_tray(central)
        self._storage_toast = self._build_storage_toast(central)
        self._update_toast = self._build_update_toast(central)
        self._toast_label = QLabel(central)
        self._toast_label.setObjectName("toastLabel")
        self._toast_label.hide()
        self._toast_label.setWordWrap(True)
        self._link_label = QLabel(central)
        self._link_label.setObjectName("toastLabel")
        self._link_label.hide()
        self._link_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._toast_label.hide)
        for _w in (self._toast_label, self._storage_toast, self._storage_toast_text,
                   self._update_toast, self._update_toast_text):
            _w.installEventFilter(self)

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
            btn.setIcon(icons.icon(name, self.chrome_icon_color(), 16))
            setattr(self, f"_find_{'prev' if name == 'back' else 'next'}_btn", btn)
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            layout.addWidget(btn)
        close_btn = QPushButton(bar)
        close_btn.setObjectName("iconBtn")
        close_btn.setIcon(icons.icon("close", self.chrome_icon_color(), 16))
        self._find_close_btn = close_btn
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

    def chrome_icon_color(self) -> str:
        """Icon colour that stays visible on both dark and light chrome."""
        return "#dbe4ff" if self._resolved_theme == "dark" else "#3b4763"

    def _icon_button(self, icon_name, tip, slot):
        btn = QPushButton()
        btn.setObjectName("iconBtn")
        btn.setIcon(icons.icon(icon_name, self.chrome_icon_color(), 17))
        self._tracked_icon_buttons.append((btn, icon_name))
        btn.setToolTip(tip)
        btn.setFixedSize(32, 32)
        btn.clicked.connect(slot)
        return btn

    def eventFilter(self, obj, event) -> bool:
        from PyQt6.QtCore import QEvent as _QEvent
        if event.type() == _QEvent.Type.ShortcutOverride and self.isActiveWindow():
            try:
                mod_bits = int(event.modifiers())
            except TypeError:
                mod_bits = int(event.modifiers().value)
            code = _norm_shortcut_code(_enum_bits(event.key()) | mod_bits)
            if self._suggest_popup.isVisible() and self._address.hasFocus() \
                    and code == _ESC_CODE:
                return False
            for wanted_code, slot in getattr(self, "_shortcut_map", []):
                if code == wanted_code:
                    slot()
                    event.accept()
                    return True
        if event.type() == _QEvent.Type.MouseButtonRelease:
            if obj is getattr(self, "_toast_label", None) and getattr(self, "_toast_url", ""):
                url = self._toast_url
                self._toast_url = ""
                self._toast_label.hide()
                self.navigate_current(url)
                return True
            if obj in (getattr(self, "_storage_toast", None),
                       getattr(self, "_storage_toast_text", None)):
                self._open_storage_origin()
                return True
            if obj in (getattr(self, "_update_toast", None),
                       getattr(self, "_update_toast_text", None)):
                self._open_update_dialog()
                return True
        if obj is self._address:
            from PyQt6.QtCore import QEvent
            if event.type() == QEvent.Type.KeyPress:
                key = event.key()
                popup = self._suggest_popup
                if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self._suggest_entries:
                    if not popup.isVisible():
                        self._show_suggest_popup()
                    row = popup.currentRow()
                    last = len(self._suggest_entries) - 1
                    if key == Qt.Key.Key_Down:
                        row = 0 if row < 0 else min(last, row + 1)
                    else:
                        row = last if row < 0 else max(0, row - 1)
                    popup.setCurrentRow(row)
                    return True
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
                    if popup.isVisible() and popup.currentRow() >= 0:
                        self._pick_suggestion(self._suggest_entries[popup.currentRow()])
                        return True
                if key == Qt.Key.Key_Escape and popup.isVisible():
                    popup.hide()
                    return True
            if event.type() == QEvent.Type.FocusIn and not self._updating_address:
                self._address.selectAll()
                self._refresh_completer()
            if event.type() == QEvent.Type.FocusOut and not self._address.hasFocus():
                self._address_editing = False
                self._hide_suggest_popup()
                tab = self._current_tab()
                if tab is not None:
                    QTimer.singleShot(0, lambda: self._sync_address(tab.url))
        return super().eventFilter(obj, event)

    def _address_focus_in(self, event):
        super().focusInEvent(event)

    def _apply_stylesheet(self) -> None:
        self._resolved_theme = self.services.resolved_theme()
        self.setStyleSheet(stylesheet(self._resolved_theme))
        self.tab_bar.set_new_button_icon(self.chrome_icon_color())
        for btn, icon_name in self._tracked_icon_buttons:
            try:
                btn.setIcon(icons.icon(icon_name, self.chrome_icon_color(), 17))
            except RuntimeError:
                pass
        for attr in ("_find_prev_btn", "_find_next_btn", "_find_close_btn"):
            btn = getattr(self, attr, None)
            if btn is not None:
                btn.setIcon(icons.icon(attr.replace("_find_", "").replace("_btn", ""),
                                       self.chrome_icon_color(), 16))
        self._refresh_tab_bar()
        self._bookmarks_bar.setVisible(bool(self.settings.get("show_bookmarks_bar")))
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
        if name not in WALLPAPERS:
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

    @property
    def _tabs(self) -> list[BrowserTab]:
        return [self._stack.widget(i) for i in range(self._stack.count())]

    def tab_count(self) -> int:
        return self._stack.count()

    def _current_tab(self) -> BrowserTab | None:
        widget = self._stack.currentWidget()
        return widget if isinstance(widget, BrowserTab) else None

    def add_tab(self, url: str = "windcros://newtab", activate: bool = True) -> BrowserTab:
        tab = BrowserTab(self.profile, self.settings, self.bridge, self._stack,
                         internal_html_factory=self.services.handler.render_page)
        tab.view._owner = self
        tab.view.browser_page.popup_handler = lambda wt, _tab=tab: self._popup_page(wt)

        def _intercept_nav(url_str, _tab=tab):
            import time
            from urllib.parse import urlparse
            if urlparse(url_str).hostname == "bridge":
                self._handle_bridge_action(url_str, _tab)
                return
            last_url, last_ts = _tab._last_internal_load
            if url_str == last_url and time.time() - last_ts < 1.0:
                return
            QTimer.singleShot(0, lambda u=url_str, _t=_tab: _t.load(u))

        tab.view.browser_page.navigation_interceptor = _intercept_nav
        tab.view.browser_page.certificate_decision = self._certificate_decision
        tab.view.browser_page.permission_decision = self._decide_permission
        tab.view.open_in_new_tab_requested.connect(lambda u: self.add_tab(normalize_input(u, self.settings.search_template) if not u.startswith("view-source:") else u))
        tab.view.page().linkHovered.connect(lambda u: self._show_link(u, tab))
        tab.view.page().findTextFinished.connect(
            lambda result, _tab=tab: self._on_find_result(result, _tab))
        tab.title_changed.connect(lambda _tab=tab: self._on_tab_changed(_tab))
        tab.url_changed.connect(lambda _u, _tab=tab: self._on_tab_changed(_tab))
        tab.icon_changed.connect(lambda _tab=tab: self._refresh_tab_bar())
        tab.load_started.connect(self._update_toolbar_state)
        tab.load_started.connect(lambda _tab=tab: self._arm_load_watchdog(_tab))
        tab.view.loadFinished.connect(lambda ok, _tab=tab: self._on_load_finished(ok, _tab))
        try:
            tab.set_zoom(float(self.settings.get("default_zoom", 100)) / 100.0)
        except (TypeError, ValueError):
            pass
        self._stack.addWidget(tab)
        tab.load(url)
        self._refresh_tab_bar()
        if activate:
            self.switch_tab(self._stack.indexOf(tab))
            if is_internal(url) and "newtab" in url:
                self._address.setFocus(Qt.FocusReason.OtherFocusReason)
        self._schedule_session_save()
        return tab

    def _popup_page(self, window_type=None):
        """createWindow() target.

        Real popup windows (window.open with features, type
        WebBrowserWindow) get a true top-level popup window (register
        §K6); tab-type popups (target=_blank links) open as tabs, which
        is what users expect from those.
        """
        from PyQt6.QtWebEngineCore import QWebEnginePage
        if window_type == QWebEnginePage.WebWindowType.WebBrowserWindow:
            return self._open_popup_window()
        tab = self.add_tab("windcros://newtab", activate=True)
        return tab.view.page()

    def _open_popup_window(self):
        from PyQt6.QtWidgets import QVBoxLayout as _VLayout
        container = QWidget(self)
        container.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        container.setWindowTitle("Windcros")
        container.resize(960, 680)
        layout = _VLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        view = BrowserView(self.profile, container)
        apply_page_settings(view.page(), self.settings)
        view._owner = self
        layout.addWidget(view)
        self._wire_popup_view(view, container)
        self._popup_windows.add(container)
        container.destroyed.connect(
            lambda *_a, c=container: self._popup_windows.discard(c))
        container.show()
        container.activateWindow()
        view.setFocus()
        return view.page()

    def _wire_popup_view(self, view, container) -> None:
        """Give a standalone popup view the same page behaviour as tabs
        (internal-page setHtml delivery, bridge actions, cert dialog,
        recursive popups, window.close())."""
        state = {"last": ("", 0.0)}

        def _load(url_str):
            if is_internal(url_str):
                html = self.services.handler.render_page(url_str)
                if html is not None:
                    import time
                    state["last"] = (url_str, time.time())
                    view.setHtml(html, QUrl(url_str))
                    return
            view.setUrl(QUrl(url_str))

        def _intercept(url_str):
            import time
            from urllib.parse import urlparse
            if urlparse(url_str).hostname == "bridge":
                self._handle_bridge_action(url_str, None)
                return
            last_url, last_ts = state["last"]
            if url_str == last_url and time.time() - last_ts < 1.0:
                return
            QTimer.singleShot(0, lambda u=url_str: _load(u))

        page = view.browser_page
        page.navigation_interceptor = _intercept
        page.certificate_decision = self._certificate_decision
        page.permission_decision = self._decide_permission
        page.popup_handler = lambda wt: self._popup_page(wt)
        page.windowCloseRequested.connect(container.close)
        view.open_in_new_tab_requested.connect(
            lambda u: self.add_tab(normalize_input(u, self.settings.search_template)
                                   if not u.startswith("view-source:") else u))

    def switch_tab(self, index: int) -> None:
        if 0 <= index < self._stack.count():
            self._stack.setCurrentIndex(index)
            self._address_editing = False
            self._hide_suggest_popup()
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
        for t in tabs:
            self._stack.removeWidget(t)
        for t in tabs:
            self._stack.addWidget(t)
        if current is not None:
            self._stack.setCurrentWidget(current)
        self._refresh_tab_bar()
        self._schedule_session_save()

    def _refresh_tab_bar(self) -> None:
        current = self._stack.currentIndex()
        sig = []
        for i, tab in enumerate(self._tabs):
            try:
                key = tab.icon.cacheKey() if not tab.icon.isNull() else 0
            except Exception:
                key = 0
            sig.append((tab.title, i == current, key))
        sig_t = tuple(sig)
        if getattr(self, "_tabbar_sig", None) == sig_t:
            return
        self._tabbar_sig = sig_t
        if __import__("os").environ.get("WINDCROS_DEBUG"):
            print("refresh tab bar, tabs:", self.tab_count(), flush=True)
        data = [(t.title, t.icon) for t in self._tabs]
        self.tab_bar.update_tabs(data, current)

    def _tab_context_menu(self, index: int, pos) -> None:
        from PyQt6.QtWidgets import QMenu
        if not (0 <= index < self._stack.count()):
            return
        self.switch_tab(index)
        tab = self._current_tab()
        menu = QMenu(self)
        menu.addAction("New tab", lambda: self.add_tab("windcros://newtab"))
        if tab is not None:
            menu.addAction(icons.icon("copy", self.chrome_icon_color(), 16), "Duplicate tab", lambda: self.add_tab(tab.url))
            menu.addAction(icons.icon("reload", self.chrome_icon_color(), 16), "Reload tab", tab.reload)
        menu.addSeparator()
        if tab is not None:
            menu.addAction(icons.icon("bookmark", self.chrome_icon_color(), 16), "Bookmark this tab", self.toggle_bookmark_current)
        menu.addAction(icons.icon("close", self.chrome_icon_color(), 16), "Close tab", lambda: self.close_tab(index))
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

    def navigate_current(self, url: str) -> None:
        tab = self._current_tab()
        if tab is None:
            self.add_tab(normalize_input(url, self.settings.search_template))
            return
        tab.load(normalize_input(url, self.settings.search_template))

    def submit_search(self, query: str) -> None:
        self.navigate_current(query)

    def _address_submitted(self) -> None:
        self._address_editing = False
        text = self._address.text()
        self._hide_suggest_popup()
        self.navigate_current(text)
        self._address.clearFocus()

    def _pick_suggestion(self, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        self._address_editing = False
        self._hide_suggest_popup()
        self.navigate_current(text)
        self._address.clearFocus()

    def _hide_suggest_popup(self) -> None:
        popup = getattr(self, "_suggest_popup", None)
        if popup is not None:
            popup.hide()

    def _show_suggest_popup(self) -> None:
        popup = self._suggest_popup
        central = self.centralWidget()
        if central is None or not self._suggest_entries:
            popup.hide()
            return
        pos = self._address.mapTo(central, QPoint(0, self._address.height() + 2))
        popup.move(pos)
        popup.setFixedWidth(self._address.width())
        popup.setFixedHeight(min(340, len(self._suggest_entries) * 30 + 12))
        popup.show()
        popup.raise_()

    def _populate_suggest_popup(self) -> None:
        popup = self._suggest_popup
        current = popup.currentRow()
        popup.clear()
        for entry in self._suggest_entries:
            popup.addItem(entry)
        if 0 <= current < len(self._suggest_entries):
            popup.setCurrentRow(current)
        if (self._suggest_entries and self._address_editing and self._address.hasFocus()
                and self._address.text().strip() and not self._updating_address):
            self._show_suggest_popup()
        else:
            popup.hide()

    def _instant_matches(self, query: str) -> list[str]:
        """History + bookmark matches from the local DB (no network)."""
        q = (query or "").strip()
        if not q:
            return []
        entries = [r["url"] for r in self.db.history(limit=6, query=q)]
        low = q.lower()
        for b in self.db.bookmarks():
            if low in b["url"].lower() or low in (b.get("title") or "").lower():
                entries.append(b["url"])
            if len(entries) >= 10:
                break
        return entries

    _SEARCH_URL_MARKERS = ("google.com/search", "bing.com/search", "&sei=",
                           "duckduckgo.com/?q=", "search.brave.com/search")

    def _set_completer_entries(self, entries: list[str]) -> None:
        deduped = list(dict.fromkeys(
            e for e in entries
            if e and not any(m in e for m in self._SEARCH_URL_MARKERS)))[:12]
        if deduped != self._suggest_entries:
            self._suggest_entries = deduped
            self._populate_suggest_popup()
        self._completer_dirty = False

    def _on_address_text_changed(self, _text: str) -> None:
        if self._updating_address:
            return
        self._address_editing = True
        q = self._address.text().strip()
        self._suggest_seq += 1
        self._suggest_debounce.stop()
        if not q:
            self._set_completer_entries([])
            return
        self._set_completer_entries(self._instant_matches(q))
        if self.settings.get("search_suggestions", True):
            self._suggest_debounce.start()

    def _fetch_address_suggestions(self) -> None:
        q = self._address.text().strip()
        if not q or not self.settings.get("search_suggestions", True):
            return
        self._suggest_seq += 1
        self._suggest_query = q
        self._address_suggester.fetch(self._suggest_seq, q)

    def _on_address_suggestions(self, seq: int, suggestions: list) -> None:
        if seq != self._suggest_seq:
            return
        if self._address.text().strip() != self._suggest_query:
            return
        entries = self._instant_matches(self._suggest_query)
        entries += [str(s) for s in suggestions]
        self._set_completer_entries(entries)

    def _on_search_results_ready(self, _engine: str, query: str) -> None:
        """A background windcros://search fetch finished: reload any of
        this window's tabs showing that search (loading -> results)."""
        for tab in self._tabs:
            url = tab.url
            if url.startswith("windcros://search"):
                shown = parse_qs(urlparse(url).query).get("q", [""])[0]
                if shown.strip().lower() == (query or "").strip().lower():
                    tab.reload()

    def request_search_suggestions(self, query: str) -> None:
        """Bridge slot target: fetch Google suggestions for the new-tab
        search box and render them via runJavaScript into Windcros's
        own dropdown (history matches first, then Google)."""
        q = (query or "").strip()
        if not q or not self.settings.get("search_suggestions", True):
            return
        self._newtab_suggest_seq += 1
        self._newtab_suggest_query = q
        self._newtab_suggester.fetch(self._newtab_suggest_seq, q)

    def _on_newtab_suggestions(self, seq: int, suggestions: list) -> None:
        if seq != self._newtab_suggest_seq:
            return
        tab = self._current_tab()
        if tab is None or not (tab.url == "windcros://newtab" or tab.url.rstrip("/").endswith("newtab")):
            return
        items: list[dict] = []
        for r in self.db.history(limit=4, query=self._newtab_suggest_query):
            items.append({"label": (r.get("title") or r["url"])[:120],
                          "target": r["url"], "kind": "History"})
        for s in suggestions:
            items.append({"label": str(s)[:150], "target": "", "kind": "Google"})
        import json
        payload = json.dumps(items[:10], ensure_ascii=False)
        try:
            tab.view.page().runJavaScript(
                f"window.windcrosShowSuggestions({payload})", lambda _r: None)
        except Exception:
            pass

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
        try:
            editing = self._address_editing and self._address.hasFocus()
            if is_internal(url) and url.rstrip("/").endswith("newtab"):
                display = ""
                self._lock_action.setIcon(icons.icon("search", "#9aa3c7", 16))
            elif is_internal(url):
                display = url
                if url.startswith("windcros://search?"):
                    from urllib.parse import parse_qs, unquote_plus
                    display = unquote_plus(parse_qs(urlparse(url).query).get("q", [""])[0])
                self._lock_action.setIcon(icons.icon("search", "#9aa3c7", 16))
            else:
                display = url
                self._lock_action.setIcon(icons.icon("lock", "#2ee59d", 16))
            if not editing:
                self._address.setText(display)
            self._update_star()
        finally:
            self._updating_address = False

    def _is_bookmarked(self, url: str) -> bool:
        if self._bookmarked_urls is None:
            self._bookmarked_urls = {b["url"] for b in self.db.bookmarks()}
        return url in self._bookmarked_urls

    def _update_star(self) -> None:
        tab = self._current_tab()
        bookmarked = tab is not None and self._is_bookmarked(tab.url)
        self._star_action.setIcon(icons.icon("star", "#ffd60a" if bookmarked else "#9aa3c7", 16, filled=bookmarked))

    def _update_toolbar_state(self) -> None:
        if __import__("os").environ.get("WINDCROS_DEBUG"):
            print("update_toolbar_state", flush=True)
        tab = self._current_tab()
        has = tab is not None
        self._back_btn.setEnabled(has and tab.can_go_back())
        self._fwd_btn.setEnabled(has and tab.can_go_forward())
        loading = has and tab.progress.value() < 100
        self._reload_btn.setIcon(icons.icon("close" if loading else "reload", self.chrome_icon_color(), 17))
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
        bookmarked = "Bookmarked ✓" if self._is_bookmarked(url) else "Not bookmarked yet (Ctrl+D)"
        QMessageBox.information(self, "Site information",
                                f"{url}\n\nDomain: {domain_of(url) or '—'}\n{secure}\n{bookmarked}")

    def _refresh_completer(self) -> None:
        if not self._completer_dirty:
            return
        q = self._address.text().strip()
        if q:
            self._set_completer_entries(self._instant_matches(q))
            return
        entries = [r["url"] for r in self.db.history(limit=300)]
        entries += [b["url"] for b in self.db.bookmarks()]
        self._set_completer_entries(entries)

    def _on_tab_changed(self, tab: BrowserTab) -> None:
        if __import__("os").environ.get("WINDCROS_DEBUG"):
            print("on_tab_changed url=", tab.url, "title=", tab.title, flush=True)
        if tab is self._current_tab():
            self._sync_address(tab.url)
            self._update_toolbar_state()
            self.setWindowTitle(f"{tab.title} — Windcros" if tab.url != "windcros://newtab" else "Windcros")
        self._refresh_tab_bar()
        self._schedule_session_save()
        self._schedule_discord_update()

    def _arm_load_watchdog(self, tab: BrowserTab, timeout_ms: int = 40000) -> None:
        self._cancel_load_watchdog(tab)
        timer = QTimer(tab)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda _tab=tab: self._load_watchdog_timeout(_tab))
        timer.start(timeout_ms)
        self._load_watchdogs[id(tab)] = timer

    def _cancel_load_watchdog(self, tab: BrowserTab) -> None:
        timer = self._load_watchdogs.pop(id(tab), None)
        if timer is not None:
            timer.stop()

    def _load_watchdog_timeout(self, tab: BrowserTab) -> None:
        self._load_watchdogs.pop(id(tab), None)
        try:
            if id(tab) not in {id(t) for t in self._tabs} or not tab.is_loading():
                return
            url = tab.url
        except RuntimeError:
            return
        if url.startswith(("http://", "https://", "file://")):
            tab.stop()
            self._show_error_page(tab, url)

    def _show_error_page(self, tab: BrowserTab, url: str) -> None:
        if id(tab) in self._showing_error:
            return
        self._showing_error.add(id(tab))
        try:
            tab.view.setHtml(error_html(url, self._resolved_theme), QUrl(url))
        except RuntimeError:
            return
        QTimer.singleShot(700, lambda _t=tab, _u=url: self._verify_error_page(_t, _u, 0))

    def _verify_error_page(self, tab: BrowserTab, url: str, attempt: int) -> None:
        try:
            if id(tab) not in self._showing_error or tab.url != url:
                return
            if tab.title == "Page failed to load":
                return
        except RuntimeError:
            return
        if attempt < 1:
            try:
                tab.view.setHtml(error_html(url, self._resolved_theme), QUrl(url))
            except RuntimeError:
                return
            QTimer.singleShot(700, lambda _t=tab, _u=url: self._verify_error_page(_t, _u, attempt + 1))
        else:
            self._toast(f"Couldn't load {domain_of(url) or url} — storage may be full. "
                        "Free some disk space, then reload.")

    def _check_storage_errors(self) -> None:
        err = getattr(self.db, "last_error", "") or ""
        if err and err != self._db_error_seen:
            self._db_error_seen = err
            self._toast("Couldn't save browsing data — storage may be full")
        elif not err:
            self._db_error_seen = ""

    def _on_load_finished(self, ok: bool, tab: BrowserTab) -> None:
        if __import__("os").environ.get("WINDCROS_DEBUG"):
            print("loadFinished ok=", ok, "url=", tab.url, flush=True)
        self._cancel_load_watchdog(tab)
        self._update_toolbar_state()
        if tab is self._current_tab():
            self._update_star()
        if ok:
            was_error_page = id(tab) in self._showing_error
            self._showing_error.discard(id(tab))
            if not was_error_page and tab.url.startswith(("http://", "https://")):
                self.db.add_history(tab.url, tab.title)
                self._check_storage_errors()
                if not self.settings.get("storage_notifications", True):
                    pass
                else:
                    self._hooked_tab_ids.add(id(tab))
                    try:
                        tab.view.page().runJavaScript(STORAGE_HOOK_SCRIPT, lambda _r: None)
                    except Exception:
                        pass
                self._completer_dirty = True
            if tab is self._current_tab():
                self._sync_address(tab.url)
        else:
            url = tab.url
            if url.startswith(("http://", "https://", "file://")):
                self._show_error_page(tab, url)
        self._schedule_session_save()
        self._schedule_discord_update()

    def toggle_bookmark_current(self) -> None:
        tab = self._current_tab()
        if tab is None or not tab.url.startswith(("http://", "https://")):
            self._toast("Only web pages can be bookmarked")
            return
        added = self.db.toggle_bookmark(tab.url, tab.title)
        if self._bookmarked_urls is not None:
            (self._bookmarked_urls.add if added else self._bookmarked_urls.discard)(tab.url)
        self._update_star()
        self.refresh_bookmarks_bar()
        self._toast("Bookmarked ✓" if added else "Bookmark removed")

    def refresh_bookmarks_bar(self) -> None:
        self._bookmarks_bar.setVisible(bool(self.settings.get("show_bookmarks_bar")))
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
        self._completer_dirty = True
        self._refresh_completer()

    def delete_bookmark(self, bookmark_id: int) -> None:
        self.db.delete_bookmark(bookmark_id)
        self._bookmarked_urls = None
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

    def _schedule_discord_update(self) -> None:
        timer = getattr(self, "_discord_timer", None)
        if timer is not None:
            timer.start()

    def _do_discord_update(self) -> None:
        rpc = getattr(self.services, "discord_rpc", None)
        if rpc is None:
            return
        tab = self._current_tab()
        if tab is None:
            rpc.update(None)
            return
        rpc.update_for_page(tab.title, tab.url)

    def set_discord_mode(self, mode: str) -> None:
        if mode in ("current_page", "generic"):
            self.settings.set("discord_mode", mode)
            self._schedule_discord_update()
            self._toast("Discord activity updated")

    def set_discord_state(self, text: str) -> None:
        self.settings.set("discord_custom_state", (text or "").strip()[:200])
        self._schedule_discord_update()
        self._toast("Discord status line saved")

    def prompt_discord(self) -> None:
        self._maybe_prompt_discord(force=True)

    def _maybe_prompt_discord(self, force: bool = False) -> None:
        if not force and self.settings.get("discord_decided", False):
            return
        if not self.isVisible():
            return
        from .dialogs import DiscordPromptDialog
        dialog = DiscordPromptDialog(self)
        dialog.exec()
        if dialog.choice is None:
            return
        remember = dialog.remember
        if dialog.choice == "allow":
            self.settings.set("discord_rpc_enabled", True)
            if remember:
                self.settings.set("discord_decided", True)
            self._schedule_discord_update()
            self._toast("Discord Rich Presence on")
        else:
            self.settings.set("discord_rpc_enabled", False)
            if remember:
                self.settings.set("discord_decided", True)
            rpc = getattr(self.services, "discord_rpc", None)
            if rpc is not None:
                rpc.disconnect()
            self._toast("Discord Rich Presence off")

    def set_bool_setting(self, key: str, value: bool) -> None:
        self.settings.set(key, bool(value))
        if key == "auto_check_updates" and value:
            QTimer.singleShot(600, lambda: self.check_for_updates(manual=False))
            return
        if key.startswith("discord_"):
            if key == "discord_rpc_enabled" and not value:
                rpc = getattr(self.services, "discord_rpc", None)
                if rpc is not None:
                    rpc.disconnect()
            else:
                self._schedule_discord_update()
            return
        if key == "show_bookmarks_bar":
            self.refresh_bookmarks_bar()
        elif key == "enable_javascript":
            for tab in self._tabs:
                from .profile import apply_page_settings
                apply_page_settings(tab.view.page(), self.settings)
            self._toast("JavaScript setting applied — reload the page")
        elif key == "block_images":
            for tab in self._tabs:
                from .profile import apply_page_settings
                apply_page_settings(tab.view.page(), self.settings)
            self._toast("Image setting updated — reload pages to apply")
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
        self._bookmarked_urls = None
        self._completer_dirty = True
        self._refresh_completer()
        self._toast("Browsing data cleared")

    def open_internal(self, url: str) -> None:
        """Load an internal page into the current tab (scheme-handler bounce)."""
        tab = self._current_tab()
        if tab is not None and is_internal(url):
            tab.load(url)

    def _handle_bridge_action(self, url_str: str, tab: BrowserTab | None) -> None:
        """Dispatch windcros://bridge/<action>?a0=..&a1=.. calls from page JS."""
        import inspect
        from urllib.parse import parse_qs, urlparse

        parsed = urlparse(url_str)
        action = parsed.path.strip("/")
        raw = parse_qs(parsed.query)
        values = [raw.get(f"a{i}", [""])[-1] for i in range(4) if f"a{i}" in raw]
        debug = __import__("os").environ.get("WINDCROS_DEBUG")
        if debug:
            print("bridge action:", action, values, flush=True)
        handler = getattr(self.bridge, action, None)
        if handler is None or action.startswith("_"):
            if debug:
                print("bridge: no handler for", action, flush=True)
            return
        int_actions = {"deleteHistory", "deleteBookmark", "pauseDownload", "resumeDownload",
                       "cancelDownload", "deleteDownload", "openDownload", "openDownloadFolder"}
        args = []
        try:
            params = [pp for pp in inspect.signature(handler).parameters.values()
                      if pp.name != "self"]
        except (TypeError, ValueError):
            params = []
        for i, param in enumerate(params):
            v = values[i] if i < len(values) else ""
            ann = param.annotation
            if ann is int or ann == "int" or action in int_actions:
                try:
                    args.append(int(v))
                except ValueError:
                    args.append(0)
            elif ann is bool or ann == "bool":
                args.append(str(v).lower() in ("true", "1"))
            else:
                args.append(v)
        def _execute():
            try:
                handler(*args)
            except TypeError:
                try:
                    handler(*values)
                except Exception:
                    if debug:
                        import traceback; traceback.print_exc()
                    return
            except Exception:
                if debug:
                    import traceback; traceback.print_exc()
                return
            if action in ("deleteHistory", "clearHistory", "deleteBookmark",
                          "deleteDownload", "clearDownloads", "chooseWallpaper",
                          "browseDownloadDir", "clearBrowsingData", "clearSitePermissions", "addShortcut",
                          "pauseDownload", "resumeDownload", "cancelDownload"):
                if tab is not None and tab is self._current_tab() and is_internal(tab.url):
                    tab.reload()

        QTimer.singleShot(0, _execute)

    def copy_text(self, text: str) -> None:
        QApplication.clipboard().setText(text)

    def download_url(self, url: str) -> None:
        try:
            self.profile.download(QUrl(url))
        except Exception:
            self.add_tab(url)

    def check_for_updates(self, manual: bool = False) -> None:
        self._manual_update_check = manual
        repo = (self.settings.get("update_repo") or updater.DEFAULT_REPO).strip()
        include_pre = self.settings.get("update_channel") == "all"
        self._updater.check(repo, include_pre)
        if manual:
            self._toast("Checking for updates…")

    def set_update_repo(self, repo: str) -> None:
        repo = (repo or "").strip()
        if "/" in repo:
            self.settings.set("update_repo", repo)
            self._toast("Update repository saved")

    def set_update_channel(self, channel: str) -> None:
        if channel in ("stable", "all"):
            self.settings.set("update_channel", channel)
            self._toast("Update channel saved")

    def _on_update_check_failed(self, message: str) -> None:
        if self._manual_update_check:
            self._toast(f"Update check failed: {message}")
        self._manual_update_check = False

    def _on_update_available(self, release: dict) -> None:
        manual = self._manual_update_check
        self._manual_update_check = False
        tag = release.get("tag", "")
        parsed = updater.parse_release_tag(tag)
        newer_version = parsed["version"] > updater.version_tuple(__version__)
        available = updater.is_update_available(
            tag, __version__,
            self.settings.get("last_seen_release_tag", ""),
            self.settings.get("dismissed_release_tag", ""))
        if not (newer_version or available):
            if manual:
                self._toast(f"You're up to date ({__version__})")
            return
        self._pending_release = release
        self.settings.set("last_seen_release_tag", tag)
        if manual and newer_version:
            self._open_update_dialog()
        else:
            self._show_update_toast(release)

    def _build_update_toast(self, parent) -> QWidget:
        toast = QWidget(parent)
        toast.setObjectName("storageToast")
        toast.hide()
        layout = QHBoxLayout(toast)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.setSpacing(10)
        self._update_toast_text = QLabel(toast)
        layout.addWidget(self._update_toast_text)
        update_btn = QPushButton("Update")
        update_btn.setObjectName("primaryBtn")
        update_btn.clicked.connect(self._open_update_dialog)
        layout.addWidget(update_btn)
        later_btn = QPushButton("Later")
        later_btn.clicked.connect(self._dismiss_update_toast)
        layout.addWidget(later_btn)
        return toast

    def _show_update_toast(self, release: dict) -> None:
        self._update_toast_text.setText(f"Windcros {release.get('tag', '')} is available")
        self._update_toast.adjustSize()
        self._update_toast.show()
        self._update_toast.raise_()
        self._place_overlays()

    def _dismiss_update_toast(self) -> None:
        if self._pending_release is not None:
            self.settings.set("dismissed_release_tag", self._pending_release.get("tag", ""))
        self._update_toast.hide()

    def _open_update_dialog(self) -> None:
        from .dialogs import UpdateDialog
        if self._pending_release is None:
            self.check_for_updates(manual=True)
            return
        self._update_toast.hide()
        if self._update_dialog is not None and self._update_dialog.isVisible():
            self._update_dialog.raise_()
            self._update_dialog.activateWindow()
            return
        self._update_dialog = UpdateDialog(
            self, self._pending_release,
            on_download=self._start_update_download,
            on_cancel=self._updater.cancel_download)
        self._update_dialog.show()

    def _start_update_download(self) -> None:
        import os
        import sys
        import tempfile
        if self._pending_release is None:
            return
        platform = "windows" if sys.platform == "win32" else "macos" if sys.platform == "darwin" else "linux"
        asset = updater.select_asset(self._pending_release.get("assets", []), platform,
                                     is_appimage=bool(os.environ.get("APPIMAGE")))
        if asset is None:
            if self._update_dialog is not None:
                self._update_dialog.set_failed("No download for this platform in the release.")
            return
        dest_dir = Path(tempfile.gettempdir()) / "windcros-update"
        self._updater.download(asset, dest_dir)

    def _on_update_progress(self, pct: int) -> None:
        if self._update_dialog is not None:
            self._update_dialog.set_progress(pct)

    def _on_update_download_failed(self, message: str) -> None:
        if self._update_dialog is not None:
            self._update_dialog.set_failed(message)

    def _on_update_downloaded(self, path: str, asset_name: str) -> None:
        if self._update_dialog is not None:
            self._update_dialog.set_progress(100)
            self._update_dialog.set_status("Download verified — installing…")
        self._install_update(Path(path), asset_name)

    def _install_update(self, path: Path, asset_name: str) -> None:
        import os
        import shutil
        import subprocess
        import sys
        import tempfile

        def _fail(msg):
            if self._update_dialog is not None:
                self._update_dialog.set_failed(msg)

        try:
            if sys.platform == "win32" and asset_name.endswith(".exe"):
                subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
                QApplication.quit()
                return
            if sys.platform.startswith("linux") and asset_name.endswith(".AppImage"):
                from .downloads import open_path
                appimage = os.environ.get("APPIMAGE", "")
                if appimage and Path(appimage).exists():
                    staged = Path(appimage).with_name(Path(appimage).name + ".new")
                    shutil.copyfile(path, staged)
                    staged.chmod(0o755)
                    os.replace(staged, appimage)
                    subprocess.Popen([appimage, *sys.argv[1:]])
                    QApplication.quit()
                    return
                open_path(path)
                _fail("Downloaded the new AppImage — run it to finish updating.")
                return
            if sys.platform.startswith("linux") and asset_name.endswith(".tar.gz"):
                import tarfile
                from .downloads import open_path
                dest = Path(tempfile.gettempdir()) / "windcros-update-extracted"
                shutil.rmtree(dest, ignore_errors=True)
                dest.mkdir(parents=True, exist_ok=True)
                with tarfile.open(path) as archive:
                    archive.extractall(dest, filter="data")
                exe = dest / "Windcros" / "Windcros"
                open_path(exe if exe.exists() else dest / "Windcros")
                _fail("Extracted the new build — run Windcros/Windcros from that folder.")
                return
            if sys.platform == "darwin" and asset_name.endswith(".zip"):
                import zipfile
                from .downloads import open_path
                dest = Path(tempfile.gettempdir()) / "windcros-update-extracted"
                shutil.rmtree(dest, ignore_errors=True)
                dest.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(path) as archive:
                    archive.extractall(dest)
                apps = list(dest.rglob("*.app"))
                if not apps:
                    _fail("Could not find Windcros.app in the download.")
                    return
                new_app = apps[0]
                exe = Path(sys.executable).resolve()
                bundle = exe.parents[2] if len(exe.parents) > 2 else None
                if bundle is not None and bundle.suffix == ".app" and bundle.resolve() != new_app.resolve():
                    backup = Path(tempfile.gettempdir()) / "Windcros-backup.app"
                    shutil.rmtree(backup, ignore_errors=True)
                    shutil.move(str(bundle), str(backup))
                    try:
                        shutil.copytree(new_app, bundle)
                    except Exception:
                        shutil.rmtree(bundle, ignore_errors=True)
                        shutil.move(str(backup), str(bundle))
                        raise
                    shutil.rmtree(backup, ignore_errors=True)
                    subprocess.Popen(["open", str(bundle)])
                    QApplication.quit()
                    return
                open_path(new_app.parent)
                _fail("Downloaded the new app — open it to finish updating.")
                return
            if sys.platform == "darwin" and asset_name.endswith(".dmg"):
                subprocess.Popen(["open", str(path)])
                _fail("Opened the DMG — drag Windcros.app to Applications to finish.")
                return
            _fail(f"Downloaded {asset_name} — install it manually to finish.")
        except Exception as exc:
            _fail(str(exc))

    def _ask_download_location(self, filename: str, directory) -> str | None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save file", str(Path(directory) / filename))
        return path or None

    def set_startup_mode(self, mode: str) -> None:
        if mode in ("homepage", "newtab"):
            self.settings.set("startup_mode", mode)
            self._toast("Startup page updated")

    def set_default_zoom(self, value) -> None:
        try:
            pct = max(25, min(300, int(float(value))))
        except (TypeError, ValueError):
            return
        self.settings.set("default_zoom", pct)
        for tab in self._tabs:
            tab.set_zoom(pct / 100.0)
        self._toast(f"Default zoom {pct}%")

    def _build_storage_toast(self, parent) -> QWidget:
        toast = QWidget(parent)
        toast.setObjectName("storageToast")
        toast.hide()
        layout = QHBoxLayout(toast)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.setSpacing(10)
        self._storage_toast_text = QLabel(toast)
        layout.addWidget(self._storage_toast_text)
        details_btn = QPushButton("View details")
        details_btn.setObjectName("primaryBtn")
        details_btn.clicked.connect(self._show_storage_details)
        layout.addWidget(details_btn)
        close_btn = QPushButton(toast)
        close_btn.setObjectName("iconBtn")
        close_btn.setIcon(icons.icon("close", self.chrome_icon_color(), 15))
        close_btn.setToolTip("Dismiss")
        close_btn.clicked.connect(toast.hide)
        layout.addWidget(close_btn)
        self._storage_hide_timer = QTimer(self)
        self._storage_hide_timer.setSingleShot(True)
        self._storage_hide_timer.timeout.connect(toast.hide)
        return toast

    def _poll_storage_events(self) -> None:
        if not self.isVisible():
            return
        if not self.settings.get("storage_notifications", True):
            return
        live_ids = {id(tab) for tab in self._tabs}
        self._hooked_tab_ids.intersection_update(live_ids)
        for tab in self._tabs:
            if tab.is_loading():
                continue
            if id(tab) in self._hooked_tab_ids and tab.url.startswith(("http://", "https://")):
                try:
                    tab.view.page().runJavaScript(
                        STORAGE_POLL_SCRIPT,
                        lambda result, _tab=tab: self._on_storage_events(result, _tab))
                except Exception:
                    pass

    def _on_storage_events(self, result, tab: BrowserTab) -> None:
        if not result:
            return
        import time as _time
        origin = domain_of(tab.url) or tab.url
        latest = None
        for ev in list(result)[:25]:
            if not isinstance(ev, dict):
                continue
            record = {
                "origin": origin,
                "store": str(ev.get("store", "local storage")),
                "key": str(ev.get("key", ""))[:120],
                "size": int(ev.get("size") or len(str(ev.get("value", "")))) * 2,
                "op": str(ev.get("op", "setItem")),
                "when": _time.strftime("%H:%M:%S"),
            }
            self._storage_events.append(record)
            latest = record
        del self._storage_events[:-300]
        if latest is not None:
            self._storage_last_origin = origin
            if self.settings.get("storage_notifications", True):
                import time as _time2
                now = _time2.time()
                if now - self._storage_last_shown.get(origin, 0) >= 30:
                    self._storage_last_shown[origin] = now
                    self._show_storage_notification(latest)

    def _show_storage_notification(self, record: dict) -> None:
        text = (f"{record['origin']} saved {human_bytes(record['size'])} to {record['store']}"
                f" — \u201c{record['key']}\u201d")
        self._storage_toast_text.setText(text)
        self._storage_toast_text.setMaximumWidth(max(200, int(self.width() * 0.45)))
        self._storage_toast.adjustSize()
        self._storage_toast.show()
        self._storage_toast.raise_()
        self._place_overlays()
        self._storage_hide_timer.start(7000)

    def _show_storage_details(self) -> None:
        from .dialogs import StorageDetailsDialog
        origin = self._storage_last_origin
        events = [e for e in self._storage_events if e["origin"] == origin]

        def _clear():
            for tab in self._tabs:
                if domain_of(tab.url) == origin:
                    tab.view.page().runJavaScript(
                        "try{localStorage.clear();}catch(e){} try{sessionStorage.clear();}catch(e){}",
                        lambda _r: None)
                    break
            self._storage_events = [e for e in self._storage_events if e["origin"] != origin]
            self._storage_toast.hide()

        dialog = StorageDetailsDialog(
            self, events, origin or "this site",
            self.settings.get("storage_notifications", True),
            _clear,
            lambda checked: self.set_bool_setting("storage_notifications", bool(checked)))
        dialog.exec()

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

    def _toggle_download_tray(self) -> None:
        if self._download_tray.isVisible():
            self._download_tray.hide()
        else:
            self._rebuild_download_tray()
            self._download_tray.show()
            self._place_overlays()

    def _on_downloads_changed(self) -> None:
        count = self.downloads.active_count()
        self._downloads_btn.setIcon(icons.icon("download", "#1fb6ff" if count else self.chrome_icon_color(), 17))
        self._downloads_btn.setToolTip(f"Downloads ({count} active)" if count else "Downloads (Ctrl+J)")
        if self._download_tray.isVisible():
            self._rebuild_download_tray()
        self._download_reload_timer.start(1200)

    def _maybe_reload_downloads_page(self) -> None:
        tab = self._current_tab()
        if tab is not None and tab.url == "windcros://downloads":
            tab.reload()

    def _rebuild_download_tray(self) -> None:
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

    def _open_main_menu(self) -> None:
        from PyQt6.QtWidgets import QMenu
        menu = QMenu(self)
        def add(icon_name, text, slot, shortcut=""):
            a = QAction(icons.icon(icon_name, self.chrome_icon_color(), 16), text, menu)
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
        theme_menu = menu.addMenu(icons.icon("sun", self.chrome_icon_color(), 16), "Theme")
        for mode, icon_name in (("dark", "moon"), ("light", "sun"), ("system", "monitor")):
            a = QAction(icons.icon(icon_name, self.chrome_icon_color(), 16), mode.title(), theme_menu)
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
        self._bookmarked_urls = None
        self._completer_dirty = True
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
            self._shortcut_map.append((_sequence_code(keys), slot))
        self._shortcut_map: list = []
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
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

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
        tab = self._current_tab()
        if tab is not None:
            tab.view.clearFocus()
        self._address.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._address.selectAll()

    def _certificate_decision(self, error) -> bool:
        try:
            url = error.url().toString()
            host = domain_of(url) or url
            description = error.errorDescription() if hasattr(error, "errorDescription") else "Certificate error"
        except Exception:
            host, description = "this site", "Certificate error"
        return certificate_dialog(self, host, str(description))

    def _decide_permission(self, origin: str, feature_key: str) -> bool:
        store = dict(self.settings.get("site_permissions") or {})
        site = store.get(origin) or {}
        if feature_key in site:
            return bool(site[feature_key])
        host = domain_of(origin) or origin
        dialog = PermissionDialog(self, host, _feature_label(feature_key))
        dialog.exec()
        if dialog.choice is None:
            return False
        granted = dialog.choice == "allow"
        if dialog.remember:
            store.setdefault(origin, {})[feature_key] = granted
            self.settings.set("site_permissions", store)
        return granted

    def clear_site_permissions(self) -> None:
        self.settings.set("site_permissions", {})
        self._toast("Site permissions cleared")

    def _show_link(self, url: str, tab: BrowserTab) -> None:
        if tab is not self._current_tab() or not url:
            self._link_label.hide()
            return
        if self._link_label.text() == url:
            return
        self._link_label.setText(url)
        self._schedule_place_overlays()

    def _open_storage_origin(self) -> None:
        origin = getattr(self, "_storage_last_origin", "")
        if not origin:
            return
        for i, tab in enumerate(self._tabs):
            if domain_of(tab.url) == origin:
                self.switch_tab(i)
                return
        self.navigate_current(f"https://{origin}")

    def _toast(self, text: str, url: str = "") -> None:
        self._toast_url = url
        self._toast_label.setText(text)
        self._toast_label.show()
        self._place_overlays()
        self._toast_timer.start(2200)

    def _place_overlays(self) -> None:
        if self._download_tray.isVisible():
            self._download_tray.adjustSize()
            x = self.width() - self._download_tray.width() - 12
            y = self._title_bar.height() + 44
            self._download_tray.move(max(8, x), y)
            self._download_tray.raise_()
        max_w = max(180, min(340, int(self.width() * 0.4)))
        stack_y = [self.height() - 12]

        def stack(widget, cap=True):
            if cap:
                widget.setMaximumWidth(max_w)
            if hasattr(widget, "setWordWrap"):
                widget.setWordWrap(True)
            widget.adjustSize()
            stack_y[0] -= widget.height()
            widget.move(max(8, self.width() - widget.width() - 12), max(8, stack_y[0]))
            widget.raise_()
            stack_y[0] -= 8

        if self._link_label.text():
            self._link_label.show()
            stack(self._link_label)
        else:
            self._link_label.hide()
        if self._toast_label.isVisible():
            stack(self._toast_label)
        if getattr(self, "_storage_toast", None) is not None and self._storage_toast.isVisible():
            stack(self._storage_toast)
        if getattr(self, "_update_toast", None) is not None and self._update_toast.isVisible():
            stack(self._update_toast)
        if self._find_bar.isVisible():
            w = self._find_bar.sizeHint().width()
            self._find_bar.resize(max(w, 380), self._find_bar.sizeHint().height())
            stack(self._find_bar, cap=False)

    def _schedule_session_save(self) -> None:
        self._session_timer.start(400)

    def _save_session(self) -> None:
        tabs = [t.url for t in self._tabs if t.url]
        self.settings.set("session", {"tabs": tabs, "active": self._stack.currentIndex()})
        err = getattr(self.settings, "save_error", "") or ""
        if err and err != self._settings_error_seen:
            self._settings_error_seen = err
            self._toast("Couldn't save settings/session — storage may be full")

    def _restore_geometry(self) -> None:
        pass

    def toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._apply_stylesheet()

    def _schedule_place_overlays(self) -> None:
        if self._overlay_scheduled:
            return
        self._overlay_scheduled = True

        def _run():
            self._overlay_scheduled = False
            try:
                self._place_overlays()
            except RuntimeError:
                pass

        QTimer.singleShot(0, _run)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._hide_suggest_popup()
        self._schedule_place_overlays()

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_place_overlays()

    def closeEvent(self, event):
        self._save_session()
        for popup in list(self._popup_windows):
            try:
                popup.close()
            except RuntimeError:
                pass
        self._popup_windows.clear()
        super().closeEvent(event)


from PyQt6.QtCore import QPoint
