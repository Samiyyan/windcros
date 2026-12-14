"""Windcros theme definitions and Qt stylesheet generation."""

ACCENT = "#1fb6ff"
ACCENT_DARK = "#0a84ff"

PALETTES = {
    "dark": {
        "bg": "#141a2e", "bg2": "#1b2340", "chrome": "#171e36", "toolbar": "#1e2747",
        "tab_active": "#26315c", "tab_inactive": "transparent", "text": "#eef1ff",
        "text_dim": "#9aa3c7", "border": "#2c3763", "input": "#232c52", "input_text": "#f2f4ff",
        "hover": "#2a3560", "pressed": "#1a2244", "menu": "#1d2547", "accent": ACCENT_DARK,
        "accent_text": "#ffffff", "danger": "#ff6b6b", "success": "#2ee59d",
        "shadow": "rgba(0,0,0,0.45)",
    },
    "light": {
        "bg": "#eef1f8", "bg2": "#ffffff", "chrome": "#182040", "toolbar": "#232d57",
        "tab_active": "#ffffff", "tab_inactive": "transparent", "text": "#eef1ff",
        "text_dim": "#aeb6d6", "border": "#39467c", "input": "#2a3464", "input_text": "#ffffff",
        "hover": "rgba(255,255,255,0.12)", "pressed": "rgba(255,255,255,0.20)", "menu": "#ffffff",
        "accent": ACCENT_DARK, "accent_text": "#ffffff", "danger": "#e5484d", "success": "#12a150",
        "shadow": "rgba(20,30,70,0.25)",
    },
}

# In light mode the chrome stays deep navy (like the Windcros mock) while
# dialogs/pages go light; `text` above is chrome text. Page text uses page_text.
PAGE_TEXT = {"dark": ("#eef1ff", "#9aa3c7", "#1b2340"), "light": ("#17203f", "#5b6584", "#ffffff")}


def resolve_theme(mode: str, system_dark: bool) -> str:
    if mode == "light":
        return "light"
    if mode == "dark":
        return "dark"
    return "dark" if system_dark else "light"


