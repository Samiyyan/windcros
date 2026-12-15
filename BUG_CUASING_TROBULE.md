# Windcros — Bug Register (BUG_CUASING_TROBULE)

Every bug found during design, development, CI/CD, packaging, and live testing of Windcros (Dec 2026), including root causes, fixes, and what is still open. Statuses: **Fixed** · **Mitigated** (worked around, root cause in Qt/Chromium) · **Open**.

---

## A. JavaScript bridge (page ↔ Python) — the worst cluster

### A1. QWebChannel client script is never served — all bridge calls silently dead
- **Symptom:** Theme picker, Settings toggles, new-tab search, add-shortcut, history/bookmark/download actions did nothing. Console: `QWebChannel is not defined`, later `bridge.setTheme is not a function` / `bridge.search is not a function`.
- **Root cause:** This PyQt6/Qt 6.10 build does not serve `qwebchannel:///./qwebchannel.js` (nor `qrc:/qtwebengine/qwebchannel.js`); the file is not present in the wheel either. Proven with a minimal harness in both `setHtml` and scheme-handler delivery modes.
- **Fix/Mitigation:** Replaced QWebChannel with a URL-intercept bridge: page JS creates `windcros://bridge/<action>?a0=…` anchor navigations → `BrowserPage.acceptNavigationRequest` → deferred dispatcher → existing `Bridge` slots. User-critical actions (theme options, bottom-bar links, error-page buttons, new-tab search) were additionally converted to plain anchors/forms so they work even if JS fails.
- **Status:** Mitigated (transport works); the underlying Chromium-side object weirdness (see A2) is **Open**.

### A2. `window.windcros` methods intermittently missing in real Chromium ("is not a function")
- **Symptom:** `bridge.setTheme is not a function`, `bridge.search is not a function` in the real app, while the identical script works in Node and in isolation tests.
- **Root cause:** Not fully identified. Works in Node VM and mini-harnesses; fails in the full `BrowserView`/`BrowserPage` stack. Suspects: interaction between the real page subclass/settings and script execution timing. **Open** — being mitigated action-by-action with JS-free anchors/forms (theme, search, navigation done; Settings selects still JS-dependent, see §K).

### A3. JS syntax error from f-string brace doubling (shim)
- **Symptom:** `Uncaught SyntaxError: Unexpected token ')'`, then `toggleThemeMenu is not defined`; clock stuck at `--:--`, theme/search dead.
- **Root cause:** The Proxy shim's final `}});` in rendered JS needed `}}}});` in the Python f-string source — one brace level short (regex replacement under-doubled the tail). One syntax error kills the whole script block.
- **Fix:** Corrected braces; all rendered page scripts now verified with `node --check` in CI-style checks. Lesson recorded: always syntax-check generated JS.

### A4. Error-page inline script brace bug
- **Symptom:** Offline-detection script dead (`SyntaxError: Unexpected identifier 'upd'`).
- **Root cause:** Extra `}` closed the IIFE early (same f-string doubling mistake).
- **Fix:** Corrected; verified with `node --check`.

### A5. Dispatcher type conversion silently failed for int/bool actions
- **Symptom:** Non-string bridge actions (delete history id, toggles) silently no-oped.
- **Root cause:** `from __future__ import annotations` makes `pyqtSlot` annotations strings (`"int"`/`"bool"`), but the dispatcher checked `annotation is int`/`is bool` (identity with types) — never matched.
- **Fix:** Accept both types and string names, explicit int-action map, raw-string retry fallback, debug tracebacks under `WINDCROS_DEBUG`.

### A6. Re-entrant execution inside `acceptNavigationRequest` froze clicks
- **Symptom:** Clicking bottom-bar links / theme options lagged or froze the PC.
- **Root cause:** Handlers and `tab.load()` (setHtml) ran synchronously inside Chromium's navigation-policy callback; reloading the tab mid-policy stalls Chromium.
- **Fix:** All bridge actions and intercepted page loads deferred via `QTimer.singleShot(0, …)`.

### A7. Theme menu visually present but unclickable (z-index)
- **Symptom:** Menu opened, clicking Dark/Light did nothing.
- **Root cause:** `body>*{z-index:1}` for header/hero/footer; hero (later sibling) painted above the header, so its box intercepted clicks meant for the dropdown.
- **Fix:** `.topbar{position:relative;z-index:30}`.

