"""Persistent JSON settings for Windcros."""
from __future__ import annotations

import json
import threading
from copy import deepcopy
from pathlib import Path

from .paths import config_dir, default_download_dir

DEFAULT_SHORTCUTS = [
    {"name": "YouTube", "url": "https://www.youtube.com"},
    {"name": "Google", "url": "https://www.google.com"},
    {"name": "GitHub", "url": "https://github.com"},
    {"name": "Discord", "url": "https://discord.com"},
    {"name": "Reddit", "url": "https://www.reddit.com"},
]

SEARCH_ENGINES = {
    "google": "https://www.google.com/search?q={query}",
    "duckduckgo": "https://duckduckgo.com/?q={query}",
    "bing": "https://www.bing.com/search?q={query}",
    "brave": "https://search.brave.com/search?q={query}",
}

DEFAULTS: dict = {
    "theme": "dark",  # dark | light | system
    "search_engine": "google",
    "custom_search_url": "",
    "homepage": "windcros://newtab",
    "download_dir": "",
    "restore_session": True,
    "wallpaper": "vector",  # vector (follows theme) | gradient | sunset|ocean|forest|aurora
    "custom_wallpaper": "",
    "_wallpaper_vector_migrated": False,
    "_wallpaper_vector_migrated_v2": False,
    "_gpu_default_migrated_v3": False,
    "show_bookmarks_bar": False,
    "disable_gpu": True,
    "block_third_party_cookies": False,
    "enable_javascript": True,
    "hardware_acceleration": True,
    "startup_mode": "homepage",  # homepage | newtab (ignored when restoring a session)
    "default_zoom": 100,
    "ask_download_location": False,
    "block_images": False,
    "storage_notifications": True,
    "discord_rpc_enabled": False,
    "update_repo": "Samiyyan/windcros",
    "auto_check_updates": True,
    "update_channel": "stable",  # stable | all (incl. pre-releases)
    "last_seen_release_tag": "",
    "dismissed_release_tag": "",
    "discord_decided": False,
    "discord_show_title": True,
    "discord_show_domain": False,
    "discord_show_elapsed": True,
    "discord_mode": "current_page",  # current_page | generic
    "discord_custom_state": "",
    "shortcuts": deepcopy(DEFAULT_SHORTCUTS),
    "session": {"tabs": [], "active": 0},
}


class Settings:
    """Thread-safe JSON-backed settings store with sensible defaults."""

    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path else config_dir() / "settings.json"
        self._lock = threading.RLock()
        self._data: dict = deepcopy(DEFAULTS)
        self._download_dir_cache: Path | None = None
        self.load()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> None:
        with self._lock:
            if self._path.exists():
                try:
                    stored = json.loads(self._path.read_text(encoding="utf-8"))
                    if isinstance(stored, dict):
                        merged = deepcopy(DEFAULTS)
                        merged.update(stored)
                        self._data = merged
                        # One-time migrations: installs from before the Vector
                        # default keep showing it instead of the old photo/
                        # gradient defaults. v2 uses a fresh flag because v1
                        # already ran (and was overwritten) on some installs.
                        if not self._data.get("_wallpaper_vector_migrated"):
                            if self._data.get("wallpaper") in ("sunset", "gradient"):
                                self._data["wallpaper"] = "vector"
                            self._data["_wallpaper_vector_migrated"] = True
                        if not self._data.get("_wallpaper_vector_migrated_v2"):
                            if self._data.get("wallpaper") in ("sunset", "gradient"):
                                self._data["wallpaper"] = "vector"
                            self._data["_wallpaper_vector_migrated_v2"] = True
                        # GPU acceleration off by default: Chromium's GPU
                        # process crash-loops on virtualized/old drivers
                        # ("Failed to create GLES3 context"), eating CPU.
                        if not self._data.get("_gpu_default_migrated_v3"):
                            self._data["disable_gpu"] = True
                            self._data["_gpu_default_migrated_v3"] = True
                except (OSError, ValueError):
                    pass  # corrupt settings fall back to defaults, never crash

    def save(self) -> None:
        with self._lock:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self._path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
                tmp.replace(self._path)
            except OSError:
                pass

    def get(self, key: str, default=None):
        with self._lock:
            return self._data.get(key, deepcopy(DEFAULTS.get(key, default)))

    def set(self, key: str, value) -> None:
        with self._lock:
            self._data[key] = value
            if key == "download_dir":
                self._download_dir_cache = None
        self.save()

    def update(self, values: dict) -> None:
        with self._lock:
            self._data.update(values)
            if "download_dir" in values:
                self._download_dir_cache = None
        self.save()

    @property
    def download_dir(self) -> Path:
        # Cached: this is consulted for every download request and used to
        # mkdir() on each access.
        if self._download_dir_cache is not None:
            return self._download_dir_cache
        raw = self.get("download_dir") or ""
        path = Path(raw) if raw else default_download_dir()
        path.mkdir(parents=True, exist_ok=True)
        self._download_dir_cache = path
        return path

    @property
    def search_template(self) -> str:
        if self.get("search_engine") == "custom" and self.get("custom_search_url"):
            return self.get("custom_search_url")
        return SEARCH_ENGINES.get(self.get("search_engine", "google"), SEARCH_ENGINES["google"])
