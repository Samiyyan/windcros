"""SQLite storage for history, bookmarks and download records."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from .paths import app_data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    title TEXT DEFAULT '',
    visited_at REAL NOT NULL,
    visit_count INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS bookmarks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    title TEXT DEFAULT '',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS downloads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT DEFAULT '', filename TEXT DEFAULT '', path TEXT DEFAULT '',
    total_bytes INTEGER DEFAULT -1, received_bytes INTEGER DEFAULT 0,
    state TEXT DEFAULT 'in_progress', started_at REAL NOT NULL
);
"""


class Database:
    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path else app_data_dir() / "windcros.db"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.last_error: str = ""
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            try:
                self._conn.execute("PRAGMA journal_mode=WAL")
                self._conn.execute("PRAGMA synchronous=NORMAL")
                self._conn.execute("PRAGMA temp_store=MEMORY")
                self._conn.executescript(SCHEMA)
                self._conn.commit()
            except sqlite3.Error as exc:
                self.last_error = str(exc)

    def _guard(self, func, default=None):
        """Run func(conn) under lock; swallow sqlite errors into last_error."""
        with self._lock:
            try:
                result = func(self._conn)
                self.last_error = ""
                return result
            except sqlite3.Error as exc:
                self.last_error = str(exc)
                try:
                    self._conn.rollback()
                except sqlite3.Error:
                    pass
                return default

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass

    def add_history(self, url: str, title: str = "") -> None:
        if not url or not url.startswith(("http://", "https://")):
            return
        now = time.time()

        def _do(conn):
            conn.execute(
                "INSERT INTO history(url,title,visited_at,visit_count) VALUES(?,?,?,1) "
                "ON CONFLICT(url) DO UPDATE SET title=excluded.title, "
                "visited_at=excluded.visited_at, visit_count=visit_count+1",
                (url, title or url, now),
            )
            conn.commit()

        self._guard(_do)

    def history(self, limit: int = 500, query: str = "") -> list[dict]:
        def _do(conn):
            if query:
                rows = conn.execute(
                    "SELECT * FROM history WHERE url LIKE ? OR title LIKE ? "
                    "ORDER BY visited_at DESC LIMIT ?", (f"%{query}%", f"%{query}%", limit))
            else:
                rows = conn.execute(
                    "SELECT * FROM history ORDER BY visited_at DESC LIMIT ?", (limit,))
            return [dict(r) for r in rows.fetchall()]

        return self._guard(_do, []) or []

    def delete_history(self, entry_id: int) -> None:
        def _do(conn):
            conn.execute("DELETE FROM history WHERE id=?", (entry_id,))
            conn.commit()

        self._guard(_do)

    def clear_history(self) -> None:
        def _do(conn):
            conn.execute("DELETE FROM history")
            conn.commit()

        self._guard(_do)

    def toggle_bookmark(self, url: str, title: str = "") -> bool:
        """Add if missing (returns True), remove if present (returns False)."""
        if not url.startswith(("http://", "https://")):
            return False

        def _do(conn):
            exists = conn.execute("SELECT id FROM bookmarks WHERE url=?", (url,)).fetchone()
            if exists:
                conn.execute("DELETE FROM bookmarks WHERE url=?", (url,))
                conn.commit()
                return False
            conn.execute(
                "INSERT INTO bookmarks(url,title,created_at) VALUES(?,?,?)",
                (url, title or url, time.time()))
            conn.commit()
            return True

        result = self._guard(_do, False)
        return bool(result)

    def is_bookmarked(self, url: str) -> bool:
        def _do(conn):
            return conn.execute(
                "SELECT 1 FROM bookmarks WHERE url=?", (url,)).fetchone() is not None

        return bool(self._guard(_do, False))

    def bookmarks(self) -> list[dict]:
        def _do(conn):
            rows = conn.execute("SELECT * FROM bookmarks ORDER BY title COLLATE NOCASE")
            return [dict(r) for r in rows.fetchall()]

        return self._guard(_do, []) or []

    def delete_bookmark(self, bookmark_id: int) -> None:
        def _do(conn):
            conn.execute("DELETE FROM bookmarks WHERE id=?", (bookmark_id,))
            conn.commit()

        self._guard(_do)

    def add_download(self, url: str, filename: str, path: str, total: int = -1) -> int:
        def _do(conn):
            cur = conn.execute(
                "INSERT INTO downloads(url,filename,path,total_bytes,received_bytes,state,started_at) "
                "VALUES(?,?,?,?,0,'in_progress',?)",
                (url, filename, path, total, time.time()))
            conn.commit()
            return int(cur.lastrowid)

        result = self._guard(_do, -1)
        return int(result) if result is not None else -1

    def update_download(self, download_id: int, received: int, total: int, state: str) -> None:
        def _do(conn):
            conn.execute(
                "UPDATE downloads SET received_bytes=?, total_bytes=?, state=? WHERE id=?",
                (received, total, state, download_id))
            conn.commit()

        self._guard(_do)

    def active_download_count(self) -> int:
        def _do(conn):
            row = conn.execute(
                "SELECT COUNT(*) FROM downloads WHERE state IN ('in_progress','paused')").fetchone()
            return int(row[0]) if row else 0

        return int(self._guard(_do, 0) or 0)

    def downloads(self, limit: int = 200) -> list[dict]:
        def _do(conn):
            rows = conn.execute(
                "SELECT * FROM downloads ORDER BY started_at DESC LIMIT ?", (limit,))
            return [dict(r) for r in rows.fetchall()]

        return self._guard(_do, []) or []

    def delete_download(self, download_id: int) -> None:
        def _do(conn):
            conn.execute("DELETE FROM downloads WHERE id=?", (download_id,))
            conn.commit()

        self._guard(_do)

    def clear_downloads(self) -> None:
        def _do(conn):
            conn.execute("DELETE FROM downloads")
            conn.commit()

        self._guard(_do)

    def clear_all_browsing_data(self) -> None:
        self.clear_history()
        self.clear_downloads()
