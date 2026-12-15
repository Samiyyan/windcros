<p align="center">
  <img src="assets/logo.png" alt="Windcros logo" width="180">
</p>

# Windcros

<p align="center"><strong>Explore without boundaries.</strong></p>

<p align="center"><a href="https://samiyyan.github.io/windcros/">Homepage</a> · <a href="https://github.com/Samiyyan/windcros/releases">Releases</a></p>

A polished, modern, open-source desktop web browser built with **Python, PyQt6 and Chromium (Qt WebEngine)** — with its own distinctive interface: a custom frameless chrome, a wing logo, a scenic new-tab homepage with shortcuts and Quick Access, and light/dark/system themes.

![Windcros browser — real screenshot of the new-tab page](docs/screenshot-newtab.jpg)

## Features

- **Chromium rendering** via Qt WebEngine — modern web compatibility, PDF viewing, WebGL
- **Multiple tabs** — create, close, duplicate, switch (Ctrl+1–9, Ctrl+Tab), middle-click close, drag to reorder, right-click tab menu
- **Address bar** — URL or search in one box, with suggestions from your history/bookmarks, site-information lock button, and bookmark star
- **Search engines** — Google, DuckDuckGo, Bing, Brave, or your own template (Settings)
- **Navigation** — back / forward / reload / stop / home, per-tab zoom (Ctrl +/−/0)
- **Bookmarks & history** — SQLite-backed, searchable, with built-in manager pages (`windcros://bookmarks`, `windcros://history`); Ctrl+D bookmarks the current page, and an optional bookmarks bar is available in Settings
- **Download manager** — progress, pause/resume/cancel, open file/folder, a tray popover and a full page (`windcros://downloads`); Ctrl+J
- **Persistent profile** — cookies, cache, site data, settings and your open tabs (session restore) survive restarts
- **Popup/new-window handling**, custom **context menus** (open in new tab, copy link, save media/page, view source, inspect), and a **find-in-page** bar (Ctrl+F)
- **Useful error pages** with retry, and certificate-warning dialogs that never silently continue
- **Built-in pages** — `windcros://newtab`, `history`, `bookmarks`, `downloads`, `settings`, `help`
- **Themes & wallpapers** — dark / light / system chrome; new-tab wallpapers (Sunset, Ocean, Forest, Aurora, Gradient) or your own image
- **Keyboard shortcuts** everywhere (press Ctrl+? — see `windcros://help`)
- **Auto-updater** — checks GitHub Releases on startup (and on demand in Settings); a small popup announces new builds with a one-click **Update** (progress + SHA-256 verification, then the platform installer/AppImage/app replaces itself)
- **Discord Rich Presence** (optional, off by default) — show what you're browsing in your Discord status; privacy toggles for page title/domain, elapsed timer, custom status line (Settings → Discord Rich Presence)

## Install (prebuilt)

Grab the latest build below — every push to `main` produces a release:

| Platform | File |
|---|---|
| Windows | `Windcros-Setup-<version>.exe` (Inno Setup installer) |
| Linux | `Windcros-<version>-linux-portable.tar.gz` (**direct**: extract, run `./Windcros/Windcros` — no install/chmod) or `Windcros-<version>-x86_64.AppImage` (`chmod +x` and run) |
| macOS | `Windcros-<version>-macos-portable.zip` (**direct**: unzip, open `Windcros.app`) or `Windcros-<version>.dmg` (drag `Windcros.app` to Applications) |

> **macOS note:** builds are ad-hoc signed (no paid Apple Developer ID), so Gatekeeper may warn on first launch — right-click the app → Open. **Linux note:** keep the AppImage executable; it bundles its own Qt/Chromium runtime.

## Run from source

Requirements: **Python 3.11+** (3.12 recommended).

```bash
git clone https://github.com/<owner>/windcros.git
cd windcros
python -m pip install -r requirements.txt
python src/main.py            # optional: python src/main.py https://example.com
```

Windows shortcut: `run.bat` · Linux/macOS: `./run.sh`

User data (profile, history, settings) lives in the per-user app-data folder
(`%APPDATA%\Windcros` on Windows, `~/Library/Application Support/Windcros` on macOS, `$XDG_DATA_HOME/Windcros` or `~/.local/share/Windcros` on Linux).

## Build installers locally

```bash
python -m pip install -r requirements-dev.txt   # adds: PyInstaller + pytest
```

| Platform | Command | Output |
|---|---|---|
| Windows | `powershell -ExecutionPolicy Bypass -File build\build_windows.ps1` | `dist-artifacts\Windcros-Setup-<ver>.exe` (needs Inno Setup; falls back to a portable `.zip` locally) |
| Linux | `bash build/build_linux.sh` | `dist-artifacts/Windcros-<ver>-x86_64.AppImage` + `Windcros-<ver>-linux-portable.tar.gz` |
| macOS | `bash build/build_macos.sh` | `dist-artifacts/Windcros-<ver>.dmg` + `Windcros-<ver>-macos-portable.zip` |

