"""HTML generation for Windcros internal pages (pure stdlib, testable)."""
from __future__ import annotations

import html
import time
from urllib.parse import quote

from .url_utils import favicon_url, human_bytes

WALLPAPERS = ["sunset", "ocean", "forest", "aurora", "gradient"]


def _e(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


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
                logo_url="windcros://assets/logo.png", wallpaper_url=None) -> str:
    dark = theme == "dark"
    if wallpaper_url:
        bg = wallpaper_url
    elif custom_wallpaper:
        bg = "windcros://assets/custom-wallpaper"
    elif wallpaper_name == "gradient":
        bg = ""
    else:
        bg = f"windcros://assets/wallpapers/{_e(wallpaper_name)}.svg"
    bg_css = f"background-image:url('{bg}');background-size:cover;background-position:center;" if bg else \
        "background:linear-gradient(135deg,#101d52 0%,#27408f 45%,#b35aa6 78%,#ff9e5e 100%);"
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

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>New Tab</title>
<style>
*{{box-sizing:border-box;font-family:'Segoe UI',Inter,system-ui,sans-serif}}
html,body{{height:100%;margin:0;overflow:hidden}}
body{{{bg_css}color:#fff}}
.theme-pill{{position:absolute;top:18px;right:20px;display:flex;align-items:center;gap:8px;
 background:rgba(13,20,48,.55);backdrop-filter:blur(14px);border:1px solid rgba(255,255,255,.22);
 border-radius:999px;padding:8px 14px}}
.theme-pill select{{background:transparent;color:#fff;border:none;font-size:13px;cursor:pointer}}
.theme-pill select option{{color:#111}}
.hero{{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:20px 20px 110px}}
.logo{{width:128px;height:112px;object-fit:contain;filter:drop-shadow(0 10px 26px rgba(0,140,255,.45))}}
h1{{font-size:56px;margin:6px 0 2px;letter-spacing:-.5px;text-shadow:0 4px 24px rgba(0,0,0,.35)}}
.tagline{{font-size:18px;opacity:.92;margin:0 0 30px;text-shadow:0 2px 12px rgba(0,0,0,.4)}}
.search{{width:min(720px,92vw);display:flex;align-items:center;gap:10px;background:rgba(255,255,255,.16);
 backdrop-filter:blur(18px);border:1px solid rgba(255,255,255,.45);border-radius:999px;padding:7px 8px 7px 22px;
 box-shadow:0 12px 40px rgba(10,20,80,.28)}}
.search input{{flex:1;border:none;background:transparent;color:#fff;font-size:16px;outline:none}}
.search input::placeholder{{color:rgba(255,255,255,.85)}}
.search button{{width:40px;height:40px;border-radius:50%;border:none;background:rgba(255,255,255,.35);color:#fff;font-size:18px;cursor:pointer}}
.search button:hover{{background:rgba(255,255,255,.55)}}
.tiles{{display:flex;gap:14px;flex-wrap:wrap;justify-content:center;margin-top:26px;max-width:900px}}
.tile{{width:96px;display:flex;flex-direction:column;align-items:center;gap:8px;cursor:pointer}}
.tile-icon{{width:68px;height:68px;border-radius:20px;background:rgba(255,255,255,.20);backdrop-filter:blur(12px);
 border:1px solid rgba(255,255,255,.35);display:flex;align-items:center;justify-content:center;overflow:hidden}}
.tile-icon img{{width:40px;height:40px;border-radius:10px}}
.fallback{{width:40px;height:40px;border-radius:50%;background:#0a84ff;color:#fff;align-items:center;justify-content:center;font-weight:700;font-size:18px}}
.tile-name{{font-size:12.5px;text-shadow:0 1px 8px rgba(0,0,0,.5)}}
.tile:hover .tile-icon{{background:rgba(255,255,255,.34);transform:translateY(-3px)}}
.tile-icon{{transition:all .18s}}
.quick{{position:absolute;left:20px;bottom:20px;width:272px;background:rgba(13,20,48,.62);backdrop-filter:blur(16px);
 border:1px solid rgba(255,255,255,.22);border-radius:18px;padding:14px 16px}}
.quick h3{{margin:2px 0 10px;font-size:14px}}
.quick-row{{display:flex;justify-content:space-between;align-items:center;padding:9px 2px;cursor:pointer;border-radius:8px}}
.quick-row:hover{{background:rgba(255,255,255,.10)}}
.quick-list{{display:none;flex-direction:column;gap:2px;margin:4px 0 8px}}
.quick-list.open{{display:flex}}
.quick-item{{display:flex;gap:9px;align-items:center;padding:6px 8px;border-radius:8px;font-size:13px}}
.quick-item:hover{{background:rgba(255,255,255,.12)}}
.quick-item img{{width:17px;height:17px;border-radius:4px;background:#fff}}
.quick-item span{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.quick-empty{{color:rgba(255,255,255,.7);font-size:12px;padding:4px 8px}}
.secure{{position:absolute;right:20px;bottom:20px;display:flex;gap:8px;align-items:center;
 background:rgba(13,20,48,.62);backdrop-filter:blur(16px);border:1px solid rgba(255,255,255,.22);
 border-radius:999px;padding:10px 16px;font-size:12.5px}}
.dot{{width:9px;height:9px;border-radius:50%;background:#2ee59d}}
.modal{{position:fixed;inset:0;background:rgba(8,12,32,.55);display:none;align-items:center;justify-content:center}}
.modal.open{{display:flex}}
.dialog{{background:#1b2340;border:1px solid rgba(255,255,255,.25);border-radius:20px;padding:26px;width:min(400px,90vw)}}
.dialog h3{{margin:0 0 16px}} .dialog input{{width:100%;margin-bottom:12px;background:rgba(255,255,255,.10);
 color:#fff;border:1px solid rgba(255,255,255,.3);border-radius:10px;padding:10px 12px}}
.dialog .rowb{{display:flex;gap:10px;justify-content:flex-end}}
.dialog button{{border:none;border-radius:10px;padding:9px 16px;cursor:pointer;background:rgba(255,255,255,.16);color:#fff}}
.dialog button.primary{{background:#0a84ff;font-weight:600}}
a{{color:#fff;text-decoration:none}}
</style></head><body>
<div class="theme-pill"><span id="themeIcon">{'☾' if theme=='dark' else '☀'}</span><select id="themeSelect" onchange="setTheme(this.value)">
<option value="light" {'selected' if theme=='light' else ''}>Light</option>
<option value="dark" {'selected' if theme=='dark' else ''}>Dark</option>
<option value="system">System</option></select></div>
<main class="hero">
<img class="logo" src="{_e(logo_url)}" alt="Windcros">
<h1>Windcros</h1><p class="tagline">Explore without boundaries.</p>
<form class="search" onsubmit="submitSearch(event)"><span>⌕</span>
<input id="q" placeholder="Search the web..." autocomplete="off">
<button type="submit" title="Search">→</button></form>
<div class="tiles">{tiles}
<a class="tile" href="#" onclick="openAdd(event)"><span class="tile-icon"><span style="font-size:30px;font-weight:300">+</span></span><span class="tile-name">Add Shortcut</span></a>
</div></main>
<aside class="quick"><h3>⚡ Quick Access</h3>
<div class="quick-row" onclick="toggleList('bmList')"><span>☆&nbsp; Bookmarks</span><span>›</span></div>
<div class="quick-list" id="bmList">{bm_items}</div>
<div class="quick-row" onclick="toggleList('histList')"><span>↺&nbsp; History</span><span>›</span></div>
<div class="quick-list" id="histList">{hist_items}</div></aside>
<div class="secure">🛡 Your browsing is secure <span class="dot"></span></div>
<div class="modal" id="addModal"><div class="dialog"><h3>Add shortcut</h3>
<input id="scName" placeholder="Name"><input id="scUrl" placeholder="https://example.com">
<div class="rowb"><button onclick="closeAdd()">Cancel</button>
<button class="primary" onclick="saveShortcut()">Add</button></div></div></div>
<script src="qwebchannel:///./qwebchannel.js"></script>
<script>
function bridge(){{return window.windcros;}}
function submitSearch(e){{e.preventDefault();var q=document.getElementById('q').value;if(bridge())bridge.search(q);}}
function setTheme(v){{if(bridge())bridge.setTheme(v);}}
function toggleList(id){{document.getElementById(id).classList.toggle('open');}}
function openAdd(e){{e.preventDefault();document.getElementById('addModal').classList.add('open');}}
function closeAdd(){{document.getElementById('addModal').classList.remove('open');}}
function saveShortcut(){{var n=document.getElementById('scName').value.trim();var u=document.getElementById('scUrl').value.trim();
 if(!n||!u)return; if(bridge())bridge.addShortcut(n,u); closeAdd(); setTimeout(function(){{bridge().reloadPage();}},150);}}
new QWebChannel(qt.webChannelTransport,function(ch){{window.windcros=ch.objects.bridge;}});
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
        label = {"completed": "Completed ✓", "in_progress": f"Downloading… {pct}%", "paused": "Paused",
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
        walls += f'<option value="{name}" {sel}>{name.title()}</option>'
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
<button class="btn" onclick="bridge().browseDownloadDir()">Browse…</button></label></div>
<div class="card"><h2>Privacy &amp; behaviour</h2>
<label class="check"><input type="checkbox" {chk('enable_javascript')} onchange="bridge().setBool('enable_javascript', this.checked)"> Enable JavaScript</label>
<label class="check"><input type="checkbox" {chk('disable_gpu')} onchange="bridge().setBool('disable_gpu', this.checked)"> Disable GPU acceleration (takes effect after restart; helps some older graphics drivers)</label>
<label class="check"><input type="checkbox" {chk('block_third_party_cookies')} onchange="bridge().setBool('block_third_party_cookies', this.checked)"> Block third-party cookies</label>
<label class="check"><input type="checkbox" {chk('restore_session')} onchange="bridge().setBool('restore_session', this.checked)"> Restore previous session on startup</label>
<label class="check"><input type="checkbox" {chk('show_bookmarks_bar')} onchange="bridge().setBool('show_bookmarks_bar', this.checked)"> Show bookmarks bar</label></div>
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
                 f'<div style="text-align:center;padding-top:12vh"><div style="font-size:64px">🧭</div>'
                 f'<h1>Can\'t reach this page</h1><p class="sub">Windcros couldn\'t load<br><b>{host}</b></p>'
                 f'<p>Check your connection and try again.</p>'
                 f'<button class="btn primary" onclick="bridge().reloadPage()">Try again</button> '
                 f'<button class="btn" onclick="bridge().goHome()">Go to homepage</button></div>')


def _page(title: str, theme: str, body: str) -> str:
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{_e(title)}</title>
<style>{_css(theme)}</style></head><body><div class="wrap">{body}</div>
<script src="qwebchannel:///./qwebchannel.js"></script>
<script>function bridge(){{return window.windcros;}}
new QWebChannel(qt.webChannelTransport,function(ch){{window.windcros=ch.objects.bridge;}});</script>
</body></html>"""
