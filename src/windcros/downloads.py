"""Download manager built on QWebEngineProfile download requests."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest

from .url_utils import human_bytes


def unique_path(directory: Path, filename: str) -> Path:
    name = Path(filename).name or "download"
    candidate = directory / name
    if not candidate.exists():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    for i in range(1, 10000):
        trial = directory / f"{stem} ({i}){suffix}"
        if not trial.exists():
            return trial
    return directory / f"{stem}-{os.getpid()}{suffix}"


class DownloadManager(QObject):
    changed = pyqtSignal()
    started = pyqtSignal(str)

    def __init__(self, db, settings, parent=None):
        super().__init__(parent)
        self._db = db
        self._settings = settings
        self._requests: dict[int, QWebEngineDownloadRequest] = {}  # db id -> request
        self._progress_last_write: dict[int, float] = {}
        self.ask_callback = None  # callable(filename, dir) -> path | None, set by MainWindow

    # -- incoming downloads ----------------------------------------------
    def handle_request(self, request: QWebEngineDownloadRequest) -> None:
        filename = request.suggestedFileName() or "download"
        directory = self._settings.download_dir
        if self._settings.get("ask_download_location") and self.ask_callback is not None:
            chosen = self.ask_callback(filename, directory)
            if not chosen:
                request.cancel()
                return
            target = Path(chosen)
            directory = target.parent
        else:
            target = unique_path(directory, filename)
        request.setDownloadDirectory(str(directory))
        request.setDownloadFileName(target.name)
        url = request.url().toString()
        total = int(request.totalBytes())
        db_id = self._db.add_download(url, target.name, str(target), total)
        self._requests[db_id] = request
        request.accept()

        def on_progress(received: int, total_: int, _id=db_id):
            # downloadProgress fires many times a second; writing the DB
            # and emitting `changed` (full tray rebuild) per tick stalled
            # the UI during downloads. Throttle to ~4 updates/sec —
            # state changes (pause/complete/cancel) still write instantly.
            now = time.monotonic()
            if now - self._progress_last_write.get(_id, 0.0) < 0.25:
                return
            self._progress_last_write[_id] = now
            self._db.update_download(_id, int(received), int(total_), "in_progress")
            self.changed.emit()

        def on_state(state, _id=db_id, _req=request):
            mapping = {
                QWebEngineDownloadRequest.DownloadState.DownloadCompleted: "completed",
                QWebEngineDownloadRequest.DownloadState.DownloadCancelled: "cancelled",
                QWebEngineDownloadRequest.DownloadState.DownloadInterrupted: "failed",
                QWebEngineDownloadRequest.DownloadState.DownloadInProgress: "in_progress",
                QWebEngineDownloadRequest.DownloadState.DownloadRequested: "in_progress",
            }
            state_str = mapping.get(state, "in_progress")
            if state == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                self._db.update_download(_id, int(_req.receivedBytes()), int(_req.totalBytes()), "completed")
            elif state_str in ("cancelled", "failed"):
                self._db.update_download(_id, int(_req.receivedBytes()), int(_req.totalBytes()), state_str)
            self.changed.emit()

        request.downloadProgress.connect(on_progress)
        request.stateChanged.connect(on_state)
        request.finished.connect(lambda _id=db_id: (self._requests.pop(_id, None),
                                                    self._progress_last_write.pop(_id, None),
                                                    self.changed.emit()))
        self.started.emit(target.name)
        self.changed.emit()

    # -- controls (called from bridge / tray) -----------------------------
    def _request(self, db_id: int):
        return self._requests.get(int(db_id))

    def pause(self, db_id: int) -> None:
        req = self._request(db_id)
        if req is not None and not req.isPaused():
            req.pause()
            self._db.update_download(db_id, int(req.receivedBytes()), int(req.totalBytes()), "paused")
        self.changed.emit()

    def resume(self, db_id: int) -> None:
        req = self._request(db_id)
        if req is not None and req.isPaused():
            req.resume()
            self._db.update_download(db_id, int(req.receivedBytes()), int(req.totalBytes()), "in_progress")
        self.changed.emit()

    def cancel(self, db_id: int) -> None:
        req = self._request(db_id)
        if req is not None:
            req.cancel()
        else:
            self._db.update_download(db_id, 0, -1, "cancelled")
        self.changed.emit()

    def delete_record(self, db_id: int) -> None:
        req = self._request(db_id)
        if req is not None:
            req.cancel()
            self._requests.pop(int(db_id), None)
        self._db.delete_download(int(db_id))
        self.changed.emit()

    def clear_records(self) -> None:
        for req in list(self._requests.values()):
            req.cancel()
        self._requests.clear()
        self._db.clear_downloads()
        self.changed.emit()

    def records(self) -> list[dict]:
        return self._db.downloads()

    def active_count(self) -> int:
        return self._db.active_download_count()

    # -- opening ------------------------------------------------------------
    def open_file(self, db_id: int) -> None:
        for rec in self._db.downloads(limit=1000):
            if rec["id"] == int(db_id) and rec["path"] and Path(rec["path"]).exists():
                open_path(Path(rec["path"]))
                return

    def open_folder(self, db_id: int) -> None:
        for rec in self._db.downloads(limit=1000):
            if rec["id"] == int(db_id) and rec["path"]:
                open_path(Path(rec["path"]).parent)
                return


def open_path(path: Path) -> None:
    path = Path(path)
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # noqa: S606 - user-initiated open
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError:
        pass
