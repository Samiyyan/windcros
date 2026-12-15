"""Google search suggestions, fetched on a background thread."""
from __future__ import annotations

import json
import threading
import urllib.parse
import urllib.request

from PyQt6.QtCore import QObject, pyqtSignal

SUGGEST_URL = "https://suggestqueries.google.com/complete/search?client=firefox&q="

try:
    from . import __version__ as _VERSION
except Exception:
    _VERSION = "0.0.0"
USER_AGENT = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Windcros/{_VERSION}"
_MAX_SUGGESTIONS = 8
_MAX_LEN = 150


def parse_suggestions(payload: bytes) -> list[str]:
   
    try:
        data = json.loads(payload.decode("utf-8", "ignore"))
    except (ValueError, UnicodeDecodeError):
        return []
    if not isinstance(data, list) or len(data) < 2 or not isinstance(data[1], list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in data[1]:
        if not isinstance(item, str):
            continue
        text = " ".join(item.split())[:_MAX_LEN].strip()
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        out.append(text)
        if len(out) >= _MAX_SUGGESTIONS:
            break
    return out


def fetch_google_suggestions(query: str, timeout: float = 3.0, opener=None) -> list[str]:
   
    query = (query or "").strip()
    if not query:
        return []
    url = SUGGEST_URL + urllib.parse.quote(query, safe="")
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept-Language": "en-US,en;q=0.9",
    })
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(request, timeout=timeout) as response:
            payload = response.read()
    except Exception:
        return []
    return parse_suggestions(payload)


class SuggestionProvider(QObject):
 
    suggestions_ready = pyqtSignal(int, list)

    def fetch(self, seq: int, query: str) -> None:
        def _run():
            suggestions = fetch_google_suggestions(query)
            try:
                self.suggestions_ready.emit(seq, suggestions)
            except RuntimeError:
                pass

        threading.Thread(target=_run, daemon=True,
                         name="windcros-suggest").start()
