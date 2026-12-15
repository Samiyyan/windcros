"""Filesystem paths for Windcros (dev layout and PyInstaller-frozen layout)."""
from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path


def _project_root() -> Path:
    here = Path(__file__).resolve()
    for parent in [here.parent, *here.parents]:
        if (parent / "assets" / "logo.png").exists() or (parent / "assets").is_dir():
            return parent
    return here.parent.parent.parent


def resource_path(*parts: str) -> Path:
    """Resolve a bundled resource, honoring PyInstaller's _MEIPASS."""
    frozen_root = getattr(sys, "_MEIPASS", None)
    candidates = []
    if frozen_root:
        candidates.append(Path(frozen_root).joinpath(*parts))
        candidates.append(Path(frozen_root) / "assets" / Path(*parts).name if parts else Path(frozen_root))
    candidates.append(_project_root().joinpath(*parts))
    candidates.append(_project_root() / "assets" / Path(*parts).name if parts else _project_root())
    # src/main.py layout: package lives in <root>/src/windcros
    candidates.append(Path(__file__).resolve().parent.parent.parent.joinpath(*parts))
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


@lru_cache(maxsize=1)
def _assets_dir_cached() -> Path:
    for candidate in (resource_path("assets"), _project_root() / "assets"):
        if candidate.is_dir():
            return candidate
    return _project_root() / "assets"


def assets_dir() -> Path:
    # Cached: internal-page rendering (every reload/tab) used to stat
    # several candidate paths per call.
    return _assets_dir_cached()


def app_data_dir() -> Path:
    """Per-user writable data directory (browser profile, DB, settings).

    WINDCROS_DATA_DIR overrides the location — smoke scripts/tests use it
    to run against a throwaway profile instead of mutating the real one
    (register §J).
    """
    override = os.environ.get("WINDCROS_DATA_DIR")
    if override:
        path = Path(override)
        path.mkdir(parents=True, exist_ok=True)
        return path
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    path = base / "Windcros"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_dir() -> Path:
    path = app_data_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_download_dir() -> Path:
    path = Path.home() / "Downloads" / "Windcros"
    path.mkdir(parents=True, exist_ok=True)
    return path
