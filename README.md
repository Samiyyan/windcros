<p align="center">
  <img src="build/icon.png" alt="Windcros browser icon" width="144">
</p>

<h1 align="center">Windcros</h1>

<p align="center">
  <strong>A fast, customizable desktop browser built for exploring the web your way.</strong>
</p>

<p align="center">
  <a href="https://github.com/Samiyyan/windcros/releases/latest"><img src="https://img.shields.io/github/v/release/Samiyyan/windcros?display_name=tag&style=flat&color=4f46e5" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2563eb?style=flat" alt="MIT License"></a>
  <a href="https://github.com/Samiyyan/windcros/stargazers"><img src="https://img.shields.io/github/stars/Samiyyan/windcros?style=flat&color=f59e0b" alt="GitHub stars"></a>
  <a href="https://discord.gg/2d7E8vAJMv"><img src="https://img.shields.io/badge/Discord-Join%20the%20community-5865F2?logo=discord&logoColor=white&style=flat" alt="Join the Windcros Discord"></a>
</p>

<p align="center">
  <a href="https://samiyyan.github.io/windcros/"><strong>Website</strong></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/Samiyyan/windcros/releases">Releases</a>
  &nbsp;·&nbsp;
  <a href="https://github.com/Samiyyan/windcros/issues">Issues</a>
  &nbsp;·&nbsp;
  <a href="CONTRIBUTING.md">Contributing</a>
  &nbsp;·&nbsp;
  <a href="https://discord.gg/2d7E8vAJMv">Discord</a>
</p>

---

Windcros is an open-source browser for **Windows, macOS, and Linux**, powered by Electron and Chromium. It brings real web tabs, split-screen browsing, deep customization, and live Discord Rich Presence together in one desktop app.

## ✨ Features

- **Real browser tabs** — pages run in Chromium webviews, with links and popups opening as in-app tabs.
- **Split-screen browsing** — work with two pages side by side.
- **Built-in tools** — bookmarks, history, downloads, a notepad, and site permissions.
- **Download progress** — an automatic popup shows download status and percentage.
- **Google search by default** — choose another search provider in Settings.
- **Stay up to date** — release checks show new versions on the homepage and in a notification.
- **Discord Rich Presence** — share your browsing activity with privacy controls.
- **Personalize your browser** — themes, accents, wallpapers, tab layouts, and more.
- **Right-click tools** — access page, link, image, and media actions, plus Inspect Element and DevTools.

## ⬇️ Download

Get the latest build from **[GitHub Releases](https://github.com/Samiyyan/windcros/releases/latest)**.

| Platform | Available builds |
| --- | --- |
| Windows | `.exe` installer and portable `.zip` |
| macOS | `.dmg` and `.zip` for Intel and Apple Silicon |
| Linux | `.AppImage`, `.deb`, and `.tar.gz` |

> **macOS note:** Builds are unsigned. On first launch, right-click the app and choose **Open**.

## 🚀 Run locally

Install [Node.js 20 or newer](https://nodejs.org/), then run these commands from the project folder:

```bash
npm install
npm start
```

`npm start` opens the Windcros desktop window. For Discord Rich Presence, keep the Discord desktop app open and enable Rich Presence in Windcros. Opening `src/index.html` directly in a regular browser does not provide desktop features such as real tabs or Discord RPC.

Useful commands:

```bash
npm run lint       # run project sanity checks
npm run dist:dir   # build an unpacked app for testing
npm run dist:win   # build Windows installer and zip
```

## 🔄 Updates

Windcros checks for new GitHub releases when it starts and periodically while it is open. When a newer version is available, a small popup links to the release, and the homepage shows the update status. Download the matching installer from the release page to update.

## 🤝 Community

Questions, ideas, or just want to hang out? **[Join the Windcros Discord](https://discord.gg/2d7E8vAJMv).**

## 🛠️ Contributing

Bug reports and contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) to get started. The project’s CI runs sanity checks and builds installers for Windows, macOS, and Linux.

## 📄 License

Windcros is released under the [MIT License](LICENSE).
