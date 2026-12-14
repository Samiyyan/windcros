"""Windcros auto-updater core (stdlib only, unit-testable).

Checks GitHub Releases for new builds/tags like ``v1.0.0`` (manual stable
tags) and ``v1.0.0-20261214.42-a1b2c3d`` (automatic per-push builds, see
.github/workflows/release.yml), downloads the platform asset with progress
and SHA-256 verification. All network/IO is best-effort: any failure is
reported to the caller and never breaks browsing.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import urllib.request
from pathlib import Path

DEFAULT_REPO = "Samiyyan/windcros"
USER_AGENT = "Windcros-Updater/1.0"

_TAG_RE = re.compile(
    r"^v(\d+)\.(\d+)\.(\d+)"
    r"(?:-(\d{8})\.(\d+)-([0-9a-f]{6,})(?:\.(\d+))?)?"
    r"(?:-(.+))?$"
)


def version_tuple(version: str) -> tuple[int, ...]:
    parts = []
    for piece in str(version).strip().lstrip("v").split("."):
        digits = "".join(c for c in piece if c.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def parse_release_tag(tag: str) -> dict:
    """Parse vX.Y.Z and vX.Y.Z-YYYYMMDD.<run>-<sha>[.<n>] tags."""
    match = _TAG_RE.match((tag or "").strip())
    if not match:
        return {"tag": tag or "", "version": version_tuple(tag or ""), "version_str": "",
                "date": "", "run": 0, "sha": "", "suffix": "", "is_build_tag": False}
    major, minor, patch, date, run, sha, _extra, suffix = match.groups()
    return {
        "tag": tag,
        "version": (int(major), int(minor), int(patch)),
        "version_str": f"{major}.{minor}.{patch}",
        "date": date or "",
        "run": int(run) if run else 0,
        "sha": sha or "",
        "suffix": suffix or "",
        "is_build_tag": bool(date),
    }


def is_update_available(latest_tag: str, current_version: str,
                        last_seen_tag: str = "", dismissed_tag: str = "") -> bool:
    """True when the latest release is newer than what we run/remember."""
    if not latest_tag or latest_tag in (last_seen_tag, dismissed_tag):
        return False
    latest = parse_release_tag(latest_tag)
    current = version_tuple(current_version)
    if latest["version"] > current:
        return True
    if latest["version"] == current and latest["is_build_tag"]:
        # Same marketing version, but a newer automatic build (per-push).
        return True
    return False


def parse_release(payload: dict) -> dict:
    """Normalise a GitHub Releases API payload."""
    assets = []
    for asset in payload.get("assets") or []:
        assets.append({
            "name": asset.get("name", ""),
            "url": asset.get("browser_download_url", ""),
            "size": int(asset.get("size", 0) or 0),
            "digest": asset.get("digest", "") or "",
        })
    return {
        "tag": payload.get("tag_name", ""),
        "name": payload.get("name", ""),
        "body": payload.get("body", "") or "",
        "published_at": payload.get("published_at", ""),
        "prerelease": bool(payload.get("prerelease")),
        "assets": assets,
    }


def select_asset(assets: list[dict], platform: str, is_appimage: bool = False) -> dict | None:
    """Pick the right downloadable asset for this platform."""
    names = {a["name"]: a for a in assets if a.get("name") and a.get("url")}
    if platform == "windows":
        for name, asset in names.items():
            if name.endswith(".exe") and "Setup" in name:
                return asset
        for name, asset in names.items():
            if name.endswith(".exe"):
                return asset
    elif platform == "linux":
        if is_appimage:
            for name, asset in names.items():
                if name.endswith(".AppImage"):
                    return asset
        for name, asset in names.items():
            if name.endswith("linux-portable.tar.gz"):
                return asset
        for name, asset in names.items():
            if name.endswith(".AppImage"):
                return asset
    elif platform == "macos":
        for name, asset in names.items():
            if name.endswith("macos-portable.zip"):
                return asset
        for name, asset in names.items():
            if name.endswith(".dmg"):
                return asset
    return None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_digest(path: Path, digest: str) -> bool:
    """Verify a GitHub asset digest ('sha256:<hex>'); True if no digest given."""
    if not digest or ":" not in digest:
        return True
    algo, _, expected = digest.partition(":")
    if algo.lower() != "sha256" or not expected:
        return True
    return sha256_file(path).lower() == expected.strip().lower()


def fetch_latest_release(repo: str, include_prereleases: bool = False, timeout: float = 12.0) -> dict:
    """Fetch and parse the latest GitHub release for owner/repo."""
    repo = (repo or "").strip()
    if "/" not in repo:
        raise ValueError(f"Invalid repository '{repo}' (expected owner/repo)")
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    if include_prereleases:
        url = f"https://api.github.com/repos/{repo}/releases?per_page=10"
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payloads = json.loads(response.read().decode("utf-8"))
        for payload in payloads:
            if not payload.get("draft"):
                return parse_release(payload)
        raise ValueError("No releases found")
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return parse_release(json.loads(response.read().decode("utf-8")))


def download_asset(url: str, dest: Path, progress_cb=None,
                   cancel_event: threading.Event | None = None, timeout: float = 60.0) -> Path:
    """Stream-download url to dest, reporting 0-100 progress. Verifies nothing."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    done = 0
    with urllib.request.urlopen(request, timeout=timeout) as response, dest.open("wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError("Download cancelled")
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress_cb is not None:
                progress_cb(int(done * 100 / total) if total else -1)
    if progress_cb is not None:
        progress_cb(100)
    return dest
