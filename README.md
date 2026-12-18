# Windcros

A fast, open-source browser with **split-screen tabs**, **live Discord Rich Presence**, and deep customization — shipped as a desktop app on Electron (which bundles Chromium) for Windows, macOS and Linux.

## Features

- Split-screen workspace and a customizable tab bar (top or sidebar)
- Bookmarks, history, downloads, notepad and a full settings page
- Per-site permissions (camera, microphone, location, notifications, clipboard, autoplay)
- Discord Rich Presence with privacy controls
- **Every site loads inside the in-app iframe** — the desktop shell removes `X-Frame-Options` and `frame-ancestors` restrictions and keeps third-party cookies working, so sites that normally refuse to be embedded still open
- Links and popups (`target="_blank"`, `window.open`) open as new in-app tabs

## Download

Grab the latest installer from the [Releases](../../releases) page:

| OS | Files |
| --- | --- |
| Windows | `.exe` installer, portable `.zip` |
| macOS | `.dmg`, `.zip` (Intel and Apple Silicon) |
| Linux | `.AppImage`, `.deb`, `.tar.gz` |

> macOS builds are unsigned. On first launch, right-click the app and choose **Open**.

## Develop

```bash
git clone https://github.com/windcros/windcros.git
cd windcros
npm install
npm start
```

Useful scripts: `npm run lint`, `npm run dist:dir` (fast packaging test), `npm run dist` (installers for your OS).

## Releasing

1. Bump `version` in `package.json`.
2. Commit, then tag and push:
   ```bash
   git tag v1.0.0
   git push origin main --tags
   ```
3. The **Release** workflow builds Windows, macOS and Linux packages and publishes them to a GitHub Release.

The **CI** workflow runs sanity checks and builds full installers on all three systems for every push and pull request. Download them from the run's **Artifacts** section (kept for 14 days).

## Notes on embedding sites

The header changes only apply inside the desktop app. If you open `src/index.html` in a regular browser, sites that forbid embedding will still refuse to load (that is enforced by the browser, not by Windcros). A few sites also use JavaScript "frame-busting" or block sign-in from embedded browsers (Google sign-in is a common one); those can still misbehave.

If you fork this project, update the repository name used by the in-app update checker (search `windcros/windcros` in `src/index.html`) and the URLs in `package.json`.

## License

[MIT](LICENSE) © 2026 Windcros contributors
