"""Backend search for windcros://search (Google first, Bing fallback)."""
from __future__ import annotations

import base64
import html as html_lib
import re
import threading
import urllib.parse
import urllib.request

from PyQt6.QtCore import QObject, pyqtSignal

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36")
_MAX_RESULTS = 12

ENGINE_LABELS = {
    "google": "Google",
    "bing": "Bing",
    "duckduckgo": "DuckDuckGo",
    "brave": "Brave",
}

_FETCH_URLS = {
    "google": "https://www.google.com/search?q={q}&num=10&udm=14",
    "bing": "https://www.bing.com/search?q={q}&count=10",
    "duckduckgo": "https://html.duckduckgo.com/html/?q={q}",
    "brave": "https://search.brave.com/search?q={q}&source=web",
}

_DIRECT_URLS = {
    "google": "https://www.google.com/search?q={q}",
    "bing": "https://www.bing.com/search?q={q}",
    "duckduckgo": "https://duckduckgo.com/?q={q}",
    "brave": "https://search.brave.com/search?q={q}",
}


def build_search_url(engine: str, query: str) -> str:
    template = _DIRECT_URLS.get(engine, _DIRECT_URLS["google"])
    return template.replace("{q}", urllib.parse.quote(query, safe=""))


def engine_for_template(template: str) -> str | None:
    """Map a search URL template to a fetchable engine key, else None.

    None means the engine is a custom/path-style template we cannot
    fetch+parse — callers fall back to navigating to the template URL
    directly (previous behaviour).
    """
    t = (template or "").lower()
    if "google.com/search" in t:
        return "google"
    if "bing.com/search" in t:
        return "bing"
    if "duckduckgo.com" in t:
        return "duckduckgo"
    if "search.brave.com" in t:
        return "brave"
    return None


def _clean_text(fragment: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fragment, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def _bing_unwrap(href: str) -> str:
    """Decode a Bing ck/a redirect href to its target URL."""
    try:
        params = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        u = (params.get("u") or [""])[0]
        if u.startswith("a1"):
            token = u[2:]
            token += "=" * (-len(token) % 4)
            decoded = base64.urlsafe_b64decode(token).decode("utf-8", "ignore")
            if decoded.startswith("http://") or decoded.startswith("https://"):
                return decoded
    except Exception:
        pass
    return href


def unwrap_url(href: str) -> str:
    """Resolve engine redirect wrappers to the real result URL."""
    href = html_lib.unescape((href or "").strip())
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    parsed = urllib.parse.urlparse(href)
    host = (parsed.hostname or "").lower()
    if host.endswith("duckduckgo.com") and parsed.path.startswith("/l/"):
        target = (urllib.parse.parse_qs(parsed.query).get("uddg") or [""])[0]
        if target:
            return urllib.parse.unquote(target)
    if host.endswith("bing.com") and parsed.path.startswith("/ck/a"):
        return _bing_unwrap(href)
    if parsed.path == "/url":
        target = (urllib.parse.parse_qs(parsed.query).get("q") or [""])[0]
        if target:
            return urllib.parse.unquote(target)
    return href


_INTERNAL_HOSTS = ("google.com", "bing.com", "duckduckgo.com", "brave.com")


def _is_internal_result(url: str) -> bool:
    if not url.startswith(("http://", "https://")):
        return True
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in _INTERNAL_HOSTS)


_ANCHOR_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
_HREF_RE = re.compile(r"""href\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)


def parse_results(page_html: str) -> list[dict]:
    """Extract {title, url, snippet} results from SERP HTML (any engine)."""
    anchors = list(_ANCHOR_RE.finditer(page_html))
    results: list[dict] = []
    seen: set[str] = set()
    for idx, match in enumerate(anchors):
        attrs, inner = match.group(1), match.group(2)
        href_match = _HREF_RE.search(attrs)
        if not href_match:
            continue
        href = href_match.group(1) or href_match.group(2) or ""
        url = unwrap_url(href)
        if _is_internal_result(url) or url in seen:
            continue
        title = ""
        h3 = re.search(r"<h3[^>]*>(.*?)</h3>", inner, re.S | re.I)
        h2 = re.search(r"<h2[^>]*>(.*?)</h2>", inner, re.S | re.I)
        if h3:
            title = _clean_text(h3.group(1))
        elif "result-link" in attrs or "result__a" in attrs:
            title = _clean_text(inner)
        elif h2:
            title = _clean_text(h2.group(1))
        elif "<h2" in page_html[max(0, match.start() - 24):match.start()].lower():
            title = _clean_text(inner)
        if not title:
            continue
        seg_end = anchors[idx + 1].start() if idx + 1 < len(anchors) else match.end() + 1500
        seg_end = min(seg_end, match.end() + 1500)
        snippet = _clean_text(page_html[match.end():seg_end])
        if snippet.lower().startswith(title.lower()):
            snippet = snippet[len(title):].lstrip(" -·|")
        if len(snippet) > 220:
            snippet = snippet[:220].rsplit(" ", 1)[0] + "…"
        seen.add(url)
        results.append({"title": title[:160], "url": url, "snippet": snippet})
        if len(results) >= _MAX_RESULTS:
            break
    return results


def fetch_engine_results(engine: str, query: str, timeout: float = 8.0, opener=None) -> list[dict]:
    """Fetch + parse one engine. Raises on transport/HTTP errors."""
    template = _FETCH_URLS.get(engine)
    if not template:
        raise ValueError(f"unknown engine {engine!r}")
    url = template.replace("{q}", urllib.parse.quote(query, safe=""))
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml",
    })
    open_url = opener or urllib.request.urlopen
    with open_url(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", "ignore")
    return parse_results(body)


def fetch_results(preferred: str, query: str, timeout: float = 8.0, opener=None):
    """Fetch results, falling back Google->Bing. Returns (results, used_engine, error)."""
    order = [preferred] if preferred != "google" else ["google", "bing"]
    errors: list[str] = []
    for engine in order:
        try:
            results = fetch_engine_results(engine, query, timeout=timeout, opener=opener)
        except Exception as exc:
            errors.append(f"{ENGINE_LABELS.get(engine, engine)}: {exc}")
            continue
        if results:
            return results, engine, ""
        errors.append(f"{ENGINE_LABELS.get(engine, engine)} returned no results")
    return [], preferred, "; ".join(errors)


class SearchResultsProvider(QObject):
    """Async backend search. ready(engine, query, results, used_engine, error)."""

    ready = pyqtSignal(str, str, list, str, str)

    def fetch(self, engine: str, query: str) -> None:
        def _run():
            try:
                results, used, error = fetch_results(engine, query)
            except Exception as exc:
                results, used, error = [], engine, str(exc)
            try:
                self.ready.emit(engine, query, results, used, error)
            except RuntimeError:
                pass

        threading.Thread(target=_run, daemon=True,
                         name="windcros-search").start()
