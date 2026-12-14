"""Inline SVG icon set rendered to QIcon — no external icon dependency."""
from __future__ import annotations

from PyQt6.QtCore import QByteArray, QBuffer, QIODevice
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtSvg import QSvgRenderer

# Stroke-based 24x24 line icons (stroke=currentColor style, color substituted).
_PATHS = {
    "back": ('<path d="M15 5l-7 7 7 7"/>',),
    "forward": ('<path d="M9 5l7 7-7 7"/>',),
    "reload": ('<path d="M20 12a8 8 0 1 1-2.3-5.6M20 3v4h-4"/>',),
    "home": ('<path d="M4 11l8-7 8 7M6 9.5V20h4v-5h4v5h4V9.5"/>',),
    "search": ('<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',),
    "star": ('<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/>',),
    "download": ('<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',),
    "menu": ('<circle cx="12" cy="5" r="1" fill="COLOR"/><circle cx="12" cy="12" r="1" fill="COLOR"/><circle cx="12" cy="19" r="1" fill="COLOR"/>',),
    "plus": ('<path d="M12 5v14M5 12h14"/>',),
    "close": ('<path d="M6 6l12 12M18 6L6 18"/>',),
    "minimize": ('<path d="M5 12h14"/>',),
    "maximize": ('<rect x="6" y="6" width="12" height="12" rx="1.5"/>',),
    "restore": ('<rect x="8" y="8" width="10" height="10" rx="1.5"/><path d="M6 16V6a1 1 0 0 1 1-1h9"/>',),
    "shield": ('<path d="M12 3l7 2.5V11c0 5-3 8.2-7 10-4-1.8-7-5-7-10V5.5z"/><path d="M9 11.5l2 2 4-4"/>',),
    "sun": ('<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5 5l1.4 1.4M17.6 17.6L19 19M19 5l-1.4 1.4M6.4 17.6L5 19"/>',),
    "moon": ('<path d="M20 13.5A8.5 8.5 0 1 1 10.5 4a6.8 6.8 0 0 0 9.5 9.5z"/>',),
    "lock": ('<rect x="5" y="10.5" width="14" height="9.5" rx="2"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',),
    "zap": ('<path d="M13 2.5L4.5 13.5H11L9.5 21.5 19 10h-6.5z"/>',),
    "clock": ('<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',),
    "bookmark": ('<path d="M7 3.5h10V21l-5-3.8L7 21z"/>',),
    "trash": ('<path d="M4.5 6.5h15M9.5 6V4h5v2M6.5 6.5l1 13h9l1-13M10 10.5v5M14 10.5v5"/>',),
    "chevron-down": ('<path d="M6 9.5l6 6 6-6"/>',),
    "chevron-right": ('<path d="M9.5 6l6 6-6 6"/>',),
    "folder": ('<path d="M3.5 6.5h6l1.7 2h9.3v10h-17z"/>',),
    "file": ('<path d="M7 3h7l4 4v14H7zM14 3v4h4"/>',),
    "play": ('<path d="M8 5v14l11-7z"/>',),
    "pause": ('<path d="M9 5v14M15 5v14"/>',),
    "settings": ('<circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M18.7 5.3l-2.1 2.1M7.4 16.6l-2.1 2.1"/>',),
    "info": ('<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',),
    "external": ('<path d="M14 4h6v6M20 4l-9 9M9 5H5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1v-4"/>',),
    "copy": ('<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',),
    "find": ('<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',),
    "globe": ('<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.4 2.3 3.6 5.1 3.6 8.5s-1.2 6.2-3.6 8.5c-2.4-2.3-3.6-5.1-3.6-8.5s1.2-6.2 3.6-8.5z"/>',),
    "monitor": ('<rect x="3.5" y="4.5" width="17" height="12" rx="1.5"/><path d="M9 20h6M12 16.5V20"/>',),
    "zoom-in": ('<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5M11 8.5v5M8.5 11h5"/>',),
}

_cache: dict[tuple[str, str, int], QIcon] = {}


def svg_string(name: str, color: str, filled: bool = False) -> str:
    body = "".join(_PATHS.get(name, _PATHS["globe"]))
    body = body.replace("COLOR", color)
    fill = color if filled else "none"
    sw = "0" if filled else "1.8"
    # filled star/bookmark: fill shapes but keep stroke none
    if filled and name in ("star", "bookmark", "zap", "play"):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                f'<g fill="{color}" stroke="none">{body}</g></svg>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            f'<g fill="{fill}" stroke="{color}" stroke-width="{sw}" stroke-linecap="round" '
            f'stroke-linejoin="round">{body}</g></svg>')


def icon(name: str, color: str = "#cdd6f4", size: int = 20, filled: bool = False) -> QIcon:
    key = (name, color, size, filled)
    if key in _cache:
        return _cache[key]
    renderer = QSvgRenderer(QByteArray(svg_string(name, color, filled).encode()))
    pixmap = QPixmap(size, size)
    pixmap.fill(_transparent())
    from PyQt6.QtGui import QPainter
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    result = QIcon(pixmap)
    _cache[key] = result
    return result


def _transparent():
    from PyQt6.QtGui import QColor
    return QColor(0, 0, 0, 0)


def pixmap_bytes(name: str, color: str, size: int = 20, filled: bool = False) -> bytes:
    from PyQt6.QtGui import QPainter
    renderer = QSvgRenderer(QByteArray(svg_string(name, color, filled).encode()))
    pixmap = QPixmap(size, size)
    pixmap.fill(_transparent())
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    return bytes(buffer.data())
