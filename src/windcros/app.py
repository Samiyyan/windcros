"""Application entry point: services wiring, theme resolution, launch."""
from __future__ import annotations

import os
import sys

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QGuiApplication, QPalette
from PyQt6.QtWidgets import QApplication

from . import __app_name__, __version__
from .database import Database
from .discord_rpc import DiscordRPCManager
from .downloads import DownloadManager
from .internal import Bridge, InternalSchemeHandler  # noqa: F401  (registers windcros:// scheme on import)
from .main_window import MainWindow, system_is_dark
from .paths import app_data_dir
from .profile import make_profile
from .settings import Settings
from .theme import resolve_theme


class AppServices:
    """Shared services passed to every MainWindow (multi-window support)."""

    def __init__(self, settings, db, profile, download_manager, handler, discord_rpc=None):
        self.discord_rpc = discord_rpc
        self.settings = settings
        self.db = db
        self.profile = profile
        self.download_manager = download_manager
        self.handler = handler
        self.data_dir = app_data_dir()
        self.new_window = None  # set by run(): callable(url) -> MainWindow

    def make_bridge(self, controller) -> Bridge:
        return Bridge(controller)

    def resolved_theme(self) -> str:
        return resolve_theme(self.settings.get("theme", "dark"), system_is_dark())


def build_services(settings: Settings) -> AppServices:
    db = Database()
    downloads = DownloadManager(db, settings)
    services_ref: dict = {}

    def theme_resolver() -> str:
        return services_ref["services"].resolved_theme()

    handler = InternalSchemeHandler(db, settings, theme_resolver)
    profile = make_profile(settings, downloads, handler)
    profile.installUrlSchemeHandler(b"windcros", handler)
    discord_rpc = DiscordRPCManager(settings)
    services = AppServices(settings, db, profile, downloads, handler, discord_rpc)
    services_ref["services"] = services
    return services


def create_app(argv=None) -> QApplication:
    app = QApplication(argv if argv is not None else sys.argv[:1])
    app.setApplicationName(__app_name__)
    app.setApplicationDisplayName(__app_name__)
    app.setOrganizationName("Windcros")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("windcros")
    return app


def run(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    # Must run before any WebEngine profile/page creation.
    preliminary_settings = Settings()
    if preliminary_settings.get("disable_gpu"):
        os.environ.setdefault("QTWEBENGINE_DISABLE_GPU", "1")
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")

    app = create_app(argv[:1])
    services = build_services(preliminary_settings)
    windows: list[MainWindow] = []

    def new_window(url: str = "windcros://newtab") -> MainWindow:
        window = MainWindow(services, initial_urls=[url])
        windows.append(window)
        window.show()
        return window

    services.new_window = new_window
    initial = [a for a in argv[1:] if not a.startswith("-")]
    first = MainWindow(services, initial_urls=initial or None)
    windows.append(first)
    first.show()
    exit_code = app.exec()
    # Tear windows down in order so QtWebEngine pages/profiles are destroyed
    # before interpreter shutdown (avoids exit-time crashes in Chromium).
    for window in windows:
        try:
            window.close()
            window.deleteLater()
        except RuntimeError:
            pass
    app.sendPostedEvents(None, 0)
    try:
        services.discord_rpc.close()
    except Exception:
        pass
    return exit_code


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":
    main()