### A8. "System" could never be shown selected in the theme picker
- **Root cause:** The picker received only the *resolved* theme (dark/light); the `system` option had no selected logic.
- **Fix:** `theme_mode` plumbed through the scheme handler into `newtab_html`; active state rendered server-side.

---

## B. Scheme handler & page delivery (Qt 6.10 quirks)

### B1. `job.reply(QByteArray, QByteArray)` blocks indefinitely
- **Symptom:** Loading `windcros://newtab` hung the UI thread inside `reply()`.
- **Fix/Mitigation:** QBuffer-device reply works for small documents; primary delivery moved to `setHtml()` (see B3). **Mitigated.**

### B2. No `finished` signal on `QWebEngineUrlRequestJob` in this build
- **Symptom:** Connecting a cleanup handler raised `AttributeError` inside the handler slot, which Qt swallowed — the load then deadlocked (reply never sent). Verified via metaobject listing: only `destroyed/objectNameChanged/deleteLater` methods exist.
- **Fix:** No `finished` connections anywhere; device parented to the job, Qt owns job lifetime.

### B3. Large scheme-handler documents stall (≈8.7 KB new-tab page)
- **Symptom:** `loadFinished` never fired for document replies above a small size; with subresources the main thread blocked after `reply done`.
- **Fix/Mitigation:** Internal pages delivered via `setHtml(html, baseUrl=windcros://…)`; scheme handler kept only as fallback + asset serving. **Mitigated.**

### B4. Renamed/removed APIs in Qt 6.10 (startup crashes)
- `Flag.LocalAccessAllowedScheme` → actually `LocalAccessAllowed` (`AttributeError` at import, before first launch succeeded).
- `WebAttribute.ScreenOrientationLocked` — removed (`AttributeError` on first tab).
- `WebAttribute.ImagesEnabled` — removed; correct name is `AutoLoadImages` (crashed every tab creation when block-images was added).
- `QWebEngineView.linkHovered` — removed from the view; the signal lives on the **page** (`page().linkHovered`).
- `QWebEngineUrlScheme.Syntax` vs `SchemeSyntax` naming differs between builds.
- **Fix:** Updated to the 6.10 names; smoke tests caught each in turn.

### B5. `runJavaScript` called on the view instead of the page
- **Symptom:** `AttributeError: 'BrowserView' object has no attribute 'runJavaScript'` on every load + every storage poll — traceback spam froze clicks.
- **Fix:** `page().runJavaScript(...)` everywhere + try/except guards so JS-API errors can never spam/freeze the UI again.

### B6. Favicon tiles blank in new-tab shortcuts
- **Root cause:** `LocalContentCanAccessRemoteUrls=False` blocked remote favicon images from internal pages.
- **Fix:** Enabled for our trusted internal pages (remote pages unaffected); letter-tile fallback retained.

---

## C. Window chrome & layout

### C1. Frameless custom window: square corners, fake window buttons, no Snap Layouts
- **Symptom:** Sharp window corners on Windows 11, invented minimize/maximize/close buttons, manual resize grips (Windows-API-dependent).
- **Fix:** Native OS frame. Real rounded corners, real buttons, Snap Layouts, accessibility. Tab strip drag-to-move preserved via `startSystemMove()` on empty strip area + double-click maximize.

### C2. Duplicate logo + "Windcros" text in the tab strip
- **Symptom:** Logo/wordmark repeated below the OS title bar that already shows them.
- **Fix:** Removed from the tab strip entirely.

### C3. Tab strip far too tall, huge empty band
- **Root cause:** Scroll-area sizing let the strip grow; tab buttons sized by layout stretch.
- **Fix:** Fixed heights (strip 38px, tabs 28px, new-tab 28×28), scrollbars never reserve space, tighter margins.

### C4. Tab bar "zombie" duplicate buttons (ghost rows in screenshots)
- **Root cause:** Rebuild used `deleteLater()`; deferred deletions aren't processed by `processEvents()` and linger visibly during rapid rebuilds (title/url/icon signals fire constantly).
- **Fix:** Immediate `sip.delete` after removing from layout + rebuild signature caching (skip rebuild when nothing visible changed — YouTube fires title changes constantly).

### C5. Oversized everything, unorganized stylesheet
- **Fix:** Compacted metrics throughout (tabs 150×32→118×28, toolbar buttons 36→32px, address pill slimmer, base font 13→12px) and reorganized `theme.py` into labeled sections.

### C6. Address-bar completer popup was a raw sharp rectangle
- **Root cause:** No `QListView` styling — Qt's default popup leaked through.
- **Fix:** Styled popup (rounded 12px, padded items, accent selection), address pill radius 17px, `outline:none` kill the square focus frame.

