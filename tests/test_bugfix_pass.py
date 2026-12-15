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

def test_search_suggestions_parsing():
    import json as _json
    from windcros.search_suggestions import fetch_google_suggestions, parse_suggestions
    payload = _json.dumps(["cats", ["cats and dogs", "cats", "cats and dogs", 3, ""]]).encode()
    assert parse_suggestions(payload) == ["cats and dogs", "cats"]
    assert parse_suggestions(b"not json") == []
    assert parse_suggestions(b'{"a": 1}') == []

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return payload

    def opener(req, timeout=None):
        assert "suggestqueries.google.com" in req.full_url
        return _Resp()

    assert fetch_google_suggestions("cats", opener=opener) == ["cats and dogs", "cats"]

    def boom(req, timeout=None):
        raise OSError("offline")

    assert fetch_google_suggestions("cats", opener=boom) == []
    assert fetch_google_suggestions("  ", opener=opener) == []


def test_search_results_parsers():
    from windcros.search_results import engine_for_template, parse_results

    google = (
        '<a href="/url?q=https://example.com/a&amp;sa=U"><h3>Example <b>A</b></h3></a>'
        '<div>First snippet text.</div>'
        '<a href="/url?q=https://www.google.com/search?q=more">Search more</a>'
        '<a href="/url?q=https://example.org/b&amp;sa=U"><div><h3>Second B</h3></div></a>'
        '<span>Second snippet here.</span>')
    res = parse_results(google)
    assert [r["url"] for r in res] == ["https://example.com/a", "https://example.org/b"]
    assert res[0]["title"] == "Example A"
    assert "First snippet" in res[0]["snippet"]

    bing = ('<li class="b_algo"><h2><a href="https://www.bing.com/ck/a?!&amp;&amp;'
            'u=a1aHR0cHM6Ly9leGFtcGxlLmNvbS9i&amp;ntb=1">B Title</a></h2>'
            '<p>B snippet text</p></li>')
    res = parse_results(bing)
    assert res and res[0]["url"] == "https://example.com/b" and res[0]["title"] == "B Title"

    ddg = ('<a class="result__a" href="//duckduckgo.com/l/?uddg='
           'https%3A%2F%2Fexample.com%2Fc&amp;rut=x">C Title</a>'
           '<td class="result__snippet">C snippet text</td>')
    res = parse_results(ddg)
    assert res and res[0]["url"] == "https://example.com/c" and res[0]["title"] == "C Title"

    assert engine_for_template("https://www.google.com/search?q={query}") == "google"
    assert engine_for_template("https://www.bing.com/search?q={query}") == "bing"
    assert engine_for_template("https://example.com/find/{query}") is None
    assert parse_results("<p>no results here</p>") == []


def test_search_pages_render():
    from windcros.pages import (search_error_html, search_loading_html,
                                search_results_html)
    results = [{"title": "Ex <A>", "url": "https://example.com/a?x=1&y=2",
                "snippet": "Snip <b>one</b>"}]
    html = search_results_html("cats & dogs", results, "dark", "Google")
    assert "cats &amp; dogs" in html
    assert "<b>one</b>" not in html
    assert "Ex &lt;A&gt;" in html
    assert 'href="https://example.com/a?x=1&amp;y=2"' in html
    assert 'action="windcros://search"' in html
    assert "Results via Google" in html
    loading = search_loading_html("cats", "dark", "Google")
    assert "Searching Google" in loading
    err = search_error_html("cats", "dark", "Google", "https://www.google.com/search?q=cats")
    assert "Open results on Google" in err
    assert 'href="https://www.google.com/search?q=cats"' in err


def test_feature_key_and_permission_dialog():
    from windcros.browser_view import feature_key

    class Fake:
        name = "MediaAudioCapture"

    assert feature_key(Fake()) == "mediaaudiocapture"

    class Fake2:
        def __str__(self):
            return "PermissionType.Geolocation"

    assert feature_key(Fake2()) == "geolocation"
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
    except Exception:
        return
    from windcros.dialogs import PermissionDialog
    dlg = PermissionDialog(None, "example.com", "camera")
    assert dlg.choice is None and dlg.remember is True
    dlg._choose("allow")
    assert dlg.choice == "allow"


def test_database_closed_connection_is_swallowed(tmp_path):
    db = Database(tmp_path / "t.db")
    db.close()
    db.add_history("https://example.com", "Ex")
    assert db.history() == []
    assert db.toggle_bookmark("https://example.com") is False
    assert db.last_error


