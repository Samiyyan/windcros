"""HTML generation for Windcros internal pages (pure stdlib, testable)."""
from __future__ import annotations

import html
import time
from urllib.parse import quote

from .url_utils import favicon_url, human_bytes

WALLPAPERS = ["vector", "gradient", "sunset", "ocean", "forest", "aurora"]


def _e(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


# Inline SVG icons (stroke = currentColor). No emoji anywhere in Windcros pages.
_SVG_PATHS = {
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5 5l1.4 1.4M17.6 17.6L19 19M19 5l-1.4 1.4M6.4 17.6L5 19"/>',
    "moon": '<path d="M20 13.5A8.5 8.5 0 1 1 10.5 4a6.8 6.8 0 0 0 9.5 9.5z"/>',
    "monitor": '<rect x="3.5" y="4.5" width="17" height="12" rx="1.5"/><path d="M9 20h6M12 16.5V20"/>',
    "bolt": '<path d="M13 2.5L4.5 13.5H11L9.5 21.5 19 10h-6.5z"/>',
    "star": '<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/>',
    "history": '<path d="M4.5 9a8 8 0 1 1-.5 5M4 4v5h5"/><path d="M12 7.5V12l3 2"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
    "chevron-down": '<path d="M6 9.5l6 6 6-6"/>',
    "chevron-right": '<path d="M9.5 6l6 6-6 6"/>',
    "compass": '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "download": '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
    "settings": '<circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M18.7 5.3l-2.1 2.1M7.4 16.6l-2.1 2.1"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
}


def _icon(name: str, size: int = 15) -> str:
    body = _SVG_PATHS.get(name, _SVG_PATHS["compass"])
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true">{body}</svg>')


def _time(ts) -> str:
    try:
        return time.strftime("%b %d, %Y %H:%M", time.localtime(float(ts)))
    except (TypeError, ValueError, OSError):
        return ""


def _css(theme: str) -> str:
    dark = theme == "dark"
    bg = "#10162b" if dark else "#f4f6fc"
    card = "#1b2340" if dark else "#ffffff"
    text = "#eef1ff" if dark else "#17203f"
    dim = "#9aa3c7" if dark else "#5b6584"
    border = "#2c3763" if dark else "#d5dbeF"
    accent = "#0a84ff"
    return f"""
*{{box-sizing:border-box;font-family:'Segoe UI',Inter,system-ui,sans-serif}}
body{{margin:0;background:{bg};color:{text}}}
a{{color:{text};text-decoration:none}}
.btn{{background:{card};color:{text};border:1px solid {border};border-radius:10px;padding:7px 14px;cursor:pointer;font-size:13px}}
.btn:hover{{border-color:{accent}}}
.btn.primary{{background:{accent};color:#fff;border:none;font-weight:600}}
.btn.danger{{background:#e5484d;color:#fff;border:none}}
input,select{{background:{card};color:{text};border:1px solid {border};border-radius:10px;padding:9px 12px;font-size:14px}}
input:focus,select:focus{{outline:2px solid {accent};outline-offset:1px}}
.wrap{{max-width:860px;margin:0 auto;padding:36px 24px 60px}}
h1{{font-size:28px;margin:0 0 6px}} h2{{font-size:17px;margin:26px 0 10px}}
.sub{{color:{dim};margin:0 0 22px}}
.row{{display:flex;align-items:center;gap:12px;padding:12px 14px;background:{card};border:1px solid {border};border-radius:14px;margin-bottom:8px}}
.row img{{width:22px;height:22px;border-radius:6px}}
.row .grow{{flex:1;min-width:0}}
.row .t{{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.row .u{{color:{dim};font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.row .when{{color:{dim};font-size:12px;white-space:nowrap}}
.empty{{color:{dim};text-align:center;padding:48px 0}}
.bar{{height:9px;background:{border};border-radius:5px;overflow:hidden;margin-top:6px}}
.bar>div{{height:100%;background:linear-gradient(90deg,#0a84ff,#1fb6ff)}}
label.check{{display:flex;gap:10px;align-items:center;padding:10px 0;cursor:pointer}}
.card{{background:{card};border:1px solid {border};border-radius:18px;padding:20px 22px;margin-bottom:14px}}
table.kbd{{border-collapse:collapse;width:100%}}
table.kbd td{{padding:8px 10px;border-bottom:1px solid {border}}}
kbd{{background:{border};border-radius:6px;padding:2px 7px;font-family:inherit;font-size:12px}}
"""


def newtab_html(*, shortcuts, bookmarks, history, theme, wallpaper_name, custom_wallpaper="",
                logo_url="windcros://assets/logo.png", wallpaper_url=None, theme_mode=None, wallpaper_is_light=False) -> str:
    dark = theme == "dark"
    if wallpaper_url:
        bg = wallpaper_url
    elif custom_wallpaper:
        bg = "windcros://assets/custom-wallpaper"
    elif wallpaper_name == "gradient":
        bg = ""
    else:
        bg = f"windcros://assets/wallpapers/{_e(wallpaper_name)}.svg"
    if bg:
        bg_css = f"background-image:url('{bg}');background-size:cover;background-position:center;"
    elif dark:
        bg_css = ("background:"
                  "radial-gradient(900px 520px at 85% -10%,rgba(0,180,255,.30),transparent 60%),"
                  "radial-gradient(700px 500px at -10% 110%,rgba(124,92,255,.28),transparent 60%),"
                  "radial-gradient(520px 380px at 50% 115%,rgba(0,200,255,.16),transparent 65%),"
                  "linear-gradient(155deg,#0a1128 0%,#101a3d 48%,#191038 100%);")
    else:
        bg_css = ("background:"
                  "radial-gradient(900px 520px at 85% -10%,rgba(10,132,255,.16),transparent 60%),"
                  "radial-gradient(700px 500px at -10% 110%,rgba(124,92,255,.14),transparent 60%),"
                  "radial-gradient(520px 380px at 50% 115%,rgba(0,200,255,.12),transparent 65%),"
                  "linear-gradient(155deg,#ffffff 0%,#eef3fc 55%,#e7edfb 100%);")
    tiles = ""
    for item in shortcuts:
        url = item.get("url", "")
        fav = favicon_url(url)
        initial = _e((item.get("name") or url)[:1].upper())
        tiles += (f'<a class="tile" href="{_e(url)}"><span class="tile-icon">'
                  f'<img src="{_e(fav)}" alt="" onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'flex\'">'
                  f'<span class="fallback" style="display:none">{initial}</span></span>'
                  f'<span class="tile-name">{_e(item.get("name", url))}</span></a>')
    bm_items = "".join(
        f'<a class="quick-item" href="{_e(b["url"])}"><img src="{_e(favicon_url(b["url"]))}" alt="">'
        f'<span>{_e(b.get("title") or b["url"])}</span></a>' for b in bookmarks[:8]) or '<div class="quick-empty">No bookmarks yet</div>'
    hist_items = "".join(
        f'<a class="quick-item" href="{_e(h["url"])}"><img src="{_e(favicon_url(h["url"]))}" alt="">'
        f'<span>{_e(h.get("title") or h["url"])}</span></a>' for h in history[:8]) or '<div class="quick-empty">No history yet</div>'

    photo = bool(wallpaper_url or custom_wallpaper)
    light_ui = (not dark) and (not photo or wallpaper_is_light)
    fg = "#17203f" if light_ui else "#ffffff"
    fg_dim = "rgba(23,32,63,.62)" if light_ui else "rgba(255,255,255,.78)"
    panel_bg = "rgba(255,255,255,.74)" if light_ui else "rgba(13,20,48,.58)"
    panel_border = "rgba(23,32,63,.14)" if light_ui else "rgba(255,255,255,.22)"
    tile_bg = "rgba(255,255,255,.68)" if light_ui else "rgba(255,255,255,.20)"
    tile_hover = "rgba(255,255,255,.92)" if light_ui else "rgba(255,255,255,.34)"
    search_bg = "rgba(255,255,255,.82)" if light_ui else "rgba(255,255,255,.16)"
    search_border = "rgba(23,32,63,.18)" if light_ui else "rgba(255,255,255,.45)"
    search_shadow = "0 10px 32px rgba(31,54,120,.14)" if light_ui else "0 12px 40px rgba(10,20,80,.28)"
    text_shadow = "none" if light_ui else "0 2px 14px rgba(0,0,0,.35)"
    designed_cls = "" if photo else " designed"
    mode = theme_mode or theme
    _now = time.localtime()
    clock_text = time.strftime("%I:%M %p", _now) + "  " + time.strftime("%a, %b", _now) + f" {_now.tm_mday}"

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>New Tab</title>
<style>
*{{box-sizing:border-box;font-family:'Segoe UI',Inter,system-ui,sans-serif}}
html,body{{height:100%;margin:0;overflow:hidden}}
body{{{bg_css}color:{fg};display:flex;flex-direction:column;height:100vh;height:100dvh}}
body.designed::before{{content:"";position:fixed;inset:0;pointer-events:none;opacity:.5;
 background-image:radial-gradient({fg} 1px,transparent 1px);background-size:26px 26px;
 -webkit-mask-image:radial-gradient(ellipse at 50% 40%,transparent 55%,black 100%);
 mask-image:radial-gradient(ellipse at 50% 40%,transparent 55%,black 100%)}}
body>*{{position:relative;z-index:1}}
.topbar{{display:flex;justify-content:space-between;align-items:center;padding:14px 18px 0;position:relative;z-index:30}}
.clock-pill{{display:inline-flex;align-items:center;gap:7px;background:{panel_bg};backdrop-filter:blur(14px);border:1px solid {panel_border};border-radius:999px;padding:7px 13px;font-size:12.5px;color:{fg}}}
.clock-pill svg{{display:block}}
.theme-pill{{position:relative;display:inline-flex;align-items:center;gap:7px;background:{panel_bg};
 backdrop-filter:blur(14px);border:1px solid {panel_border};border-radius:999px;padding:6px 8px 6px 12px}}
.theme-pill .theme-btn{{display:inline-flex;align-items:center;gap:5px;background:transparent;color:{fg};
 border:none;font-size:12.5px;cursor:pointer;padding:2px 3px 2px 0}}
.theme-pill svg{{display:block;flex:none}}
.theme-menu{{position:absolute;top:calc(100% + 8px);right:0;min-width:156px;display:none;flex-direction:column;
 background:{panel_bg};backdrop-filter:blur(18px);border:1px solid {panel_border};border-radius:14px;
 padding:5px;box-shadow:0 16px 40px rgba(8,14,40,.35);z-index:30}}
.theme-menu.open{{display:flex}}
.theme-menu button{{display:flex;align-items:center;gap:9px;width:100%;background:transparent;color:{fg};
 border:none;border-radius:9px;padding:8px 10px;font-size:12.5px;cursor:pointer;text-align:left}}
.theme-menu button:hover{{background:{tile_bg}}}
.theme-menu button.active{{font-weight:700}}
.theme-menu button.active::after{{content:"";margin-left:auto;width:7px;height:7px;border-radius:50%;background:#0a84ff}}
.search-ic{{display:inline-flex;color:{fg_dim}}}
.err-ic{{display:flex;justify-content:center;color:{fg_dim}}}
.hero{{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;align-items:center;justify-content:center;
 padding:6px 16px 2px;text-align:center;overflow:hidden}}
.logo{{width:clamp(80px,14vh,122px);height:auto;object-fit:contain;filter:drop-shadow(0 10px 26px rgba(0,140,255,.40))}}
h1{{font-size:clamp(32px,7vh,54px);line-height:1.05;margin:10px 0 4px;letter-spacing:-.5px;text-shadow:{text_shadow}}}
.tagline{{font-size:clamp(14px,2.2vh,18px);color:{fg_dim};margin:0 0 clamp(14px,3vh,26px)}}
.search{{width:min(620px,94%);display:flex;align-items:center;gap:10px;overflow:hidden;background:{search_bg};
 backdrop-filter:blur(18px);border:1px solid {search_border};border-radius:999px;padding:6px 7px 6px 20px;
 box-shadow:{search_shadow}}}
.search input{{flex:1;min-width:0;border:none;background:transparent;color:{fg};font-size:15px;outline:none}}
.search input::placeholder{{color:{fg_dim}}}
.search button{{width:38px;height:38px;flex:none;border-radius:50%;border:none;background:rgba(10,132,255,.85);color:#fff;font-size:17px;cursor:pointer}}
.search button:hover{{background:#1fb6ff}}
.search:focus-within{{border-color:#38b6ff;box-shadow:0 0 0 3px rgba(56,182,255,.28),{search_shadow}}}
.tiles{{display:flex;gap:10px 12px;flex-wrap:wrap;justify-content:center;margin-top:clamp(14px,3vh,24px);max-width:100%}}
.tile{{width:88px;display:flex;flex-direction:column;align-items:center;gap:7px;cursor:pointer}}
.tile-icon{{width:60px;height:60px;border-radius:17px;background:{tile_bg};backdrop-filter:blur(12px);
 border:1px solid {panel_border};display:flex;align-items:center;justify-content:center;overflow:hidden;transition:all .18s}}
.tile-icon img{{width:36px;height:36px;border-radius:9px}}
.fallback{{width:36px;height:36px;border-radius:50%;background:#0a84ff;color:#fff;align-items:center;justify-content:center;font-weight:700;font-size:17px}}
.tile-name{{font-size:12px;color:{fg};max-width:88px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-shadow:{text_shadow}}}
.tile:hover .tile-icon{{background:{tile_hover};transform:translateY(-3px)}}
.footer{{display:flex;justify-content:center;align-items:flex-end;padding:10px 18px 16px}}
.quick-actions{{display:inline-flex;flex-wrap:wrap;justify-content:center;gap:4px;background:{panel_bg};backdrop-filter:blur(16px);border:1px solid {panel_border};border-radius:999px;padding:6px}}
.quick-actions a{{display:inline-flex;align-items:center;gap:7px;padding:7px 15px;border-radius:999px;font-size:12.5px;color:{fg}}}
.quick-actions a:hover{{background:{tile_bg}}}
.quick-actions svg{{display:block}}
.secure{{flex:none;display:flex;gap:8px;align-items:center;background:{panel_bg};backdrop-filter:blur(16px);
 border:1px solid {panel_border};border-radius:999px;padding:9px 15px;font-size:12.5px}}
.dot{{width:9px;height:9px;border-radius:50%;background:#2ee59d}}
.modal{{position:fixed;inset:0;background:rgba(8,12,32,.55);display:none;align-items:center;justify-content:center;z-index:10}}
.modal.open{{display:flex}}
.dialog{{background:{panel_bg if light_ui else "#1b2340"};color:{fg};border:1px solid {panel_border};border-radius:18px;padding:24px;width:min(400px,90vw)}}
.dialog h3{{margin:0 0 16px}} .dialog input{{width:100%;margin-bottom:12px;background:transparent;
 color:{fg};border:1px solid {panel_border};border-radius:10px;padding:10px 12px}}
.dialog .rowb{{display:flex;gap:10px;justify-content:flex-end}}
.dialog button{{border:none;border-radius:10px;padding:9px 16px;cursor:pointer;background:{tile_bg};color:{fg}}}
.dialog button.primary{{background:#0a84ff;color:#fff;font-weight:600}}
a{{color:{fg};text-decoration:none}}
@media (max-width:640px){{.quick-actions a{{padding:6px 10px;font-size:12px}}}}
@media (max-height:640px){{.logo{{width:64px}}h1{{font-size:32px;margin-top:6px}}.tile-icon{{width:52px;height:52px;border-radius:15px}}
.tile-icon img{{width:31px;height:31px}}.tile{{width:78px}}.tagline{{margin-bottom:12px}}.search button{{width:34px;height:34px}}}}
@media (max-height:540px){{.topbar{{padding:6px 12px 0}}.theme-pill{{padding:4px 10px}}.logo{{width:36px}}h1{{font-size:24px;margin:5px 0 2px}}
.tagline{{font-size:12px;margin-bottom:7px}}.search{{padding:3px 5px 3px 15px}}.search button{{width:30px;height:30px;font-size:14px}}
.tiles{{margin-top:8px;gap:5px 9px}}.tile-icon{{width:40px;height:40px;border-radius:12px}}.tile-icon img{{width:24px;height:24px}}
.tile{{width:66px;gap:4px}}.tile-name{{font-size:11px;max-width:66px}}.footer{{padding:4px 10px 8px}}.quick-actions a{{padding:5px 10px;font-size:11.5px}}}}
</style></head><body class="{designed_cls.strip()}">
<header class="topbar"><div class="clock-pill">{_icon('clock', 14)}<span id="clockText">{clock_text}</span></div><div class="theme-pill"><span id="themeIcon">{_icon('sun' if theme=='light' else 'moon', 15)}</span><button type="button" class="theme-btn" id="themeBtn" onclick="toggleThemeMenu(event)"><span id="themeLabel">{mode.title() if mode else theme.title()}</span>{_icon('chevron-down', 13)}</button><div class="theme-menu" id="themeMenu">
<button type="button" data-mode="light" class="{'active' if mode=='light' else ''}" onclick="pickTheme('light')">{_icon('sun', 15)}<span>Light</span></button>
<button type="button" data-mode="dark" class="{'active' if mode=='dark' else ''}" onclick="pickTheme('dark')">{_icon('moon', 15)}<span>Dark</span></button>
<button type="button" data-mode="system" class="{'active' if mode=='system' else ''}" onclick="pickTheme('system')">{_icon('monitor', 15)}<span>System</span></button>
</div></div></header>
<main class="hero">
<img class="logo" src="{_e(logo_url)}" alt="Windcros">
<h1>Windcros</h1><p class="tagline">Explore without boundaries.</p>
<form class="search" onsubmit="submitSearch(event)"><span class="search-ic">{_icon('search', 17)}</span>
<input id="q" placeholder="Search the web..." autocomplete="off">
<button type="submit" title="Search">→</button></form>
<div class="tiles">{tiles}
<a class="tile" href="#" onclick="openAdd(event)"><span class="tile-icon"><span style="font-size:26px;font-weight:300">+</span></span><span class="tile-name">Add Shortcut</span></a>
</div></main>
<footer class="footer"><nav class="quick-actions">
<a href="windcros://bookmarks">{_icon('star', 15)} Bookmarks</a>
<a href="windcros://history">{_icon('history', 15)} History</a>
<a href="windcros://downloads">{_icon('download', 15)} Downloads</a>
<a href="windcros://settings">{_icon('settings', 15)} Settings</a>
</nav></footer>
<div class="modal" id="addModal"><div class="dialog"><h3>Add shortcut</h3>
<input id="scName" placeholder="Name"><input id="scUrl" placeholder="https://example.com">
<div class="rowb"><button onclick="closeAdd()">Cancel</button>
<button class="primary" onclick="saveShortcut()">Add</button></div></div></div>
<script>
function bridge(){{return window.windcros;}}
function submitSearch(e){{e.preventDefault();var q=document.getElementById('q').value;if(bridge())bridge.search(q);}}
function setTheme(v){{if(bridge())bridge.setTheme(v);}}
function toggleThemeMenu(e){{e.stopPropagation();document.getElementById('themeMenu').classList.toggle('open');}}
function pickTheme(v){{var m=document.getElementById('themeMenu');m.classList.remove('open');
 document.querySelectorAll('.theme-menu button').forEach(function(b){{b.classList.toggle('active',b.dataset.mode===v);}});
 document.getElementById('themeLabel').textContent=v.charAt(0).toUpperCase()+v.slice(1);
 if(bridge())bridge.setTheme(v);}}
document.addEventListener('click',function(e){{var m=document.getElementById('themeMenu');if(m&&!e.target.closest('.theme-pill'))m.classList.remove('open');}});
function toggleList(id){{document.getElementById(id).classList.toggle('open');}}
function openAdd(e){{e.preventDefault();document.getElementById('addModal').classList.add('open');}}
function closeAdd(){{document.getElementById('addModal').classList.remove('open');}}
function saveShortcut(){{var n=document.getElementById('scName').value.trim();var u=document.getElementById('scUrl').value.trim();
 if(!n||!u)return; if(bridge())bridge.addShortcut(n,u); closeAdd(); setTimeout(function(){{bridge().reloadPage();}},150);}}
window.windcros = new Proxy({{}}, {{ get: function(_, prop) {{
  return function() {{
    var u = 'windcros://bridge/' + String(prop);
    var args = Array.prototype.slice.call(arguments);
    if (args.length) {{ var q = new URLSearchParams(); args.forEach(function(v, i) {{ q.set('a' + i, String(v)); }}); u += '?' + q.toString(); }}
    var a = document.createElement('a'); a.href = u; document.body.appendChild(a); a.click(); a.remove();
  }};
}}}});
function updateClock(){{var d=new Date();var el=document.getElementById('clockText');if(el){{el.textContent=d.toLocaleTimeString([],{{hour:'2-digit',minute:'2-digit'}})+'  '+d.toLocaleDateString([],{{weekday:'short',month:'short',day:'numeric'}});}}}}
updateClock(); setInterval(updateClock, 10000);
document.getElementById('q').focus();
</script></body></html>"""


def history_html(rows, theme) -> str:
    items = ""
    for r in rows:
        items += (f'<div class="row"><img src="{_e(favicon_url(r["url"]))}" alt="">'
                  f'<div class="grow"><a class="t" href="{_e(r["url"])}">{_e(r.get("title") or r["url"])}</a>'
                  f'<div class="u">{_e(r["url"])}</div></div>'
                  f'<span class="when">{_e(_time(r["visited_at"]))}</span>'
                  f'<button class="btn" onclick="delItem({r["id"]})">✕</button></div>')
    body = items or '<div class="empty">No browsing history yet.<br>Pages you visit will appear here.</div>'
    return _page("History", theme, f'<h1>History</h1><p class="sub">Pages you have visited.</p>{body}'
                 '<p style="margin-top:18px"><button class="btn danger" onclick="clearAll()">Clear all history</button></p>'
                 '<script>function delItem(id){bridge().deleteHistory(id);setTimeout(()=>bridge().reloadPage(),120);}'
                 'function clearAll(){if(confirm("Clear all history?")){bridge().clearHistory();setTimeout(()=>bridge().reloadPage(),120);}}</script>')


def bookmarks_html(rows, theme) -> str:
    items = ""
    for r in rows:
        items += (f'<div class="row"><img src="{_e(favicon_url(r["url"]))}" alt="">'
                  f'<div class="grow"><a class="t" href="{_e(r["url"])}">{_e(r.get("title") or r["url"])}</a>'
                  f'<div class="u">{_e(r["url"])}</div></div>'
                  f'<span class="when">{_e(_time(r["created_at"]))}</span>'
                  f'<button class="btn" onclick="delItem({r["id"]})">Remove</button></div>')
    body = items or '<div class="empty">No bookmarks yet.<br>Press Ctrl+D on any page to bookmark it.</div>'
    return _page("Bookmarks", theme, f'<h1>Bookmarks</h1><p class="sub">Your saved pages.</p>{body}'
                 '<script>function delItem(id){bridge().deleteBookmark(id);setTimeout(()=>bridge().reloadPage(),120);}</script>')


def downloads_html(rows, theme) -> str:
    items = ""
    for r in rows:
        total = r.get("total_bytes") or -1
        received = r.get("received_bytes") or 0
        pct = int(received * 100 / total) if total > 0 else 0
        state = r.get("state", "")
        label = {"completed": "Completed", "in_progress": f"Downloading… {pct}%", "paused": "Paused",
                 "cancelled": "Cancelled", "failed": "Failed"}.get(state, state)
        buttons = ""
        if state == "in_progress":
            buttons = f'<button class="btn" onclick="bridge().pauseDownload({r["id"]})">Pause</button>'
        elif state == "paused":
            buttons = f'<button class="btn" onclick="bridge().resumeDownload({r["id"]})">Resume</button>'
        if state == "completed":
            buttons += f'<button class="btn" onclick="bridge().openDownload({r["id"]})">Open</button>'
        buttons += f'<button class="btn" onclick="bridge().openDownloadFolder({r["id"]})">Folder</button>'
        if state not in ("completed",):
            buttons += f'<button class="btn" onclick="bridge().cancelDownload({r["id"]})">Cancel</button>'
        size_txt = f'{human_bytes(received)}' + (f' of {human_bytes(total)}' if total > 0 else '')
        items += (f'<div class="row"><div class="grow"><div class="t">{_e(r.get("filename") or r["path"])}</div>'
                  f'<div class="u">{_e(label)} · {size_txt}</div>'
                  f'<div class="bar"><div style="width:{pct}%"></div></div></div>{buttons}'
                  f'<button class="btn" onclick="delItem({r["id"]})">✕</button></div>')
    body = items or '<div class="empty">No downloads yet.<br>Files you download will appear here.</div>'
    return _page("Downloads", theme, f'<h1>Downloads</h1><p class="sub">Files downloaded in Windcros.</p>{body}'
                 '<p style="margin-top:18px"><button class="btn danger" onclick="clearAll()">Remove all from list</button></p>'
                 '<script>function delItem(id){bridge().deleteDownload(id);setTimeout(()=>bridge().reloadPage(),120);}'
                 'function clearAll(){bridge().clearDownloads();setTimeout(()=>bridge().reloadPage(),120);}</script>')


def settings_html(settings, theme) -> str:
    engines = ""
    for key, label in [("google", "Google"), ("duckduckgo", "DuckDuckGo"), ("bing", "Bing"), ("brave", "Brave"), ("custom", "Custom…")]:
        sel = "selected" if settings.get("search_engine") == key else ""
        engines += f'<option value="{key}" {sel}>{label}</option>'
    walls = ""
    for name in WALLPAPERS:
        sel = "selected" if settings.get("wallpaper") == name else ""
        label = {"vector": "Vector wings (follows theme)", "gradient": "Designed gradient (follows theme)"}.get(name, name.title())
        walls += f'<option value="{name}" {sel}>{label}</option>'
    theme_opts = "".join(f'<option value="{v}" {"selected" if settings.get("theme")==v else ""}>{v.title()}</option>'
                           for v in ("dark", "light", "system"))

    def chk(key):
        return "checked" if settings.get(key) else ""

    body = f"""
<h1>Settings</h1><p class="sub">Make Windcros yours. Changes save automatically.</p>
<div class="card"><h2>Appearance</h2>
<label>Theme <select onchange="bridge().setTheme(this.value)">{theme_opts}</select></label><br><br>
<label>New-tab wallpaper <select onchange="bridge().setWallpaper(this.value)">{walls}</select></label>
<button class="btn" onclick="bridge().chooseWallpaper()" style="margin-left:10px">Choose image…</button>
<p class="sub" style="margin-top:10px">Custom: {_e(settings.get('custom_wallpaper') or 'none')}</p></div>
<div class="card"><h2>Search &amp; homepage</h2>
<label>Search engine <select onchange="bridge().setSearchEngine(this.value)">{engines}</select></label><br><br>
<label>Custom search URL <input id="customUrl" value="{_e(settings.get('custom_search_url'))}" placeholder="https://example.com/search?q={{q}}" style="width:340px"> <button class="btn" onclick="bridge().setCustomSearchUrl(document.getElementById('customUrl').value)">Save</button></label><br><br>
<label>Homepage <input id="homeUrl" value="{_e(settings.get('homepage'))}" style="width:340px"> <button class="btn" onclick="bridge().setHomepage(document.getElementById('homeUrl').value)">Save</button></label></div>
<div class="card"><h2>Downloads</h2>
<label>Folder <input value="{_e(settings.get('download_dir') or 'Downloads/Windcros')}" readonly style="width:340px">
<button class="btn" onclick="bridge().browseDownloadDir()">Browse…</button></label>
<label class="check"><input type="checkbox" {chk('ask_download_location')} onchange="bridge().setBool('ask_download_location', this.checked)"> Ask where to save each file before downloading</label></div>
<div class="card"><h2>Privacy &amp; behaviour</h2>
<label class="check"><input type="checkbox" {chk('enable_javascript')} onchange="bridge().setBool('enable_javascript', this.checked)"> Enable JavaScript</label>
<label class="check"><input type="checkbox" {chk('block_images')} onchange="bridge().setBool('block_images', this.checked)"> Block images on websites</label>
<label class="check"><input type="checkbox" {chk('storage_notifications')} onchange="bridge().setBool('storage_notifications', this.checked)"> Show a status popup when a site stores data (local storage / cache)</label>
<label class="check"><input type="checkbox" {chk('disable_gpu')} onchange="bridge().setBool('disable_gpu', this.checked)"> Disable GPU acceleration (takes effect after restart; helps some older graphics drivers)</label>
<label class="check"><input type="checkbox" {chk('block_third_party_cookies')} onchange="bridge().setBool('block_third_party_cookies', this.checked)"> Block third-party cookies</label>
<label class="check"><input type="checkbox" {chk('restore_session')} onchange="bridge().setBool('restore_session', this.checked)"> Restore previous session on startup</label>
<label class="check"><input type="checkbox" {chk('show_bookmarks_bar')} onchange="bridge().setBool('show_bookmarks_bar', this.checked)"> Show bookmarks bar</label></div>
<div class="card"><h2>Discord Rich Presence</h2>
<p class="sub">Show what you're browsing in your Discord status (application ID 1581973596123697154). Off by default; nothing is shared
unless you enable it and Discord is running.</p>
<label class="check"><input type="checkbox" {chk('discord_rpc_enabled')} onchange="bridge().setBool('discord_rpc_enabled', this.checked)"> Enable Discord Rich Presence</label>
<label class="check"><input type="checkbox" {chk('discord_show_title')} onchange="bridge().setBool('discord_show_title', this.checked)"> Show current page title</label>
<label class="check"><input type="checkbox" {chk('discord_show_domain')} onchange="bridge().setBool('discord_show_domain', this.checked)"> Show current site domain (instead of a generic status)</label>
<label class="check"><input type="checkbox" {chk('discord_show_elapsed')} onchange="bridge().setBool('discord_show_elapsed', this.checked)"> Show elapsed time</label>
<label>Activity <select onchange="bridge().setDiscordMode(this.value)">
<option value="current_page" {'selected' if settings.get('discord_mode','current_page')=='current_page' else ''}>Current page</option>
<option value="generic" {'selected' if settings.get('discord_mode')=='generic' else ''}>Just “Windcros is running”</option></select></label><br><br>
<label>Custom status line <input id="discordState" value="{_e(settings.get('discord_custom_state'))}" placeholder="e.g. Vibing on the web" style="width:300px"> <button class="btn" onclick="bridge().setDiscordState(document.getElementById('discordState').value)">Save</button></label>
<p style="margin-top:12px"><button class="btn" onclick="bridge().promptDiscord()">Show the startup prompt again</button></p></div>
<div class="card"><h2>Behaviour</h2>
<label>On startup (when not restoring a session)
<select onchange="bridge().setStartupMode(this.value)">
<option value="homepage" {'selected' if settings.get('startup_mode','homepage')=='homepage' else ''}>Homepage</option>
<option value="newtab" {'selected' if settings.get('startup_mode')=='newtab' else ''}>New Tab</option></select></label><br><br>
<label>Default zoom for new tabs
<select onchange="bridge().setDefaultZoom(this.value)">{''.join(f'<option value="{z}" {"selected" if str(settings.get("default_zoom",100))==str(z) else ""}>{z}%</option>' for z in (50,67,75,80,90,100,110,125,150,175,200))}</select></label>
<p class="sub" style="margin-top:10px">Applied to the current tab immediately, and to every new tab.</p></div>
<div class="card"><h2>Updates</h2>
<p class="sub">Windcros checks GitHub Releases for newer builds and shows a small popup when one is available. Downloads are verified against the release SHA-256 checksum before installing.</p>
<label class="check"><input type="checkbox" {chk('auto_check_updates')} onchange="bridge().setBool('auto_check_updates', this.checked)"> Check for updates automatically on startup</label>
<label>Repository <input id="updateRepo" value="{_e(settings.get('update_repo','Samiyyan/windcros'))}" style="width:260px"> <button class="btn" onclick="bridge().setUpdateRepo(document.getElementById('updateRepo').value)">Save</button></label><br><br>
<label>Channel <select onchange="bridge().setUpdateChannel(this.value)">
<option value="stable" {'selected' if settings.get('update_channel','stable')=='stable' else ''}>Stable releases</option>
<option value="all" {'selected' if settings.get('update_channel')=='all' else ''}>All releases (incl. pre-releases)</option></select></label>
<button class="btn" onclick="bridge().checkForUpdates()" style="margin-left:12px">Check now</button></div>
<div class="card"><h2>Browsing data</h2>
<p class="sub">Remove history and download records stored by Windcros.</p>
<button class="btn danger" onclick="if(confirm('Clear history and download list?'))bridge().clearBrowsingData()">Clear browsing data</button></div>
<p class="sub">Windcros { _e(settings.get('_version','1.0.0')) } · Settings file: {_e(settings.get('_path',''))}</p>
<script>function setTimeoutReload(){{}}</script>"""
    return _page("Settings", theme, body)


def help_html(theme) -> str:
    rows = [
        ("New tab", "Ctrl+T"), ("Close tab", "Ctrl+W"), ("Next / previous tab", "Ctrl+Tab / Ctrl+Shift+Tab"),
        ("Switch to tab 1–9", "Ctrl+1 … Ctrl+9"), ("Address bar", "Ctrl+L"), ("Find in page", "Ctrl+F"),
        ("Reload", "Ctrl+R or F5"), ("Stop loading", "Esc"), ("Bookmark this page", "Ctrl+D"),
        ("History", "Ctrl+H"), ("Downloads", "Ctrl+J"), ("Clear browsing data", "Ctrl+Shift+Delete"),
        ("Zoom in / out / reset", "Ctrl++ / Ctrl+- / Ctrl+0"), ("Back / forward", "Alt+← / Alt+→"),
        ("Home", "Alt+Home"),
    ]
    trs = "".join(f"<tr><td>{_e(a)}</td><td><kbd>{_e(b)}</kbd></td></tr>" for a, b in rows)
    return _page("Help & Shortcuts", theme,
                 f'<h1>Keyboard shortcuts</h1><p class="sub">Windcros works best from the keyboard.</p>'
                 f'<div class="card"><table class="kbd">{trs}</table></div>'
                 f'<div class="card"><h2>About Windcros</h2><p class="sub">A modern, open-source browser built with Python, '
                 f'PyQt6 and Chromium (Qt WebEngine). Explore without boundaries.</p></div>')


def error_html(url: str, theme: str) -> str:
    host = _e(url)
    return _page("Page failed to load", theme,
                 f'<div style="text-align:center;padding-top:12vh"><div class="err-ic">{_icon("compass", 64)}</div>'
                 f'<h1>Can\'t reach this page</h1><p class="sub">Windcros couldn\'t load<br><b>{host}</b></p>'
                 f'<p>Check your connection and try again.</p>'
                 f'<button class="btn primary" onclick="bridge().reloadPage()">Try again</button> '
                 f'<button class="btn" onclick="bridge().goHome()">Go to homepage</button></div>')


def _page(title: str, theme: str, body: str) -> str:
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{_e(title)}</title>
<style>{_css(theme)}</style></head><body><div class="wrap">{body}</div>
<script>function bridge(){{return window.windcros;}}
window.windcros = new Proxy({{}}, {{ get: function(_, prop) {{
  return function() {{
    var u = 'windcros://bridge/' + String(prop);
    var args = Array.prototype.slice.call(arguments);
    if (args.length) {{ var q = new URLSearchParams(); args.forEach(function(v, i) {{ q.set('a' + i, String(v)); }}); u += '?' + q.toString(); }}
    var a = document.createElement('a'); a.href = u; document.body.appendChild(a); a.click(); a.remove();
  }};
}}}});</script>
</body></html>"""
