"""Qt-facing update checker/downloader running on background threads.

Signals are emitted from worker threads; Qt queues them to the UI thread,
so the interface never blocks on network or disk I/O.
"""
from __future__ import annotations

import threading
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from . import updater


class UpdateChecker(QObject):
    update_available = pyqtSignal(dict)
    check_failed = pyqtSignal(str)
    download_progress = pyqtSignal(int)
    download_finished = pyqtSignal(str, str)  # temp path, asset name
    download_failed = pyqtSignal(str)

    @staticmethod
    def _safe_emit(signal, *args) -> None:
        try:
            signal.emit(*args)
        except RuntimeError:
            pass  # checker already deleted during shutdown

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancel_event = threading.Event()

    def check(self, repo: str, include_prereleases: bool) -> None:
        def _run():
            try:
                release = updater.fetch_latest_release(repo, include_prereleases)
            except Exception as exc:  # network, HTTP, JSON — all non-fatal
                self._safe_emit(self.check_failed, str(exc))
                return
            self._safe_emit(self.update_available, release)

        threading.Thread(target=_run, daemon=True, name="windcros-update-check").start()

    def download(self, asset: dict, dest_dir: Path) -> None:
        self._cancel_event = threading.Event()
        cancel_event = self._cancel_event
        dest = Path(dest_dir) / asset["name"]
        last_pct = [-1]

        def _progress(pct: int) -> None:
            if pct >= 0 and pct != last_pct[0]:
                last_pct[0] = pct
                self._safe_emit(self.download_progress, pct)

        def _run():
            try:
                path = updater.download_asset(asset["url"], dest, _progress, cancel_event)
                if not updater.verify_digest(path, asset.get("digest", "")):
                    self._safe_emit(self.download_failed, "Downloaded file failed its SHA-256 checksum.")
                    return
            except InterruptedError:
                self._safe_emit(self.download_failed, "Download cancelled.")
                return
            except Exception as exc:
                self._safe_emit(self.download_failed, str(exc))
                return
            self._safe_emit(self.download_finished, str(path), asset["name"])

        threading.Thread(target=_run, daemon=True, name="windcros-update-download").start()

    def cancel_download(self) -> None:
        self._cancel_event.set()
