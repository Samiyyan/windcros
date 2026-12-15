"""Single-instance enforcement (register §K2).

Two Windcros processes on one Chromium profile fight over the disk
cache lock and can hang/corrupt each other. The first process takes a
QLockFile in the data dir and listens on a local socket; a second
launch forwards its URLs to the running instance (which raises its
window and opens them as tabs) and exits immediately.

Bypass with WINDCROS_ALLOW_MULTIPLE=1 (smoke tests, debugging).
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from PyQt6.QtCore import QCoreApplication, QLockFile, QTimer
from PyQt6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance:
    def __init__(self, lock_dir: Path):
        lock_dir = Path(lock_dir)
        lock_dir.mkdir(parents=True, exist_ok=True)
        self._lock = QLockFile(str(lock_dir / "instance.lock"))
        # A crashed primary shouldn't block launches forever; QLockFile
        # also treats locks of dead PIDs as stale on most platforms.
        self._lock.setStaleLockTime(10000)
        digest = hashlib.sha1(str(lock_dir.resolve()).encode()).hexdigest()[:12]
        self.server_name = f"windcros-single-{digest}"
        self._server: QLocalServer | None = None

    @property
    def is_primary(self) -> bool:
        return self._lock.isLocked()

    def try_become_primary(self, on_message) -> bool:
        """Take the instance lock. on_message(urls: list[str]) is called
        (on the UI thread) when a later launch forwards its URLs."""
        if not self._lock.tryLock(100):
            return False
        QLocalServer.removeServer(self.server_name)
        self._server = QLocalServer()
        if self._server.listen(self.server_name):
            self._server.newConnection.connect(lambda: self._on_connection(on_message))
        # Even if the socket listen failed, holding the lock is what
        # keeps other instances out.
        return True

    def _on_connection(self, on_message) -> None:
        assert self._server is not None
        sock = self._server.nextPendingConnection()
        if sock is None:
            return
        handled = False
        attempts = 0

        def _deliver():
            nonlocal handled, attempts
            if handled:
                return
            try:
                data = bytes(sock.readAll()).decode("utf-8", "ignore")
            except RuntimeError:
                data = ""
            if not data.strip():
                # readyRead/disconnected can fire before the bytes are
                # readable on some platforms — retry briefly.
                attempts += 1
                if attempts < 5:
                    QTimer.singleShot(30, _deliver)
                    return
            handled = True
            try:
                payload = json.loads(data) if data.strip() else {}
            except ValueError:
                payload = {}
            urls = payload.get("urls", []) if isinstance(payload, dict) else []
            urls = [u for u in urls if isinstance(u, str)]
            on_message(urls)
            # ACK so the second instance knows delivery happened before
            # it disconnects (disconnecting first can discard pipe data).
            try:
                sock.write(b"ok")
                sock.flush()
                sock.disconnectFromServer()
            except RuntimeError:
                pass

        sock.readyRead.connect(_deliver)
        sock.disconnected.connect(lambda: QTimer.singleShot(30, _deliver))

    def notify_primary(self, urls: list[str]) -> bool:
        """Forward this launch's URLs to the running instance."""
        sock = QLocalSocket()
        sock.connectToServer(self.server_name)
        if not sock.waitForConnected(2000):
            return False
        sock.write(json.dumps({"urls": list(urls)}).encode("utf-8"))
        sock.flush()
        sock.waitForBytesWritten(200)
        # Wait for the server's ACK before disconnecting — closing first
        # can discard the pipe data. waitFor* calls don't dispatch the
        # server's signals when both ends share a thread (tests), so
        # pump the event loop explicitly while waiting.
        app = QCoreApplication.instance()
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            if sock.bytesAvailable() > 0 or sock.state() != QLocalSocket.LocalSocketState.ConnectedState:
                break
            if app is not None:
                app.processEvents()
            time.sleep(0.005)
            if sock.bytesAvailable() > 0 or sock.state() != QLocalSocket.LocalSocketState.ConnectedState:
                break
        try:
            sock.disconnectFromServer()
        except RuntimeError:
            pass
        return True

    def release(self) -> None:
        if self._server is not None:
            self._server.close()
            QLocalServer.removeServer(self.server_name)
            self._server = None
        if self._lock.isLocked():
            self._lock.unlock()
