# Contributing to Windcros

Thanks for helping make Windcros better!

## Run it locally

```bash
npm install
npm start          # launches the Electron desktop app
npm run lint       # quick sanity checks
npm run dist:dir   # builds an unpacked app into ./dist to test packaging
```

## Project layout

| Path | What it is |
| --- | --- |
| `src/index.html` | The browser UI (single self-contained file) |
| `electron/main.js` | Desktop shell: windows, downloads, permissions, iframe header handling, Discord RPC |
| `electron/preload.js` | Safe bridge exposed to the UI as `window.windcrosDesktop` |
| `build/icon.png` | App icon (1024×1024) used by electron-builder |
| `.github/workflows/` | CI and release pipelines |

## Pull requests

1. Fork and create a branch.
2. Keep changes focused, and run `npm run lint` before pushing.
3. Open a PR describing what changed and why.

By contributing you agree your work is released under the MIT License.
