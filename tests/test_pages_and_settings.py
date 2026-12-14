import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from windcros.pages import (bookmarks_html, downloads_html, error_html, history_html,
                            newtab_html, settings_html)
from windcros.settings import SEARCH_ENGINES, Settings


def test_newtab_contains_brand_and_shortcuts():
    html = newtab_html(
        shortcuts=[{"name": "YouTube", "url": "https://www.youtube.com"}],
        bookmarks=[], history=[], theme="dark", wallpaper_name="sunset")
    assert "Windcros" in html
    assert "Explore without boundaries." in html
    assert "https://www.youtube.com" in html
    assert "windcros://assets/logo.png" in html
    assert "quick-actions" in html
    assert "windcros://bookmarks" in html and "windcros://settings" in html
    assert "clockText" in html
    assert "windcros://bridge/" in html


def test_newtab_system_mode_marked_selected():
    html = newtab_html(shortcuts=[], bookmarks=[], history=[], theme="dark",
                       wallpaper_name="gradient", theme_mode="system")
    assert 'data-mode="system" class="active"' in html
    assert 'id="themeMenu"' in html


def test_newtab_designed_light_theme_is_light():
    html = newtab_html(shortcuts=[], bookmarks=[], history=[], theme="light",
                       wallpaper_name="gradient")
    # designed light background: white gradient, dark foreground text, no photo
    assert "#17203f" in html
    assert "linear-gradient(155deg,#ffffff" in html
    assert "wallpapers/sunset.svg" not in html


def test_newtab_has_no_emoji_or_secure_badge():
    html = newtab_html(shortcuts=[], bookmarks=[], history=[], theme="dark",
                       wallpaper_name="gradient", theme_mode="dark")
    for ch in "⚡🛡🧭☀☾⌕☆↺":
        assert ch not in html, ch
    assert "Your browsing is secure" not in html


def test_newtab_escapes_html():
    html = newtab_html(
        shortcuts=[{"name": "<script>alert(1)</script>", "url": "https://x.example"}],
        bookmarks=[], history=[], theme="dark", wallpaper_name="sunset")
    assert "<script>alert(1)</script>" not in html


def test_internal_pages_render():
    rows = [{"id": 1, "url": "https://example.com", "title": "Example", "visited_at": 0, "created_at": 0,
             "filename": "f.zip", "path": "/tmp/f.zip", "total_bytes": 10, "received_bytes": 5, "state": "completed"}]
    assert "Example" in history_html(rows, "dark")
    assert "Example" in bookmarks_html(rows, "dark")
    assert "f.zip" in downloads_html(rows, "dark")
    assert "Can't reach this page" in error_html("https://down.example", "dark")
    assert "Settings" in settings_html({"theme": "dark"}, "dark")


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(path)
    settings.set("theme", "light")
    reloaded = Settings(path)
    assert reloaded.get("theme") == "light"
    assert reloaded.get("search_engine") in SEARCH_ENGINES
    assert reloaded.download_dir.exists()


def test_settings_corrupt_file_falls_back(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{ not json", encoding="utf-8")
    settings = Settings(path)
    assert settings.get("theme") == "dark"
