"""Manual/offscreen smoke test: launch Windcros, open a page, screenshot it.

Usage:
  set QT_QPA_PLATFORM=offscreen   (Windows PowerShell: $env:QT_QPA_PLATFORM="offscreen")
  python build/smoke_test.py [url]
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
if os.environ.get("SMOKE_OFFSCREEN"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

os.environ.setdefault("QTWEBENGINE_DISABLE_GPU", "1")

from PyQt6.QtCore import QTimer

from windcros.app import build_services, create_app
from windcros.main_window import MainWindow
from windcros.settings import Settings


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "windcros://newtab"
    app = create_app(["windcros"])
    settings = Settings()
    if os.environ.get("SMOKE_THEME"):
        settings.set("theme", os.environ["SMOKE_THEME"])
    if os.environ.get("SMOKE_WALLPAPER"):
        settings.set("wallpaper", os.environ["SMOKE_WALLPAPER"])
        settings.set("custom_wallpaper", "")
    services = build_services(settings)

    def new_window(u="windcros://newtab"):
        window = MainWindow(services, [u])
        window.show()
        return window

    services.new_window = new_window
    print("Creating window... pid", os.getpid(), flush=True)
    window = new_window(url)
    size_env = os.environ.get("SMOKE_SIZE", "")
    if "x" in size_env:
        w_px, h_px = (int(v) for v in size_env.lower().split("x", 1))
        window.resize(w_px, h_px)
        print(f"Resized window to {w_px}x{h_px}", flush=True)
    print("Window created, entering event loop", flush=True)

    def snap():
        print("tab_count:", window.tab_count(), flush=True)
        print("tab buttons:", [(b.geometry().getRect(), b._title_label.text())
                                for b in window.tab_bar._buttons], flush=True)
        tab = window._current_tab()
        print("URL:", tab.url, "TITLE:", tab.title, "raw:", tab.view.title(), flush=True)
        tab.view.page().toHtml(lambda h: print("PAGE HTML len", len(h), repr(h[:140]), flush=True))

        def finish():
            out = Path(__file__).resolve().parent / "smoke" / "main.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            print("grabbing window...", flush=True)
            window.grab().save(str(out))
            print("grabbing view...", flush=True)
            tab.view.grab().save(str(out.parent / "view.png"))
            print("Screenshot:", out, flush=True)
            print("History rows:", len(window.db.history()), flush=True)
            window.close()
            app.exit(0)

        QTimer.singleShot(2000, finish)

    QTimer.singleShot(6000, snap)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