### C7. Centred address bar collapsed to ~270px
- **Root cause:** Equal stretch factors on both sides + widget share math.
- **Fix:** Stretch factors 1/3/1, min-width 280px, max-width 780px.

---

## D. New-tab page

### D1. Absolute positioning everywhere → overlaps and clipping
- Theme pill, Quick Access, and secure badge were absolutely positioned; hero compensated with `padding-bottom:110px`. Any resize produced overlaps (link preview over Quick Access, clipped History row, disconnected badge).
- **Fix:** Normal flow layout — header (clock left, theme right) / hero (flex-1) / footer (bottom action pill). No absolute positioning except the modal.

### D2. Hero clipped at small window sizes (820×520, 700×460)
- **Root cause:** Fixed-size content in a `100%` hero with `overflow:hidden`.
- **Fix:** `clamp()` sizing throughout + two small-height breakpoints that scale logo/title/tiles/panels down. Verified by captures at 1920×1080, 1366×768, 1280×720, 820×520, 700×460.

### D3. Link-preview (status) label sat on top of Quick Access
- **Root cause:** Qt overlay positioned bottom-left (`_place_overlays`), exactly under the panel.
- **Fix:** Bottom-centre, above the bottom pill, width-capped at 46% of the window; storage toast stacks above it.

### D4. Clock showed `--:--`
- **Root cause:** A6/A3 (dead script block); also no server-side fallback.
- **Fix:** Server-rendered initial time + JS live updates every 10s.

### D5. History row title overflowed the row (the "glitch" screenshot)
- **Symptom:** Long unbroken URL tokens rendered over the timestamp and ✕ button, past the row edge.
- **Root cause:** Title is an inline `<a>`; inline boxes don't ellipsis/shrink in flex rows (`min-width:auto`).
- **Fix:** `display:block` + `min-width:0` on the title, `flex:none` on siblings — truncates with ellipsis.

### D6. Search bar depended entirely on JS bridge; Enter did nothing when bridge was dead
- **Fix:** Native GET form (`action=https://www.google.com/search`, `name="q"`) whenever the search template is a simple `?q=` endpoint (verified rendered form). JS bridge remains only as fallback for path-style custom templates.

### D7. "Your browsing is secure" badge
- Removed per user request (also misleading as a blanket claim). Site-info dialog still reports per-site connection state factually.

### D8. Emoji/symbol glyphs used as icons (⚡ 🛡 🧭 ☀ ☾ ⌕ ☆ ↺)
- **Fix:** All replaced with inline SVG icon set (stroke=currentColor) in `pages.py`. Guarded by a unit test asserting their absence.

---

## E. Themes & wallpapers

### E1. Light theme wasn't light (navy chrome, pale icons invisible on light surfaces)
- **Root cause:** Light palette intentionally kept deep-navy chrome; icons hard-coded `#cdd6f4`.
- **Fix:** Real light palette (light chrome/toolbar/text/borders) + theme-aware `chrome_icon_color()` everywhere (toolbar, find bar, menus, context menus — refreshed on theme change, tracked icon buttons).

### E2. Stored profile kept the old photo wallpaper; new defaults never appeared
- **Root cause:** Existing `settings.json` values win over new defaults; smoke scripts also wrote test values (theme/wallpaper/last-seen) into the *real* profile, overwriting the migration result (flag persisted, wallpaper reverted to gradient).
- **Fix:** One-time migrations (v1 sunset→vector, v2 gradient→vector with fresh flag, v3 GPU-off) in `Settings.load()`; dev smoke scripts documented as profile-mutating. Vector variant (dark/light) is selected by resolved theme at render time — verified `vector-dark.svg` vs `vector-light.svg` selection in both modes.