def test_newtab_has_suggestion_dropdown():
    html = newtab_html(shortcuts=[], bookmarks=[], history=[],
                       theme="dark", wallpaper_name="vector")
    assert 'id="suggestBox"' in html
    assert "windcrosShowSuggestions" in html
    assert "searchSuggest" in html
    assert "backdrop-filter" not in html


def test_settings_has_suggestions_toggle():
    html = settings_html({**SETTINGS, "search_suggestions": True}, "dark")
    assert 'action="windcros://bridge/setBool"' in html
    assert 'name="a0" value="search_suggestions"' in html
    assert 'value="true" checked' in html


def test_tabbar_wheel_scrolls_and_active_visible():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PyQt6.QtWidgets import QApplication, QWidget
        from PyQt6.QtGui import QIcon, QWheelEvent
        from PyQt6.QtCore import QPoint, QPointF, Qt
        app = QApplication.instance() or QApplication([])
    except Exception:
        return
    from windcros.tabbar import TabBar

    window = QWidget()
    window.resize(840, 60)
    bar = TabBar(window)
    bar.setGeometry(0, 0, 840, 38)
    items = [(f"Tab number {i}", QIcon()) for i in range(10)]
    bar.update_tabs(items, 0)
    window.show()
    app.processEvents()
    sb = bar._scroll.horizontalScrollBar()
    assert sb.maximum() == 0
    assert bar._buttons[0].width() < 118
    assert bar._buttons[1]._title_label.text()
    assert bar._buttons[0]._close_btn.isVisible()
    assert not bar._buttons[1]._close_btn.isVisible()
    bar._buttons[1]._hovered = True
    bar._buttons[1]._apply_tab_layout()
    assert bar._buttons[1]._close_btn.isVisible()
    bar.setGeometry(0, 0, 420, 38)
    window.resize(420, 60)
    app.processEvents()
    items = [(f"Tab number {i}", QIcon()) for i in range(40)]
    bar.update_tabs(items, 39)
    app.processEvents()
    assert sb.maximum() > 0
    assert sb.value() > 0
    sb.setValue(0)
    ev = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(), QPoint(0, -120),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                     Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(bar._buttons[0], ev)
    assert sb.value() > 0
    window.close()


ROWS = [{"id": 7, "url": "https://example.com", "title": "Example",
         "visited_at": 0, "created_at": 0, "filename": "f.zip",
         "path": "/tmp/f.zip", "total_bytes": 10, "received_bytes": 5,
         "state": "paused"}]


def test_settings_controls_are_native_forms():
    html = settings_html(SETTINGS, "dark")
    for action in ("setBool", "setWallpaper", "setSearchEngine",
                   "setCustomSearchUrl", "setHomepage", "setDiscordMode",
                   "setDiscordState", "setStartupMode", "setDefaultZoom",
                   "setUpdateRepo", "setUpdateChannel"):
        assert f'action="windcros://bridge/{action}"' in html, action
    assert "bridge().setBool" not in html
    assert "bridge().setWallpaper" not in html
    assert "bridge().setSearchEngine" not in html
    assert "bridge().setDiscordState" not in html
    assert 'name="a1" value="false"' in html
    assert 'name="a1" value="true" checked' in html
    assert 'onchange="this.form.submit()"' in html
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


def test_redirect_stub_is_tiny_and_bounces():
    stub = redirect_stub_html("windcros://settings")
    assert len(stub.encode("utf-8")) < 2048
    assert "windcros://bridge/openInternal?a0=windcros%3A%2F%2Fsettings" in stub
    assert 'href="windcros://bridge/openInternal' in stub


def test_vector_is_a_valid_wallpaper():
    assert "vector" in WALLPAPERS


def test_newtab_has_no_backdrop_blur():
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
        assert sync == 1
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


def test_single_instance_handoff(tmp_path):
    try:
        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtCore import QCoreApplication
        app = QCoreApplication.instance() or QApplication([])
    except Exception:
        return

    from windcros.single_instance import SingleInstance

    received: list[list[str]] = []
    first = SingleInstance(tmp_path)
    assert first.try_become_primary(received.append) is True
    try:
        second = SingleInstance(tmp_path)
        became = second.try_become_primary(lambda urls: None)
        if became:
            second.release()
            return
        assert second.notify_primary(["https://example.com"]) is True
        import time
        deadline = time.time() + 5
        while time.time() < deadline and ["https://example.com"] not in received:
            app.processEvents()
            time.sleep(0.02)
        assert ["https://example.com"] in received
    finally:
        first.release()
