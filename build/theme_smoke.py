"""Debug: drive the new-tab theme picker JS and report what happens."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
os.environ.setdefault("QTWEBENGINE_DISABLE_GPU", "1")
if os.environ.get("SMOKE_PROFILE_DIR"):
    os.environ["WINDCROS_DATA_DIR"] = os.environ["SMOKE_PROFILE_DIR"]

from PyQt6.QtCore import QTimer

from windcros.app import build_services, create_app
from windcros.main_window import MainWindow
from windcros.settings import Settings

app = create_app(["windcros"])
settings = Settings()
settings.update({"theme": "dark", "wallpaper": "gradient", "custom_wallpaper": "", "session": {"tabs": [], "active": 0}, "discord_decided": True, "discord_rpc_enabled": False})
services = build_services(settings)
window = MainWindow(services, ["windcros://newtab"])
window.show()
print("initial theme setting:", settings.get("theme"), flush=True)


def step1():
    tab = window._current_tab()
    tab.view.page().javaScriptConsoleMessage.connect(
        lambda lvl, msg, ln, src: print("CONSOLE", lvl, msg, ln, src, flush=True))

    def probe(tag):
        tab.view.page().runJavaScript(
            """(function(){try{return JSON.stringify({bridge: !!window.windcros, QWebChannel: typeof QWebChannel, qt: typeof qt, transport: typeof (window.qt && qt.webChannelTransport)});}catch(e){return 'ERR '+e.message;}})()""",
            lambda r: print(tag, r, flush=True))

    for i, delay in enumerate((0, 1500, 3000, 5000)):
        QTimer.singleShot(delay, lambda _i=i: probe(f"probe{_i}"))
    QTimer.singleShot(6500, step2)


def step2():
    print("after pickTheme('light') setting:", settings.get("theme"), flush=True)
    tab = window._current_tab()
    tab.view.page().runJavaScript(
        "window.windcros ? windcros.setTheme('dark') : 'NO BRIDGE'",
        lambda r: print("direct bridge setTheme('dark') ->", r, flush=True))
    QTimer.singleShot(2500, step3)


def step3():
    print("after direct bridge setting:", settings.get("theme"), flush=True)
    window.close()
    app.exit(0)


QTimer.singleShot(1000, lambda: print("heartbeat 1s", flush=True))
QTimer.singleShot(4000, step1)
sys.exit(app.exec())
