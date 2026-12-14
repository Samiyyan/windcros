import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from windcros.database import Database


def make_db(tmp_path):
    return Database(tmp_path / "test.db")


def test_history_add_search_delete(tmp_path):
    db = make_db(tmp_path)
    db.add_history("https://example.com", "Example")
    db.add_history("https://example.com", "Example Updated")
    rows = db.history()
    assert len(rows) == 1 and rows[0]["title"] == "Example Updated" and rows[0]["visit_count"] == 2
    assert db.history(query="exam")[0]["url"] == "https://example.com"
    db.delete_history(rows[0]["id"])
    assert db.history() == []


def test_history_ignores_internal_pages(tmp_path):
    db = make_db(tmp_path)
    db.add_history("windcros://newtab", "New Tab")
    assert db.history() == []


def test_bookmark_toggle(tmp_path):
    db = make_db(tmp_path)
    assert db.toggle_bookmark("https://a.example", "A") is True
    assert db.is_bookmarked("https://a.example")
    assert db.toggle_bookmark("https://a.example", "A") is False
    assert not db.is_bookmarked("https://a.example")


def test_downloads_lifecycle(tmp_path):
    db = make_db(tmp_path)
    did = db.add_download("https://x.example/f.zip", "f.zip", "/tmp/f.zip", 100)
    db.update_download(did, 50, 100, "completed")
    rows = db.downloads()
    assert rows[0]["state"] == "completed" and rows[0]["received_bytes"] == 50
    db.clear_downloads()
    assert db.downloads() == []