All builds run `python -m PyInstaller windcros.spec` first — the spec collects PyQt6, QtWebEngine (including `QtWebEngineProcess`, ICU data and locales), QWebChannel, QtSvg and the `assets/` folder (logo + wallpapers).

## Tests

```bash
python -m pytest tests -q
```

The unit tests cover URL normalisation/search, the SQLite layer, settings persistence and internal-page rendering (no GUI required). `python build/smoke_test.py [url]` launches the real window and screenshots it (use `QT_QPA_PLATFORM=offscreen` for headless runs).

## Automated releases (GitHub Actions)

No manual per-platform builds. Two workflows live in `.github/workflows/`:

- **`ci.yml`** — on every push/PR: unit tests on Windows/Linux/macOS × Python 3.11/3.12, plus a full packaging smoke build per platform.
- **`release.yml`** — **every push to `main` automatically builds Windows, Linux and macOS and publishes a GitHub Release** with a unique, never-reused tag:

  ```
  v<VERSION>-<YYYYMMDD>.<run-number>-<short-sha>     e.g. v1.0.0-20261214.42-a1b2c3d
  ```

  The release contains the Windows installer, a Linux AppImage and a macOS DMG, per-platform `SHA256SUMS-*.txt` files, release notes generated from commits, plus the commit hash, build date and workflow-run link. A release is published **only if all three builds succeed**. Workflow runs for a branch are queued (never cancelled), and the tag is re-checked for existence immediately before creation, so simultaneous runs cannot create duplicate or overwritten tags. Previous releases stay available forever.

### Publishing a release

There are two ways — both fully automatic:

1. **Everyday flow (automatic per-push releases):** just merge/push to `main`. Bump `VERSION` (and `__version__` in `src/windcros/__init__.py`) in the same commit when you want the marketing version to change; the tag is generated for you.
2. **Manual stable release:** bump `VERSION` + `__version__`, commit, then tag and push:

   ```bash
   git tag v1.0.0
   git push origin v1.0.0
   ```

   That exact tag is used for the release (tags containing `-`, e.g. `v1.1.0-rc1`, are marked as pre-releases).

You can also trigger `release.yml` manually from the Actions tab (*Run workflow*).

> Platform status is honest: a release only appears when the Windows, Linux and macOS jobs in that run all pass — check the run's green checks before telling users a build exists.

## Project structure

```
assets/                 logo, icons, SVG wallpapers
build/                  platform build scripts, Inno Setup script, checksum tool
docs/                   README screenshot
src/
  main.py               entry point
  windcros/
    app.py              services wiring, launch
    main_window.py      custom chrome, toolbar, find bar, download tray, shortcuts
    tab.py / tabbar.py  per-tab view + progress; custom tab bar (drag reorder)
    browser_view.py     WebEngine page/view: popups, cert errors, context menu
    profile.py          persistent QWebEngineProfile + page settings
    downloads.py        download manager (pause/resume/cancel, tray data)
    internal.py         windcros:// scheme handler + JS bridge
    pages.py            HTML for new-tab/history/bookmarks/downloads/settings/help/error
    database.py         SQLite: history, bookmarks, downloads
    settings.py         JSON settings store
    theme.py / icons.py stylesheet themes, inline SVG icon set
    dialogs.py          about / shortcuts / clear-data / certificate dialogs
    discord_rpc.py      Discord Rich Presence (pypresence, off by default)
    updater.py / update_checker.py  GitHub Releases update checker/downloader
    url_utils.py, paths.py
tests/                  pytest unit tests
.github/workflows/      ci.yml, release.yml (+ composite build action)
windcros.spec           PyInstaller spec
```

## Tech notes & privacy

- Rendering, networking and site storage are Chromium's via Qt WebEngine; Windcros stores history/bookmarks/settings locally in your app-data folder. Nothing is sent anywhere except to the sites you visit (and the favicon service for shortcut icons on the new-tab page).
- Settings include JavaScript enable/disable, "block third-party cookies" (strongest available posture in Qt: no persistent cookies; applies after restart), GPU-acceleration opt-out for older drivers, and one-click clearing of history/download records/cache/cookies.
- MIT licensed (see [LICENSE](LICENSE)). Chromium/Qt are separate upstream projects under their own licenses.

## Contributing

Issues and PRs welcome — CI builds all three platforms on every PR. Please run `python -m pytest tests -q` and, if you touch UI/packaging, `python build/smoke_test.py`.
