"""URL normalisation and search-engine helpers (pure stdlib, unit-testable)."""
from __future__ import annotations

import re
from urllib.parse import quote, urlparse

from .settings import SEARCH_ENGINES

INTERNAL_HOSTS = {"newtab", "history", "bookmarks", "downloads", "settings", "help", ""}
_DOMAIN_RE = re.compile(r"^(localhost|[\w-]+(\.[\w-]+)+)(:\d+)?(/.*)?$", re.IGNORECASE)


def is_internal(url: str) -> bool:
    return url.startswith("windcros://")


def looks_like_url(text: str) -> bool:
    text = text.strip()
    if not text or " " in text:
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
        host = urlparse(text).hostname or "newtab"
        return f"windcros://{host}" if host else "windcros://newtab"
    if text.startswith(("http://", "https://")):
        return text
    if text.startswith("about:"):
        return "windcros://newtab"
    if looks_like_url(text):
        if text.startswith("localhost") or text.startswith("127."):
            return f"http://{text}"
        return f"https://{text}"
    template = search_template or SEARCH_ENGINES["google"]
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
