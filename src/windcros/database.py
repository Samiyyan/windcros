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
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            # WAL + NORMAL sync: history/download writes happen on the UI
            # thread (every page load, every download-progress tick);
            # the default rollback journal + FULL sync fsyncs per commit
            # and was a steady source of UI stutter. WAL is safe here
            # (single process) and commits become near-free.
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA temp_store=MEMORY")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- history ---------------------------------------------------------
    def add_history(self, url: str, title: str = "") -> None:
        if not url or not url.startswith(("http://", "https://")):
            return
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT INTO history(url,title,visited_at,visit_count) VALUES(?,?,?,1) "
                "ON CONFLICT(url) DO UPDATE SET title=excluded.title, "
                "visited_at=excluded.visited_at, visit_count=visit_count+1",
                (url, title or url, now),
            )
            self._conn.commit()

    def history(self, limit: int = 500, query: str = "") -> list[dict]:
        with self._lock:
            if query:
                rows = self._conn.execute(
                    "SELECT * FROM history WHERE url LIKE ? OR title LIKE ? "
                    "ORDER BY visited_at DESC LIMIT ?", (f"%{query}%", f"%{query}%", limit))
            else:
                rows = self._conn.execute(
                    "SELECT * FROM history ORDER BY visited_at DESC LIMIT ?", (limit,))
            return [dict(r) for r in rows.fetchall()]

    def delete_history(self, entry_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM history WHERE id=?", (entry_id,))
            self._conn.commit()

    def clear_history(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM history")
            self._conn.commit()

    # -- bookmarks -------------------------------------------------------
    def toggle_bookmark(self, url: str, title: str = "") -> bool:
        """Add if missing (returns True), remove if present (returns False)."""
        if not url.startswith(("http://", "https://")):
            return False
        with self._lock:
            exists = self._conn.execute("SELECT id FROM bookmarks WHERE url=?", (url,)).fetchone()
            if exists:
                self._conn.execute("DELETE FROM bookmarks WHERE url=?", (url,))
                self._conn.commit()
                return False
            self._conn.execute(
                "INSERT INTO bookmarks(url,title,created_at) VALUES(?,?,?)",
                (url, title or url, time.time()))
            self._conn.commit()
            return True

    def is_bookmarked(self, url: str) -> bool:
        with self._lock:
            return self._conn.execute(
                "SELECT 1 FROM bookmarks WHERE url=?", (url,)).fetchone() is not None

    def bookmarks(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM bookmarks ORDER BY title COLLATE NOCASE")
            return [dict(r) for r in rows.fetchall()]

    def delete_bookmark(self, bookmark_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM bookmarks WHERE id=?", (bookmark_id,))
            self._conn.commit()

    # -- downloads -------------------------------------------------------
    def add_download(self, url: str, filename: str, path: str, total: int = -1) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO downloads(url,filename,path,total_bytes,received_bytes,state,started_at) "
                "VALUES(?,?,?,?,0,'in_progress',?)",
                (url, filename, path, total, time.time()))
            self._conn.commit()
            return int(cur.lastrowid)

    def update_download(self, download_id: int, received: int, total: int, state: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE downloads SET received_bytes=?, total_bytes=?, state=? WHERE id=?",
                (received, total, state, download_id))
            self._conn.commit()

    def active_download_count(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM downloads WHERE state IN ('in_progress','paused')").fetchone()
            return int(row[0]) if row else 0

    def downloads(self, limit: int = 200) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM downloads ORDER BY started_at DESC LIMIT ?", (limit,))
            return [dict(r) for r in rows.fetchall()]

    def delete_download(self, download_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM downloads WHERE id=?", (download_id,))
            self._conn.commit()

    def clear_downloads(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM downloads")
            self._conn.commit()

    def clear_all_browsing_data(self) -> None:
        self.clear_history()
        self.clear_downloads()
