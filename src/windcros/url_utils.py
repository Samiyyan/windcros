"""URL normalisation and search-engine helpers (pure stdlib, unit-testable)."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote, urlparse

from .settings import SEARCH_ENGINES

INTERNAL_HOSTS = {"newtab", "history", "bookmarks", "downloads", "settings", "help", "search", ""}
_DOMAIN_RE = re.compile(r"^(localhost|[\w-]+(\.[\w-]+)+)(:\d+)?(/.*)?$", re.IGNORECASE)
_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")


def _file_uri_for_path(text: str) -> str | None:
    """Convert a local filesystem path to a file:// URI, or None.

    Handles Windows drive paths (C:\\...), UNC shares (\\\\server\\...),
    ~/... home-relative paths and existing relative paths with
    separators. Runs before the search fallback so local files are
    never sent to a search engine.
    """
    candidate = text.strip()
    if not candidate:
        return None
    is_drive = bool(_DRIVE_RE.match(candidate))
    is_unc = candidate.startswith("\\\\")
    is_home = candidate == "~" or candidate.startswith(("~/", "~\\"))
    if is_drive:
        return "file:///" + quote(candidate.replace("\\", "/"), safe="/:")
    if is_unc:
        return "file:" + quote(candidate.replace("\\", "/"), safe="/:")
    if is_home:
        try:
            return Path(candidate).expanduser().as_uri()
        except (ValueError, RuntimeError):
            return None
    if "/" in candidate or "\\" in candidate:
        try:
            path = Path(candidate).expanduser()
            if path.exists():
                return path.resolve().as_uri()
        except (OSError, ValueError, RuntimeError):
            return None
    return None


def _normalize_file_url(text: str) -> str:
    """Normalise file: variants (file:/x, file:C:/x, file:\\\\x) to file:///."""
    rest = text[len("file:"):]
    if rest.startswith("//"):
        after = rest[2:]
        if _DRIVE_RE.match(after):
            return "file:///" + after.replace("\\", "/")
        return text
    rest = rest.replace("\\", "/")
    if rest.startswith("/"):
        return "file://" + rest
    return "file:///" + rest


def is_internal(url: str) -> bool:
    return url.startswith("windcros://")


def looks_like_url(text: str) -> bool:
    text = text.strip()
    if not text:
        return False
    if text.lower().startswith("file:") or _DRIVE_RE.match(text) or text.startswith("\\\\"):
        return True
    if " " in text:
        return False
    if text.startswith(("http://", "https://", "windcros://")):
        return True
    return bool(_DOMAIN_RE.match(text))


def normalize_input(text: str, search_template: str | None = None) -> str:
    """Turn address-bar/search-box text into a navigable URL."""
    text = text.strip()
    if not text:
        return "windcros://newtab"
    if is_internal(text):
        parsed = urlparse(text)
        host = parsed.hostname or "newtab"
        base = f"windcros://{host}" if host else "windcros://newtab"
        return f"{base}?{parsed.query}" if parsed.query else base
    if text.startswith(("http://", "https://")):
        return text
    if text.lower().startswith("file:"):
        return _normalize_file_url(text)
    file_uri = _file_uri_for_path(text)
    if file_uri:
        return file_uri
    if text.startswith("about:"):
        return "windcros://newtab"
    if looks_like_url(text):
        if text.startswith("localhost") or text.startswith("127."):
            return f"http://{text}"
        return f"https://{text}"
    template = search_template or SEARCH_ENGINES["google"]
    low = template.lower()
    if any(s in low for s in ("google.com/search", "bing.com/search",
                               "duckduckgo.com", "search.brave.com")):
        return "windcros://search?q=" + quote(text, safe="")
    return template.replace("{query}", quote(text, safe=""))


def domain_of(url: str) -> str:
    try:
        return urlparse(url).hostname or ""
    except ValueError:
        return ""


def favicon_url(url: str) -> str:
    domain = domain_of(url)
    if not domain:
        return ""
    return f"https://www.google.com/s2/favicons?domain={quote(domain)}&sz=64"


def human_bytes(n: int) -> str:
    if n < 0:
        return "Unknown size"
    value = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{n} B"
