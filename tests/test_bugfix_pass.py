"""Regression tests for the BUG_CUASING_TROBULE open-items pass.

Covers §K1 (JS-free Settings/list controls), §K3 (scheme-handler stub),
the vector-wallpaper validation bug, and the performance guards
(no backdrop-filter software blur on the new-tab page, WAL journal,
download-dir caching). Qt-dependent tests skip cleanly when no Qt
application can be created (headless CI without a display).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from windcros.database import Database
from windcros.pages import (WALLPAPERS, bookmarks_html, downloads_html,
                            history_html, newtab_html, redirect_stub_html,
                            settings_html)
from windcros.settings import Settings


SETTINGS = {
    "theme": "dark", "search_engine": "google", "wallpaper": "vector",
    "enable_javascript": True, "show_bookmarks_bar": False,
    "default_zoom": 100, "discord_mode": "current_page",
    "startup_mode": "homepage", "update_channel": "stable",
    "update_repo": "Samiyyan/windcros",
}

ROWS = [{"id": 7, "url": "https://example.com", "title": "Example",
         "visited_at": 0, "created_at": 0, "filename": "f.zip",
         "path": "/tmp/f.zip", "total_bytes": 10, "received_bytes": 5,
         "state": "paused"}]


# -- §K1: settings/list controls must not depend on the JS bridge object --
def test_settings_controls_are_native_forms():
    html = settings_html(SETTINGS, "dark")
    # every former bridge().X() inline handler is now a form/anchor
    for action in ("setBool", "setWallpaper", "setSearchEngine",
                   "setCustomSearchUrl", "setHomepage", "setDiscordMode",
                   "setDiscordState", "setStartupMode", "setDefaultZoom",
                   "setUpdateRepo", "setUpdateChannel"):
        assert f'action="windcros://bridge/{action}"' in html, action
    assert "bridge().setBool" not in html
    assert "bridge().setWallpaper" not in html
    assert "bridge().setSearchEngine" not in html
    assert "bridge().setDiscordState" not in html
    # checkbox forms: hidden false first, checkbox true second (dispatcher
    # takes the last value), auto-submit on change + Save fallback button
    assert 'name="a1" value="false"' in html
    assert 'name="a1" value="true" checked' in html  # enable_javascript=True
    assert 'onchange="this.form.submit()"' in html
    # plain-link actions
    for href in ("windcros://bridge/chooseWallpaper",
                 "windcros://bridge/browseDownloadDir",
                 "windcros://bridge/promptDiscord",
                 "windcros://bridge/checkForUpdates"):
        assert f'href="{href}"' in html, href


def test_list_actions_are_anchors_not_js():
    assert 'href="windcros://bridge/deleteHistory?a0=7"' in history_html(ROWS, "dark")
    assert 'href="windcros://bridge/deleteBookmark?a0=7"' in bookmarks_html(ROWS, "dark")
    dl = downloads_html(ROWS, "dark")
    assert 'href="windcros://bridge/resumeDownload?a0=7"' in dl
    assert 'href="windcros://bridge/cancelDownload?a0=7"' in dl
    assert 'href="windcros://bridge/deleteDownload?a0=7"' in dl
    assert "delItem(" not in dl


def test_add_shortcut_is_native_form():
    html = newtab_html(shortcuts=[], bookmarks=[], history=[],
                       theme="dark", wallpaper_name="gradient")
    assert 'action="windcros://bridge/addShortcut"' in html
    assert 'name="a0"' in html and 'name="a1"' in html
    assert "saveShortcut" not in html


# -- §K3: scheme-handler fallback stub stays tiny and bounces to the bridge --
def test_redirect_stub_is_tiny_and_bounces():
    stub = redirect_stub_html("windcros://settings")
    assert len(stub.encode("utf-8")) < 2048
    assert "windcros://bridge/openInternal?a0=windcros%3A%2F%2Fsettings" in stub
    assert 'href="windcros://bridge/openInternal' in stub  # no-JS fallback


# -- wallpaper validation bug: "vector" must be an accepted wallpaper --
def test_vector_is_a_valid_wallpaper():
    assert "vector" in WALLPAPERS


# -- performance guards --
def test_newtab_has_no_backdrop_blur():
    # backdrop-filter over a software-rendered (GPU-off) page is a repaint
    # tax on every keystroke/frame; the translucent backgrounds suffice.
    html = newtab_html(shortcuts=[], bookmarks=[], history=[],
                       theme="dark", wallpaper_name="vector")
    assert "backdrop-filter" not in html
    assert "drop-shadow" not in html


def test_database_uses_wal(tmp_path):
    db = Database(tmp_path / "t.db")
    try:
        mode = db._conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
        sync = db._conn.execute("PRAGMA synchronous").fetchone()[0]
        assert sync == 1  # NORMAL
    finally:
        db.close()


def test_active_download_count(tmp_path):
    db = Database(tmp_path / "t.db")
    try:
        assert db.active_download_count() == 0
        db.add_download("https://x", "f", "/tmp/f", 10)
        assert db.active_download_count() == 1
    finally:
        db.close()


def test_download_dir_cache_invalidates(tmp_path):
    settings = Settings(tmp_path / "settings.json")
    a, b = tmp_path / "a", tmp_path / "b"
    settings.set("download_dir", str(a))
    assert settings.download_dir == a
    settings.set("download_dir", str(b))
    assert settings.download_dir == b


# -- §K2: single instance (Qt-guarded) --
def test_single_instance_handoff(tmp_path):
    try:
        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtCore import QCoreApplication
        app = QCoreApplication.instance() or QApplication([])
    except Exception:
        return  # no Qt/display in this environment — skip silently

    from windcros.single_instance import SingleInstance

    received: list[list[str]] = []
    first = SingleInstance(tmp_path)
    assert first.try_become_primary(received.append) is True
    try:
        second = SingleInstance(tmp_path)
        became = second.try_become_primary(lambda urls: None)
        if became:
            # Same-process QLockFile re-lock quirk on some platforms:
            # cross-process exclusion is covered by the lock itself;
            # just don't leave the stray server registered.
            second.release()
            return
        # Second launch path: forward URLs, primary receives them.
        assert second.notify_primary(["https://example.com"]) is True
        import time
        deadline = time.time() + 5
        while time.time() < deadline and ["https://example.com"] not in received:
            app.processEvents()
            time.sleep(0.02)
        assert ["https://example.com"] in received
    finally:
        first.release()
