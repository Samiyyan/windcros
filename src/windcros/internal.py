"""windcros:// scheme handler and QWebChannel bridge for internal pages."""
from __future__ import annotations

import mimetypes
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot
from PyQt6.QtWebEngineCore import QWebEngineUrlRequestJob, QWebEngineUrlScheme, QWebEngineUrlSchemeHandler

from . import pages as page_templates
from .paths import assets_dir
from .search_results import (ENGINE_LABELS, SearchResultsProvider,
                             build_search_url, engine_for_template)

_scheme = QWebEngineUrlScheme(b"windcros")
_scheme.setSyntax(QWebEngineUrlScheme.Syntax.Path)
_scheme.setFlags(
    QWebEngineUrlScheme.Flag.SecureScheme
    | QWebEngineUrlScheme.Flag.LocalScheme
    | QWebEngineUrlScheme.Flag.LocalAccessAllowed
)
QWebEngineUrlScheme.registerScheme(_scheme)


class Bridge(QObject):
    """JS-facing API exposed as window.windcros on internal pages."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._c = controller

    @pyqtSlot(str)
    def search(self, query: str) -> None:
        self._c.submit_search(query)

    @pyqtSlot(str)
    def navigate(self, url: str) -> None:
        self._c.navigate_current(url)

    @pyqtSlot(str)
    def openInternal(self, url: str) -> None:
        self._c.open_internal(url)

    @pyqtSlot(str)
    def searchSuggest(self, query: str) -> None:
        self._c.request_search_suggestions(query)

    @pyqtSlot()
    def reloadPage(self) -> None:
        self._c.reload_current()

    @pyqtSlot()
    def goHome(self) -> None:
        self._c.go_home()

    @pyqtSlot(str)
    def setTheme(self, mode: str) -> None:
        self._c.apply_theme_mode(mode)

    @pyqtSlot(str)
    def setWallpaper(self, name: str) -> None:
        self._c.apply_wallpaper(name)

    @pyqtSlot()
    def chooseWallpaper(self) -> None:
        self._c.choose_wallpaper_file()

    @pyqtSlot(str, str)
    def addShortcut(self, name: str, url: str) -> None:
        self._c.add_shortcut(name, url)

    @pyqtSlot(int)
    def deleteHistory(self, entry_id: int) -> None:
        self._c.delete_history(int(entry_id))

    @pyqtSlot()
    def clearHistory(self) -> None:
        self._c.clear_history()

    @pyqtSlot(int)
    def deleteBookmark(self, bookmark_id: int) -> None:
        self._c.delete_bookmark(int(bookmark_id))

    @pyqtSlot(int)
    def pauseDownload(self, download_id: int) -> None:
        self._c.downloads.pause(int(download_id))

    @pyqtSlot(int)
    def resumeDownload(self, download_id: int) -> None:
        self._c.downloads.resume(int(download_id))

    @pyqtSlot(int)
    def cancelDownload(self, download_id: int) -> None:
        self._c.downloads.cancel(int(download_id))

    @pyqtSlot(int)
    def deleteDownload(self, download_id: int) -> None:
        self._c.downloads.delete_record(int(download_id))

    @pyqtSlot()
    def clearDownloads(self) -> None:
        self._c.downloads.clear_records()

    @pyqtSlot(int)
    def openDownload(self, download_id: int) -> None:
        self._c.downloads.open_file(int(download_id))

    @pyqtSlot(int)
    def openDownloadFolder(self, download_id: int) -> None:
        self._c.downloads.open_folder(int(download_id))

    @pyqtSlot(str)
    def setSearchEngine(self, name: str) -> None:
        self._c.set_search_engine(name)

    @pyqtSlot(str)
    def setCustomSearchUrl(self, url: str) -> None:
        self._c.set_custom_search_url(url)

    @pyqtSlot(str)
    def setHomepage(self, url: str) -> None:
        self._c.set_homepage(url)

    @pyqtSlot()
    def browseDownloadDir(self) -> None:
        self._c.browse_download_dir()

    @pyqtSlot(str, bool)
    def setBool(self, key: str, value: bool) -> None:
        self._c.set_bool_setting(key, bool(value))

    @pyqtSlot(str)
    def setStartupMode(self, mode: str) -> None:
        self._c.set_startup_mode(mode)

    @pyqtSlot(str)
    def setDefaultZoom(self, value: str) -> None:
        self._c.set_default_zoom(value)

    @pyqtSlot(str)
    def setDiscordMode(self, mode: str) -> None:
        self._c.set_discord_mode(mode)

    @pyqtSlot(str)
    def setDiscordState(self, text: str) -> None:
        self._c.set_discord_state(text)

    @pyqtSlot()
    def promptDiscord(self) -> None:
        self._c.prompt_discord()

    @pyqtSlot()
    def checkForUpdates(self) -> None:
        self._c.check_for_updates(manual=True)

    @pyqtSlot(str)
    def setUpdateRepo(self, repo: str) -> None:
        self._c.set_update_repo(repo)

    @pyqtSlot(str)
    def setUpdateChannel(self, channel: str) -> None:
        self._c.set_update_channel(channel)

    @pyqtSlot()
    def clearBrowsingData(self) -> None:
        self._c.clear_browsing_data_full()

    @pyqtSlot()
    def clearSitePermissions(self) -> None:
        self._c.clear_site_permissions()


class InternalSchemeHandler(QWebEngineUrlSchemeHandler):
    search_ready = pyqtSignal(str, str)

    def __init__(self, db, settings, theme_resolver, parent=None):
        super().__init__(parent)
        self._db = db
        self._settings = settings
        self._theme = theme_resolver
        self._buffers: list = []
        self._search_cache: dict = {}
        self._search_lock = threading.Lock()
        self._search_provider = SearchResultsProvider(self)
        self._search_provider.ready.connect(self._on_search_fetched)

    @staticmethod
    def _search_key(engine: str, query: str):
        return (engine, (query or "").strip().lower())

    def _on_search_fetched(self, engine, query, results, used_engine, error):
        with self._search_lock:
            self._search_cache[self._search_key(engine, query)] = {
                "status": "done" if results else "error",
                "results": results or [],
                "used": used_engine or engine,
                "error": error or "",
                "ts": time.time(),
            }
        self.search_ready.emit(engine, query)

    def _render_search_page(self, parsed, theme: str) -> str:
        query = (parse_qs(parsed.query).get("q", [""])[0] or "").strip()
        engine = engine_for_template(self._settings.search_template) or "google"
        label = ENGINE_LABELS.get(engine, "Google")
        if not query:
            return page_templates.search_results_html("", [], theme, label)
        key = self._search_key(engine, query)
        with self._search_lock:
            entry = self._search_cache.get(key)
        fresh = entry is not None and time.time() - entry["ts"] < 600
        if fresh and entry["status"] == "done":
            used = entry.get("used", engine)
            return page_templates.search_results_html(
                query, entry["results"], theme, ENGINE_LABELS.get(used, used),
                fallback_note=(used != engine))
        if fresh and entry["status"] == "error":
            return page_templates.search_error_html(
                query, theme, label, build_search_url(engine, query))
        if not (entry and entry["status"] == "loading"
                and time.time() - entry["ts"] < 30):
            with self._search_lock:
                self._search_cache[key] = {"status": "loading", "results": [],
                                            "used": engine, "error": "",
                                            "ts": time.time()}
            self._search_provider.fetch(engine, query)
        return page_templates.search_loading_html(query, theme, label)

    def render_page(self, url_string: str) -> str | None:
        """Render an internal page to HTML (primary path: QWebEngineView.setHtml).

        Large scheme-handler document replies stall in this Qt build, so
        documents are delivered via setHtml(); the scheme handler remains
        as a fallback and for asset files.
        """
        parsed = urlparse(url_string)
        host = (parsed.hostname or "").lower()
        if host == "assets":
            return None
        theme = self._theme()
        html = None
        if host in ("", "newtab"):
            assets = assets_dir()
            wallpaper_name = self._settings.get("wallpaper", "vector")
            custom = self._settings.get("custom_wallpaper", "")
            wallpaper_is_light = False
            if custom and Path(custom).exists():
                wallpaper_url = Path(custom).as_uri()
            elif wallpaper_name == "gradient":
                wallpaper_url = None
            elif wallpaper_name == "vector":
                wallpaper_is_light = (theme != "dark")
                variant = "light" if wallpaper_is_light else "dark"
                wallpaper_url = (assets / "wallpapers" / f"vector-{variant}.svg").as_uri()
            else:
                wallpaper_url = (assets / "wallpapers" / f"{wallpaper_name}.svg").as_uri()
            search_action, search_field = None, "q"
            _prefix = (self._settings.search_template or "").split("{query}")[0]
            _match = re.search(r"[?&]([\w-]+)=$", _prefix)
            if _match:
                search_field = _match.group(1)
                search_action = _prefix[: _match.start()]
            if engine_for_template(self._settings.search_template):
                search_action, search_field = "windcros://search", "q"
            html = page_templates.newtab_html(
                shortcuts=self._settings.get("shortcuts", []),
                bookmarks=self._db.bookmarks(),
                history=self._db.history(limit=8),
                theme=theme,
                wallpaper_name=wallpaper_name,
                custom_wallpaper="",
                logo_url=(assets / "logo.png").as_uri(),
                wallpaper_url=wallpaper_url,
                theme_mode=self._settings.get("theme", "dark"),
                wallpaper_is_light=wallpaper_is_light,
                search_action=search_action,
                search_field=search_field,
            )
        elif host == "history":
            html = page_templates.history_html(self._db.history(limit=500), theme)
        elif host == "bookmarks":
            html = page_templates.bookmarks_html(self._db.bookmarks(), theme)
        elif host == "downloads":
            html = page_templates.downloads_html(self._db.downloads(), theme)
        elif host == "settings":
            data = {k: self._settings.get(k) for k in
                    ("theme", "search_engine", "custom_search_url", "homepage", "download_dir",
                     "wallpaper", "custom_wallpaper", "enable_javascript", "disable_gpu",
                     "block_third_party_cookies", "restore_session", "show_bookmarks_bar",
                     "ask_download_location", "block_images", "storage_notifications",
                     "search_suggestions", "site_permissions",
                     "startup_mode", "default_zoom",
                     "discord_rpc_enabled", "discord_show_title", "discord_show_domain",
                     "discord_show_elapsed", "discord_mode", "discord_custom_state",
                     "update_repo", "update_channel", "auto_check_updates")}
            from . import __version__
            data["_version"] = __version__
            data["_path"] = str(self._settings.path)
            html = page_templates.settings_html(data, theme)
        elif host == "search":
            html = self._render_search_page(parsed, theme)
        elif host == "help":
            html = page_templates.help_html(theme)
        else:
            html = page_templates.error_html(url_string, theme)
        return html

    _STUB_THRESHOLD = 2048

    def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:
        url = job.requestUrl()
        if os.environ.get("WINDCROS_DEBUG"):
            print("windcros request:", url.toString(), flush=True)
        host = (url.host() or "").lower()
        path = url.path().lstrip("/")
        if host == "assets":
            self._serve_asset(job, path)
            return
        if host == "bridge":
            self._reply(job, "text/html", b"<!DOCTYPE html><title>Windcros</title>")
            return
        html = self.render_page(url.toString()) or ""
        if len(html.encode("utf-8")) > self._STUB_THRESHOLD:
            html = page_templates.redirect_stub_html(url.toString())
        self._reply(job, "text/html", html.encode("utf-8"))

    def _serve_asset(self, job, path: str) -> None:
        if path == "custom-wallpaper":
            target = Path(self._settings.get("custom_wallpaper") or "")
            return self._reply_file(job, target)
        if path == "logo.png":
            return self._reply_file(job, assets_dir() / "logo.png")
        candidate = assets_dir() / path
        try:
            candidate.resolve().relative_to(assets_dir().resolve())
        except ValueError:
            job.fail(QWebEngineUrlRequestJob.Error.RequestFailed)
            job.deleteLater()
            return
        self._reply_file(job, candidate)

    def _reply_file(self, job, target: Path) -> None:
        if not target.exists():
            job.fail(QWebEngineUrlRequestJob.Error.RequestFailed)
            job.deleteLater()
            return
        mime, _ = mimetypes.guess_type(str(target))
        self._reply(job, mime or "application/octet-stream", target.read_bytes())

    def _reply(self, job, mime: str, data: bytes) -> None:
        """Reply with a QBuffer device owned by the job.

        Verified against PyQt6/Qt 6.10: the QByteArray reply overload
        blocks indefinitely, and QWebEngineUrlRequestJob has no
        ``finished`` signal in this build — connecting to one raises
        inside the handler and deadlocks the load. The working pattern
        is: buffer parented to the job, open read-only, reply, and let
        QtWebEngine own/delete the job afterwards.
        """
        from PyQt6.QtCore import QByteArray, QBuffer, QIODevice
        if os.environ.get("WINDCROS_DEBUG"):
            print("replying", mime, len(data), flush=True)
        buffer = QBuffer(QByteArray(data), job)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(QByteArray(mime.encode()), buffer)
        if os.environ.get("WINDCROS_DEBUG"):
            print("reply done", flush=True)