### E3. Vector background didn't change when clicking Dark/Light (user report)
- Compound cause: A2/A7 (click never reached Python) + E2 (profile wasn't on Vector at all). Both addressed; theme options are now plain links (see A1 mitigation).

---

## F. Performance / lag / crashes

### F1. Chromium GPU process crash-looping (whole-PC lag)
- **Evidence:** Repeated `Failed to create GLES3 context… Failed to create shared context for virtualization` in logs.
- **Fix:** GPU acceleration **off by default** (`disable_gpu=True` default + migration v3 → `QTWEBENGINE_DISABLE_GPU=1` + `--disable-gpu` before profile creation). Toggleable in Settings (restart required).

### F2. Storage polling ran JS on every tab every 2s
- **Fix:** 10s interval, hooked-tabs only, skipped when window hidden, **no injection/polling at all when notifications are off**, per-origin 30s notification throttle, 25-event batch cap.

### F3. Discord IPC on the UI thread
- **Symptom:** Presence updates could stall clicks (synchronous pipe I/O in pypresence).
- **Fix:** Dedicated worker thread with coalescing to latest activity; `update()` measured at 1.9ms (non-blocking) against a live Discord client. Disconnect-backoff (30s) when Discord is absent.

### F4. Tab-bar rebuild churn on every title/url/icon signal
- **Fix:** Signature caching in `_refresh_tab_bar()` (see C4).

### F5. Exit-time "Release of profile requested but WebEnginePage still not deleted" ×N
- **Root cause:** Teardown used `deleteLater()` + `sendPostedEvents`, leaving pages alive when the profile was released at interpreter shutdown.
- **Fix:** Synchronous `sip.delete` of windows → flush events → then delete profile.

### F6. Update-checker thread emitting after QObject deletion
- **Symptom:** `RuntimeError: wrapped C/C++ object … has been deleted` from the checker thread at exit.
- **Fix:** All checker emits routed through `_safe_emit` (swallows `RuntimeError`).

---

## G. Versioning & updater

### G1. App always reported 1.0.0 (even in v2.1.0 releases)
- **Root cause:** Version hard-coded in four places (`__version__`, `VERSION`, spec bundle string, Inno fallback); manual `v2.1.0` tag existed while assets/code still said 1.0.0, so the updater re-prompted forever.
- **Fix:** Single source of truth — repo-root `VERSION` (now 2.1.0) read at runtime (incl. `_MEIPASS/VERSION` in frozen builds), used by the spec for macOS `CFBundleShortVersionString/CFBundleVersion` and the Windows exe version resource (generated `version_info.txt`, gitignored).

### G2. Updater edge cases handled by design
- Auto per-push build tags (`vX.Y.Z-YYYYMMDD.run-sha`) vs stable tags: newer-version detection, once-per-tag prompting, dismissed-tag suppression, manual check always answers. Asset selection per platform (Setup exe / AppImage vs portable tarball / portable zip vs DMG), SHA-256 verification against GitHub asset digests, cancel support.

---

## H. CI / packaging / releases

### H1. `macos-14` runner retired
- **Symptom:** `The configuration 'macos-14-arm64-us-default' is not supported`.
- **Fix:** `macos-latest` (resolves to a currently-supported image; avoids the next deprecation cliff).

### H2. macOS bundle failed: PNG icon rejected, Pillow not installed
- **Root cause:** PyInstaller `BUNDLE` requires `.icns`; PNG→ICNS conversion needs Pillow, absent in CI.
- **Fix:** Generated a real multi-size `assets/windcros.icns`; spec selects it only on macOS.

### H3. Inno Setup couldn't find LICENSE / wrote to wrong directory
- **Symptom:** `Could not read "…\build\LICENSE"`, output created under `build\dist-artifacts`.
- **Root cause:** Inno resolves paths relative to the `.iss` file location.
- **Fix:** `..\LICENSE`, `..\dist\Windcros\*`, `..\dist-artifacts` in `Windcros.iss` (verified resolution).

### H4. PyInstaller workpath collided with the repo's `build/` scripts folder
- **Fix:** Explicit `--workpath build/pyinstaller-work --distpath dist` in all platform build scripts.

### H5. CI failure from a stale test assertion (partial commit)
- **Symptom:** `assert "Quick Access" in html` failed in CI while local tests passed.
- **Root cause:** The commit that replaced Quick Access with the action pill didn't include the updated test (18 tests in CI vs 29 locally — the tell).
- **Fix:** Test updated to the new markup; already in HEAD. Process lesson: commit tests with the code they assert on.

### H6. Portable archives missing from releases (Linux/macOS "direct download" request)
- **Fix:** Linux portable `.tar.gz` (preserves exec bit — extract & run, no chmod) and macOS portable `.zip` (via `ditto`) are now produced by every build; the release job *fails* if either is missing, and checksums include them automatically.

---

## I. Platform / runtime hazards (observed, handled)

- **Profile cache lock causes second-instance hangs:** two Windcros instances on one profile fight over Chromium's disk cache (`Unable to move the cache: Access is denied`, GPU-cache creation failures) and can leave the second launch frozen. No single-instance enforcement yet (**Open** — see §K).
- **Intermittent Chromium startup hangs** in test launches (renderer/GPU init deadlocks), worsened by H6-style conflicts and by kill-orphaned `QtWebEngineProcess` children holding mini-profile locks. Mitigated by GPU-off default; test harnesses use isolated profiles.
- **`sqlite_persistent_shared_dictionary_store … Invalid total_dict_size`** console spam: Chromium compression-dictionary cache noise, correlated with cache contention above. Harmless; not app code. (Deleting the profile cache dir clears it.)

## J. Data / settings hazards

- **Dev smoke scripts mutate the real user profile** (theme/wallpaper/session/update tags) because they open the production `Settings()`. Mitigated procedurally (reset after captures); a dedicated test-profile env var is **Open**. **Fixed:** `WINDCROS_DATA_DIR` overrides the data dir; `build/smoke_test.py` honours `SMOKE_PROFILE_DIR` to point it at a throwaway profile.
- **Corrupt settings file** falls back to defaults without crashing (covered by unit test).
- **Session restore** saves tab URLs (including internal pages) — error-page pseudo-loads are explicitly excluded from history recording.

## K. Open / unresolved issues

1. **A2 root cause** — why `window.windcros` methods are missing in the real Chromium page while identical code works in Node/mini. Workarounds in place (anchor links, native form); Settings `<select>`/checkbox controls still depend on the JS bridge object and will silently no-op if it fails there. **Fixed (moot):** Settings, History, Bookmarks, Downloads and add-shortcut controls are now native GET forms/plain anchors to `windcros://bridge/...` (onchange auto-submit when JS works, explicit Save buttons when it doesn't), so no control depends on `window.windcros` existing. See §M.
2. **Single-instance enforcement** — second launch on the same profile currently corrupts/hangs instead of handing off to the running instance. **Fixed:** `QLockFile` + `QLocalServer` handoff in `single_instance.py`; second launches forward their URLs to the running window and exit (`WINDCROS_ALLOW_MULTIPLE=1` bypasses). See §M.
3. **Scheme-handler fallback for large documents** still stalls (B3); only the `setHtml` path is reliable. **Fixed:** documents over 2 KB are answered with a <1 KB redirect stub that bounces to `windcros://bridge/openInternal`, which loads the real page via `setHtml`. See §M.
4. **macOS/Linux self-update paths** (bundle replace, AppImage replace) are implemented but only testable on those OSes; Windows silent install is the proven path. **Partially fixed:** the macOS bundle-replace path had a data-loss bug (`shutil.move(bundle, bundle)` then a recovery path that deleted the app) — fixed to move-aside/copy/restore; Linux portable extraction now opens the executable instead of its folder. Still not exercisable off-platform.
5. **Discord artwork asset** (`windcros`) must be uploaded in the Discord Developer Portal or presence shows no large image. **Still open** (needs the app owner's portal access; no code change can do this).
6. **Popup windows** open as new tabs (approximate `createWindow` semantics), not true popup windows. **Fixed:** `WebBrowserWindow` popups now get a real top-level popup window (own view, bridge/internal wiring, `window.close()` support); `WebBrowserTab` popups (target=_blank) still open as tabs. See §M.
7. **AppImage glibc floor** is that of the `ubuntu-22.04` builder; older-static-libc distros may fail to launch. **Still open** (builder-floor trade-off; no older supported GitHub runner image exists).

## L. Verification ledger (what was actually run)

- Unit tests: **36 passed** (URL/search, SQLite, settings+migrations, page rendering incl. no-emoji/no-badge guards, Discord activity privacy, updater parsing/selection/checksums).
- Rendered-JS syntax: `node --check` clean on new-tab, settings, history/bookmarks/downloads, and error pages (this caught A3/A4-class bugs).
- Mini-harness Chromium repros: scheme-handler reply modes, WebChannel availability, anchor/fetch transport reaching `acceptNavigationRequest`.
- Live GUI captures (real app): dark/light new-tab at 1920×1080, 1366×768, 1280×720; small-window 820×520 & 700×460 after fixes; settings page; updater popup against the live GitHub repo.
- Live Discord IPC: connected to the user's Discord client, published, disconnected cleanly (1.9ms non-blocking update).
- Packaging: Windows PyInstaller bundle built + frozen exe launched; Inno/macOS/Linux packaging gated by CI (release publishes only if every platform job passes).

---

## M. §K fix pass + lag pass (Dec 2026)

### Bugs fixed in this pass
- **K1/A2 (JS-dependent Settings):** every Settings select/checkbox/text input is now a native GET form to `windcros://bridge/...` (hidden `a1=false` + checkbox `a1=true`; dispatcher takes the last value). History/bookmark/download row actions are plain anchors; add-shortcut is a native form. The only remaining JS-dependent controls are destructive "clear all" buttons, which intentionally keep their `confirm()`.
- **K2 (single instance):** new `single_instance.py` — `QLockFile` in the data dir + `QLocalServer` handoff. A second launch raises the existing window, opens its URL args as tabs, and exits 0. `WINDCROS_ALLOW_MULTIPLE=1` bypasses.
- **K3/B3 (scheme-handler stall):** `InternalSchemeHandler` replies to documents >2 KB with `redirect_stub_html` (<1 KB) → `windcros://bridge/openInternal` → Python `setHtml`. Assets unchanged.
- **K6 (popups):** `createWindow(WebBrowserWindow)` opens a true popup window (wired for internal pages/bridge/cert errors/recursive popups/`windowCloseRequested`); tab-type popups still open tabs.
- **Vector wallpaper silently rejected:** `MainWindow.apply_wallpaper` allow-list omitted `"vector"` (the default!) — now validates against `pages.WALLPAPERS`.
- **macOS self-update data-loss bug:** bundle move-to-self + delete-on-failure recovery could delete the installed app; now move-aside → copy → restore-on-failure → delete backup. Linux portable update now launches `Windcros/Windcros` instead of opening the folder.
- **§J test profile:** `WINDCROS_DATA_DIR` env override + `SMOKE_PROFILE_DIR` in the smoke script.

### Lag fixes in this pass
- **SQLite WAL + `synchronous=NORMAL`** — history writes (every page load) and download-progress writes no longer fsync per commit on the UI thread.
- **Download progress throttling** — DB write + `changed` emit (full tray rebuild) at most ~4×/sec per download instead of per progress tick; `active_count` is now a SQL `COUNT`.
- **Tab bar updates in place** — buttons are reused (created/deleted only on count change, `set_tab` only on actual title/icon/active change, shared close/globe pixmaps) instead of destroy/recreate-all on every title/favicon signal.
- **Address completer lazy rebuild** — marked dirty on history changes, rebuilt on address-bar focus (was: full 300-row query + O(n²) dedup after every successful page load).
- **Bookmarked-URL cache** — `_update_star` no longer queries SQLite on every URL change.
- **No theme-change bookmarks-bar rebuild** — stylesheet colours the buttons; rebuild was pure churn + DB query.
- **Storage hook is metadata-only** — records key+length (capped queue of 50) instead of full values; polling skipped for loading tabs.
- **New-tab page:** all `backdrop-filter` blur and the logo `drop-shadow` removed (software rasterisation with GPU off made every repaint expensive); tile hover transitions only transform/background.
- **Overlay layout coalescing** — `resizeEvent` hover storms schedule one `_place_overlays` per event-loop turn; link-hover relayouts skipped when the URL is unchanged.
- **Discord no-op guard** — disabled RPC no longer wakes the worker thread on every tab/title change.
- **Path caches** — `assets_dir()` memoised; `Settings.download_dir` no longer `mkdir`s on every access (cache invalidated on set).

### Verification for this pass
- Unit tests: **46 passed** (10 new in `tests/test_bugfix_pass.py`: JS-free forms/anchors, stub size/bounce, WAL, active-count, download-dir cache, single-instance handoff).
- Rendered-JS syntax: `node --check` clean on all 9 script blocks across new-tab/settings/history/bookmarks/downloads/error pages.
- Live offscreen verification (real Chromium, throwaway profile): vector wallpaper applies; Settings page renders with native forms and a checkbox form submission toggles the setting in Python; `windcros://bridge/openInternal` loads the real page via setHtml; scheme handler replies the 297-byte stub for a 3,602-byte document, the bounce reaches the interceptor, and the bridge host terminates inert (3/3 probe checks); `WebBrowserWindow` popups create a real visible popup window honouring `windowCloseRequested`, tab popups still open tabs (10/10 checks).
- Live two-process single-instance test: second `python -m windcros https://example.com` launch against a running instance exited **0 in ~2s** and the primary opened the forwarded URL — no profile-cache hang.
- Not verifiable from this environment: macOS/Linux self-update installs (see §K4), Discord artwork upload (§K5), AppImage glibc floor (§K7).