def stylesheet(theme: str) -> str:
    p = PALETTES[theme]
    page_text, page_dim, page_bg = PAGE_TEXT[theme]
    return f"""
* {{ font-family: "Segoe UI", "Inter", "SF Pro Display", sans-serif; font-size: 13px; }}
QMainWindow {{ background: {p['bg2']}; }}
QWidget#chrome {{ background: {p['chrome']}; }}
QWidget#titleBar {{ background: {p['chrome']}; }}
QWidget#toolbar {{ background: {p['toolbar']}; border-bottom: 1px solid {p['border']}; }}
QLabel#appTitle {{ color: {p['text_dim']}; font-weight: 600; font-size: 12px; }}
QPushButton#windowBtn {{ background: transparent; border: none; color: {p['text']};
    border-radius: 6px; padding: 4px; }}
QPushButton#windowBtn:hover {{ background: {p['hover']}; }}
QPushButton#windowBtnClose:hover {{ background: #e81123; color: white; }}
QPushButton#iconBtn {{ background: transparent; border: none; color: {p['text']};
    border-radius: 8px; padding: 6px; }}
QPushButton#iconBtn:hover {{ background: {p['hover']}; }}
QPushButton#iconBtn:disabled {{ color: {p['text_dim']}; }}
QPushButton#iconBtn:checked {{ background: {p['accent']}; color: white; }}
QLineEdit#addressBar {{ background: {p['input']}; color: {p['input_text']};
    border: 1px solid {p['border']}; border-radius: 19px; padding: 7px 38px 7px 36px;
    selection-background-color: {p['accent']}; }}
QLineEdit#addressBar:focus {{ border: 1px solid {p['accent']}; background: {p['bg2']}; color: {page_text}; }}
QLineEdit {{ background: {page_bg}; color: {page_text}; border: 1px solid {p['border']};
    border-radius: 8px; padding: 6px 10px; }}
QLineEdit:focus {{ border: 1px solid {p['accent']}; }}
QPushButton#tabButton {{ background: transparent; border: none; color: {p['text_dim']};
    border-radius: 10px 10px 0 0; padding: 7px 10px; text-align: left; }}
QPushButton#tabButton:hover {{ background: {p['hover']}; color: {p['text']}; }}
QPushButton#tabButtonActive {{ background: {p['tab_active']}; border: none; color: {p['text']};
    border-radius: 10px 10px 0 0; padding: 7px 10px; text-align: left; font-weight: 600; }}
QPushButton#tabCloseBtn {{ background: transparent; border: none; color: {p['text_dim']};
    border-radius: 5px; padding: 2px; }}
QPushButton#tabCloseBtn:hover {{ background: {p['hover']}; color: {p['text']}; }}
QPushButton#newTabBtn {{ background: transparent; border: none; color: {p['text']};
    border-radius: 8px; padding: 5px; }}
QPushButton#newTabBtn:hover {{ background: {p['hover']}; }}
QMenu {{ background: {p['menu']}; color: {page_text if theme=='light' else p['text']}; border: 1px solid {p['border']};
    border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 7px; }}
QMenu::item:selected {{ background: {p['accent']}; color: white; }}
QMenu::separator {{ height: 1px; background: {p['border']}; margin: 5px 10px; }}
QToolTip {{ background: {p['menu']}; color: {page_text if theme=='light' else p['text']};
    border: 1px solid {p['border']}; border-radius: 6px; padding: 4px 8px; }}
QDialog, QWidget#dialog {{ background: {page_bg}; color: {page_text}; }}
QLabel {{ color: {page_text}; }}
QLabel#dimLabel {{ color: {page_dim}; }}
QPushButton {{ background: {p['hover'] if theme=='dark' else '#e8ecf7'}; color: {page_text};
    border: 1px solid {p['border']}; border-radius: 9px; padding: 7px 16px; }}
QPushButton:hover {{ background: {p['pressed'] if theme=='dark' else '#dbe2f4'}; }}
QPushButton#primaryBtn {{ background: {p['accent']}; color: white; border: none; font-weight: 600; }}
QPushButton#primaryBtn:hover {{ background: {ACCENT}; }}
QPushButton#dangerBtn {{ background: {p['danger']}; color: white; border: none; font-weight: 600; }}
QComboBox {{ background: {page_bg}; color: {page_text}; border: 1px solid {p['border']};
    border-radius: 8px; padding: 6px 10px; }}
QComboBox QAbstractItemView {{ background: {page_bg}; color: {page_text};
    selection-background-color: {p['accent']}; selection-color: white; border-radius: 8px; }}
QCheckBox {{ color: {page_text}; spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {p['border']}; background: {page_bg}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; }}
QProgressBar {{ background: {p['input']}; border: none; border-radius: 5px; height: 10px; text-align: center; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {ACCENT_DARK}, stop:1 {ACCENT}); border-radius: 5px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {p['text_dim']}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px 4px; }}
QScrollBar::handle:horizontal {{ background: {p['text_dim']}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QWidget#findBar {{ background: {p['menu']}; border: 1px solid {p['border']}; border-radius: 14px; }}
QWidget#bookmarkBar {{ background: {p['toolbar']}; border-bottom: 1px solid {p['border']}; }}
QPushButton#bookmarkBtn {{ background: transparent; border: none; color: {p['text']};
    border-radius: 7px; padding: 4px 10px; }}
QPushButton#bookmarkBtn:hover {{ background: {p['hover']}; }}
QWidget#downloadTray {{ background: {p['menu']}; border: 1px solid {p['border']}; border-radius: 16px; }}
QLabel#toastLabel {{ background: {p['menu']}; color: {page_text if theme=='light' else p['text']};
    border: 1px solid {p['border']}; border-radius: 12px; padding: 8px 16px; font-weight: 600; }}
"""
