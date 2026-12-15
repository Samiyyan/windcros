"""Windcros — a modern open-source desktop web browser."""
import sys
from pathlib import Path


def _read_version() -> str:
    """Read the version from the repo-root VERSION file."""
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
    return "0.0.0"


__version__ = _read_version()
__app_name__ = "Windcros"
