"""Windcros — a modern open-source desktop web browser."""
import sys
from pathlib import Path


def _read_version() -> str:
    """Single source of truth is the repo-root VERSION file (bundled into
    frozen builds at _MEIPASS/VERSION by windcros.spec)."""
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "VERSION")
    here = Path(__file__).resolve()
    candidates += [parent / "VERSION" for parent in here.parents[:4]]
    candidates.append(Path.cwd() / "VERSION")
    for candidate in candidates:
        try:
            text = candidate.read_text(encoding="utf-8").strip().splitlines()[0].strip()
        except (OSError, IndexError):
            continue
        if text and text[0].isdigit():
            return text
    return "2.1.0"  # fallback only if VERSION file is somehow missing


__version__ = _read_version()
__app_name__ = "Windcros"
