"""Discord Rich Presence integration (optional, off by default).

Uses `pypresence` to talk to the Discord client over its local IPC
socket. Everything is best-effort: if Discord isn't running (or pypresence
is unavailable) presence updates silently do nothing and can never break
browsing. Activity construction is pure and unit-tested; privacy options
(show title / show domain / elapsed timer) live in Settings.
"""
from __future__ import annotations

import time

DISCORD_APP_ID = "1581973596123697154"

_MAX_LEN = 120  # Discord caps details/state at 128 bytes; stay safely under.


def _clip(text: str) -> str:
    text = " ".join(str(text or "").split())
    return text[:_MAX_LEN]


def build_activity(settings, title: str, url: str, *, start_ts: float) -> dict | None:
    """Build the pypresence activity payload, or None when disabled."""
    if not settings.get("discord_rpc_enabled", False):
        return None

    custom_state = _clip(settings.get("discord_custom_state", "") or "")
    mode = settings.get("discord_mode", "current_page")
    is_internal = (url or "").startswith("windcros://")

    if mode == "generic":
        details = "Windcros"
        state = custom_state or "is running"
    elif is_internal:
        host = (url.split("://", 1)[-1] if "://" in url else "")
        labels = {"newtab": "New Tab", "history": "History", "bookmarks": "Bookmarks",
                  "downloads": "Downloads", "settings": "Settings", "help": "Help"}
        details = labels.get(host, "Windcros")
        state = custom_state or "Explore without boundaries."
    else:
        if settings.get("discord_show_title", True) and title:
            details = _clip(title)
        else:
            details = "Browsing the web"
        state = custom_state
        if not state and settings.get("discord_show_domain", False):
            from .url_utils import domain_of
            state = domain_of(url) or "Windcros"
        if not state:
            state = "Windcros"

    activity: dict = {
        "details": _clip(details) or "Windcros",
        "large_image": "windcros",
        "large_text": "Windcros",
    }
    if state:
        activity["state"] = _clip(state)
    if settings.get("discord_show_elapsed", True):
        activity["start"] = int(start_ts)
    return activity


class DiscordRPCManager:
    """Failure-proof wrapper around pypresence.Presence.

    All Discord IPC runs on a single background worker thread (coalescing
    to the latest activity), so a slow/blocked Discord client can never
    stall the browser UI — button clicks included.
    """

    def __init__(self, settings, client_id: str = DISCORD_APP_ID):
        self._settings = settings
        self._client_id = client_id
        self._presence = None
        self._next_retry = 0.0
        self.start_ts = time.time()
        self._cond = __import__("threading").Condition()
        self._pending = "__UNSET__"
        self._thread = None
        self._closed = False

    # -- worker ---------------------------------------------------------------
    def _ensure_worker(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            import threading
            self._thread = threading.Thread(target=self._worker_loop, daemon=True,
                                            name="windcros-discord-rpc")
            self._thread.start()

    def _worker_loop(self) -> None:
        while True:
            with self._cond:
                while self._pending == "__UNSET__" and not self._closed:
                    self._cond.wait()
                activity = self._pending
                self._pending = "__UNSET__"
                if self._closed:
                    break
            try:
                self._apply(activity)
            except Exception:
                pass

    def _apply(self, activity) -> None:
        if activity is None:
            self._disconnect_now()
            return
        if not self._connect():
            return
        try:
            self._presence.update(**activity)
        except Exception:
            self._presence = None
            self._next_retry = time.time() + 30

    # -- connection lifecycle ----------------------------------------------
    def _connect(self) -> bool:
        if self._presence is not None:
            return True
        now = time.time()
        if now < self._next_retry:
            return False
        try:
            from pypresence import Presence
            presence = Presence(self._client_id)
            presence.connect()
            self._presence = presence
            return True
        except Exception:
            self._presence = None
            self._next_retry = now + 30  # don't hammer a missing Discord client
            return False

    def _disconnect_now(self) -> None:
        if self._presence is not None:
            try:
                self._presence.clear()
            except Exception:
                pass
            try:
                self._presence.close()
            except Exception:
                pass
            self._presence = None

    def disconnect(self) -> None:
        """Queue a disconnect on the worker (never blocks the caller)."""
        self._enqueue(None)

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._pending = None
            self._cond.notify_all()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)
        self._disconnect_now()

    # -- updates -------------------------------------------------------------
    def _enqueue(self, activity) -> None:
        if self._closed:
            return
        self._ensure_worker()
        with self._cond:
            self._pending = activity  # coalesce: only the latest matters
            self._cond.notify()

    def update(self, activity: dict | None) -> None:
        # Disabled/no-op case: don't wake the worker thread on every tab
        # or title change just to disconnect a connection that never
        # existed (this runs on the UI thread's hot paths).
        if activity is None and self._presence is None and self._pending == "__UNSET__":
            return
        self._enqueue(activity)

    def update_for_page(self, title: str, url: str) -> None:
        self.update(build_activity(self._settings, title, url, start_ts=self.start_ts))
