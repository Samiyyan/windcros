# Flathub Submission Checklist — Windcros

App ID: `com.windcros.browser` · Manifest: `flatpak/com.windcros.browser.yml`

## ✅ 1. npm dependency lock — DONE

`flatpak/generated-sources.json` is generated and committed (1,067 pinned
sources: 281 npm tarballs with sha512, Electron x64/arm64 Linux binaries, node
headers, offline-cache data).

To regenerate after changing dependencies:

```sh
# 1. Convert the lockfile to v2 for the generator (temp copy, repo untouched)
mkdir -p "$TMP/windcros-lockgen" && cp package.json package-lock.json "$TMP/windcros-lockgen/"
cd "$TMP/windcros-lockgen" && npm install --package-lock-only --lockfile-version=2

# 2. Generate (uses the patched copy of the generator in ./tools — handles
#    Electron ≥45 dropping linux-armv7l)
cd /c/Users/Asus/Desktop/Browser\ Development
PYTHONPATH="$PWD/tools" python -m flatpak_node_generator npm \
  "$TMP/windcros-lockgen/package-lock.json" -o flatpak/generated-sources.json

# 3. Normalize Windows path separators (run on Linux paths inside)
node -e "const fs=require('fs');const f='flatpak/generated-sources.json';const w=v=>typeof v==='string'?v.replace(/\\\\/g,'/'):Array.isArray(v)?v.map(w):(v&&typeof v==='object'?(Object.keys(v).forEach(k=>v[k]=w(v[k])),v):v);fs.writeFileSync(f,JSON.stringify(w(JSON.parse(fs.readFileSync(f))),null,1))"
```

## ✅ 2. Screenshots — DONE

Captured from the real running app (throwaway profile) at 1702×1020:

- `flatpak/screenshots/01-home.png` — new-tab home (logo, clock, search, notes)
- `flatpak/screenshots/02-github.png` — browsing github.com/Samiyyan/windcros
- `flatpak/screenshots/03-settings.png` — Windcros Studio settings

To re-shoot after UI changes:

```sh
WINDCROS_CAPTURE="C:/Users/Asus/Desktop/Browser Development/flatpak/screenshots" npm start
```

(app opens pages and saves PNGs automatically; uses a temp profile so your
real data is untouched)

## ✅ 3. Icon — DONE

`build/icon.png` (1024×1024) is installed into the hicolor icon theme by the
manifest.

## 4. Local test build (recommended before submitting)

```sh
flatpak install org.freedesktop.Platform//24.08 org.freedesktop.Sdk//24.08 \
  org.electronjs.Electron.BaseApp//24.08
flatpak-builder --user --install --force-clean builddir flatpak/com.windcros.browser.yml
flatpak run com.windcros.browser
```

Verify: tabs open, pages load, downloads land in `~/Downloads`, Discord RPC
connects (needs Discord on the host), background update check runs.

## 5. Submit (requires YOUR GitHub login)

1. Log in at <https://flathub.org> with GitHub, then open
   <https://flathub.org/en/apps/new> and submit app ID **`com.windcros.browser`**.
2. Flathub creates the repo `flathub/com.windcros.browser`. Push to its master
   branch:
   - `com.windcros.browser.yml` (from this folder)
   - `com.windcros.browser.metainfo.xml` (uncomment the `<screenshots>` block
     and point it at the hosted screenshot URLs)
   - `com.windcros.browser.desktop`, `start-windcros.sh` (referenced by the manifest)
   - `generated-sources.json` (from this folder)
   - `screenshots/` (from this folder)
3. The Flathub build bot builds the manifest and publishes after review.

## 6. Ongoing releases

- Bump `package.json` version, tag `vX.Y.Z`, publish the GitHub release with a
  `changes.txt` asset (consumed by the in-app background updater popup).
- Add a `<release version="X.Y.Z" date="YYYY-MM-DD">` entry at the TOP of
  `<releases>` in the metainfo.
- Update the manifest's git `tag:` to the new release and regenerate the
  dependency lock if `package-lock.json` changed (step 1).
- The manifest's `x-checker-data` lets the Flathub bot propose new tags.

## Notes

- Electron sandboxing inside Flatpak is handled by **zypak** from the Electron
  BaseApp (`start-windcros.sh` wraps it).
- Discord RPC uses the `xdg-run/app/com.discordapp.Discord` socket declared in
  `finish-args`.
- The updater writes to the user's temp dir and `~/Downloads` — covered by
  `--filesystem=home`.
- `tools/flatpak_node_generator/` is a patched copy of the official generator
  (skip dropped Electron arches); keep it in the repo so the lock can always be
  regenerated.
