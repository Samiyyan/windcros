"""Persistent QWebEngineProfile factory."""
from __future__ import annotations

from PyQt6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings

from .paths import app_data_dir


def make_profile(settings, download_manager, handler=None) -> QWebEngineProfile:
    data = app_data_dir()
    profile_dir = data / "profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    profile = QWebEngineProfile("windcros-main")
    profile.setPersistentStoragePath(str(profile_dir / "storage"))
    profile.setCachePath(str(profile_dir / "cache"))
    profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.DiskHttpCache)
    profile.setHttpCacheMaximumSize(200 * 1024 * 1024)
    if settings.get("block_third_party_cookies"):
        # Qt exposes no granular third-party cookie API; persistent-cookie
        # opt-out is the strongest available privacy posture (restart to apply).
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
    else:
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
    if handler is not None:
        # Handler installed by caller that owns the QObject lifetime.
        pass
    profile.downloadRequested.connect(download_manager.handle_request)
    return profile


def apply_page_settings(page, settings) -> None:
    s = page.settings()
    # Keep the wrapper alive for the page's lifetime: letting it be
    # garbage-collected can revert attributes in PyQt (observed live:
    # JavascriptEnabled silently back on). Attaching it to the page
    # object guarantees it lives exactly as long as the page.
    try:
        page._windcros_settings_ref = s
    except Exception:
        pass
    s.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
    s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, bool(settings.get("enable_javascript", True)))
    s.setAttribute(QWebEngineSettings.WebAttribute.AutoLoadImages, not bool(settings.get("block_images", False)))
    s.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, True)
    s.setAttribute(QWebEngineSettings.WebAttribute.PdfViewerEnabled, True)
    s.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
    s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, True)
    s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, False)
    # Internal windcros:// pages are trusted first-party content and need
    # remote favicon images; remote pages are unaffected by this flag.
    s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
    s.setAttribute(QWebEngineSettings.WebAttribute.ErrorPageEnabled, False)
    s.setAttribute(QWebEngineSettings.WebAttribute.FocusOnNavigationEnabled, True)
    s.setAttribute(QWebEngineSettings.WebAttribute.HyperlinkAuditingEnabled, False)
