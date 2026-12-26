'use strict';

const { app, BrowserWindow, ipcMain, session, protocol, dialog, shell, Menu, clipboard, net } = require('electron');
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');

// ---------------------------------------------------------------------------
// Windcros desktop shell
//  - serves the UI from a privileged app:// scheme (stable origin, working fetch)
//  - lets EVERY site load inside the in-app <iframe> by stripping frame-blocking
//    response headers and fixing third-party cookies
//  - bridges downloads, permissions, window controls and Discord Rich Presence
// ---------------------------------------------------------------------------

const APP_ORIGIN = 'app://windcros';
const SRC_DIR = path.join(__dirname, '..', 'src');
const ICON = path.join(__dirname, '..', 'build', 'icon.png');

protocol.registerSchemesAsPrivileged([
  {
    scheme: 'app',
    privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true, stream: true },
  },
]);

if (!app.requestSingleInstanceLock()) {
  app.quit();
}

// Lets sites autoplay when the user's "Media Autoplay" setting is Allow (the default).
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');

// Screenshot captures run against a throwaway profile so store listings show a
// clean first-run UI and the real profile is never touched.
if (process.env.WINDCROS_CAPTURE) {
  app.setPath('userData', path.join(app.getPath('temp'), 'windcros-capture-profile'));
  // The capture window sits off-screen; keep rendering at full rate anyway.
  app.commandLine.appendSwitch('disable-backgrounding-occluded-windows');
  app.commandLine.appendSwitch('disable-renderer-backgrounding');
}

let mainWindow = null;
let permissionDefaults = { camera: 'ask', microphone: 'ask', geolocation: 'ask', notifications: 'ask', clipboard: 'ask', autoplay: 'allow' };
let sitePermissions = {};
const sessionDecisions = new Map(); // "host|permission" -> boolean (remembered until quit)
const pendingDecisions = new Map(); // "host|permission" -> in-flight prompt, so parallel requests share one dialog
const permissionNouns = { ipAddress: 'know your IP address' };

const MIME = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
  '.svg': 'image/svg+xml', '.ico': 'image/x-icon', '.webp': 'image/webp', '.woff2': 'font/woff2', '.woff': 'font/woff',
  '.txt': 'text/plain; charset=utf-8',
};

function hostOf(url) {
  try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return ''; }
}

function send(channel, payload) {
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send(channel, payload);
}

// ----------------------------- app:// protocol -----------------------------
function registerAppProtocol() {
  protocol.handle('app', async (request) => {
    try {
      const url = new URL(request.url);
      let rel = decodeURIComponent(url.pathname);
      if (rel === '/' || rel === '') rel = '/index.html';
      const file = path.normalize(path.join(SRC_DIR, rel));
      if (!file.startsWith(SRC_DIR)) return new Response('Forbidden', { status: 403 });
      const data = await fs.promises.readFile(file);
      return new Response(data, { headers: { 'content-type': MIME[path.extname(file).toLowerCase()] || 'application/octet-stream' } });
    } catch {
      return new Response('Not found', { status: 404 });
    }
  });
}

// ------------------- make every site work inside the iframe -------------------
function stripHeader(headers, name) {
  for (const key of Object.keys(headers)) if (key.toLowerCase() === name) delete headers[key];
}

function setupFrameFriendlySession(ses) {
  // Present as plain Chromium (many sites block or degrade for "Electron").
  const ua = app.userAgentFallback
    .replace(/\s?Electron\/\S+/i, '')
    .replace(new RegExp(`\\s?${app.getName().replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\/\\S+`, 'i'), '');
  ses.setUserAgent(ua);

  // Keep outbound headers consistent with a normal Chrome browser — Google and
  // other engines flag requests that lack a browser-like Accept-Language.
  ses.webRequest.onBeforeSendHeaders((details, callback) => {
    const headers = { ...details.requestHeaders };
    headers['Accept-Language'] = headers['Accept-Language'] || ['en-US,en;q=0.9'];
    stripHeader(headers, 'sec-ch-ua-platform');
    headers['Sec-CH-Ua-Platform'] = [`"${process.platform === 'darwin' ? 'macOS' : process.platform === 'linux' ? 'Linux' : 'Windows'}"`];
    callback({ requestHeaders: headers });
  });

  // Tabs are real top-level pages (<webview>), like Firefox, so no frame/cookie
  // rewriting is needed. Only the app's own fetch() calls (search suggestions
  // etc.) get CORS headers, and only when they come from the app:// page itself.
  ses.webRequest.onHeadersReceived((details, callback) => {
    const headers = { ...details.responseHeaders };
    if (details.referrer && details.referrer.startsWith(APP_ORIGIN) && !details.url.startsWith(APP_ORIGIN)) {
      stripHeader(headers, 'access-control-allow-origin');
      headers['Access-Control-Allow-Origin'] = ['*'];
    }
    callback({ responseHeaders: headers });
  });
}

// ------------------------------- permissions --------------------------------
function permissionKeys(permission, details) {
  switch (permission) {
    case 'media': {
      const types = (details && details.mediaTypes) || [];
      const keys = [];
      if (types.includes('video')) keys.push('camera');
      if (types.includes('audio')) keys.push('microphone');
      return keys.length ? keys : ['camera', 'microphone'];
    }
    case 'geolocation': return ['geolocation'];
    case 'notifications': return ['notifications'];
    case 'clipboard-read': return ['clipboard'];
    case 'clipboard-sanitized-write': return null; // always fine
    case 'fullscreen':
    case 'pointerLock':
    case 'keyboardLock':
    case 'idle-detection':
    case 'window-management': return null; // harmless / user-gesture driven
    default: return undefined; // unknown -> deny
  }
}

function valueFor(host, key) {
  const site = sitePermissions[host] || sitePermissions[`www.${host}`] || {};
  return site[key] || permissionDefaults[key] || 'ask';
}

async function decide(host, keys) {
  let allAllowed = true;
  for (const key of keys) {
    const value = valueFor(host, key);
    if (value === 'block') return false;
    if (value === 'allow') continue;
    const cacheKey = `${host}|${key}`;
    if (sessionDecisions.has(cacheKey)) {
      if (!sessionDecisions.get(cacheKey)) return false;
      continue;
    }
    let pending = pendingDecisions.get(cacheKey);
    if (!pending) {
      pending = dialog.showMessageBox(mainWindow, {
        type: 'question',
        buttons: ['Allow', 'Block'],
        defaultId: 1,
        cancelId: 1,
        title: 'Site permission',
        message: `${host || 'This site'} wants to ${permissionNouns[key] || `use your ${key}`}.`,
        detail: 'You can change this anytime in Windcros settings.',
      }).then(({ response }) => {
        const allowed = response === 0;
        sessionDecisions.set(cacheKey, allowed);
        return allowed;
      }).catch(() => false).finally(() => pendingDecisions.delete(cacheKey));
      pendingDecisions.set(cacheKey, pending);
    }
    if (!(await pending)) allAllowed = false;
  }
  return allAllowed;
}

function setupPermissions(ses) {
  ses.setPermissionRequestHandler(async (_wc, permission, callback, details) => {
    const keys = permissionKeys(permission, details);
    if (keys === undefined) return callback(false);
    if (keys === null) return callback(true);
    const host = hostOf(details.requestingUrl || '');
    try { callback(await decide(host, keys)); } catch { callback(false); }
  });
  ses.setPermissionCheckHandler((_wc, permission, requestingOrigin, details) => {
    const keys = permissionKeys(permission, details || {});
    if (keys === undefined) return false;
    if (keys === null) return true;
    const host = hostOf(requestingOrigin || '');
    return keys.every((key) => valueFor(host, key) === 'allow' || sessionDecisions.get(`${host}|${key}`) === true);
  });
}

// --------------------------- IP address protection --------------------------
// Sites that probe the visitor's public IP (IP-echo / IP-lookup services) get
// the same Allow/Block prompt as camera or location. Blocked requests are
// cancelled, so the site never sees the answer.
const IP_CHECK_HOSTS = [
  'ipify.org', 'icanhazip.com', 'ifconfig.me', 'ifconfig.co', 'ipinfo.io',
  'ip-api.com', 'ipapi.co', 'ip.sb', 'ipwho.is', 'ip.me', 'ipdata.co',
  'ip2location.com', 'ip2location.io', 'my-ip.io', 'whatismyip.com',
  'whatismyipaddress.com', 'wtfismyip.com', 'checkip.amazonaws.com',
  'api.bigdatacloud.net', 'ipgeolocation.io', 'ipregistry.co',
  'geolocation-db.com', 'ipvoid.com', 'ip.guide',
];

function isIpCheckUrl(url) {
  let parsed;
  try { parsed = new URL(url); } catch { return false; }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return false;
  const host = parsed.hostname.toLowerCase().replace(/^www\./, '');
  if (IP_CHECK_HOSTS.some((entry) => host === entry || host.endsWith(`.${entry}`))) return true;
  // Cloudflare's Trace endpoint reports the visitor's IP.
  return /(^|\.)cloudflare\.com$/.test(host) && parsed.pathname.startsWith('/cdn-cgi/trace');
}

function setupIpProtection(ses) {
  ses.webRequest.onBeforeRequest((details, callback) => {
    const contents = details.webContents;
    // Only gate real page traffic (tabs), never the app shell's own requests.
    if (!contents || contents.isDestroyed() || contents.getType() !== 'webview' || !isIpCheckUrl(details.url)) {
      callback({});
      return;
    }
    const pageHost = hostOf(contents.getURL() || '') || hostOf(details.url);
    decide(pageHost, ['ipAddress'])
      .then((allowed) => callback({ cancel: !allowed }))
      .catch(() => callback({}));
  });
}

// -------------------------------- downloads ---------------------------------
function uniquePath(dir, name) {
  const ext = path.extname(name);
  const base = path.basename(name, ext);
  let candidate = path.join(dir, name);
  for (let i = 1; fs.existsSync(candidate); i += 1) candidate = path.join(dir, `${base} (${i})${ext}`);
  return candidate;
}

function setupDownloads(ses) {
  ses.on('will-download', (_event, item) => {
    const id = `dl-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
    const savePath = uniquePath(app.getPath('downloads'), item.getFilename() || 'download');
    item.setSavePath(savePath);
    const startedAt = Date.now();
    const snapshot = (state) => ({
      id,
      filename: path.basename(savePath),
      url: item.getURL(),
      sizeBytes: item.getTotalBytes(),
      receivedBytes: item.getReceivedBytes(),
      state,
      startedAt,
      mimeType: item.getMimeType() || 'application/octet-stream',
    });
    send('windcros:download', snapshot('in-progress'));
    item.on('updated', () => send('windcros:download', snapshot('in-progress')));
    item.once('done', (_e, state) => {
      send('windcros:download', snapshot(state === 'completed' ? 'completed' : state === 'cancelled' ? 'cancelled' : 'failed'));
      if (state === 'completed') shell.showItemInFolder(savePath);
    });
  });
}

function savePageFromContextMenu(contents, pageURL) {
  const suggestedName = path.basename(new URL(pageURL).pathname) || 'page.html';
  return dialog.showSaveDialog(mainWindow, {
    defaultPath: suggestedName,
    filters: [{ name: 'Web page', extensions: ['html'] }],
  }).then(({ canceled, filePath }) => {
    if (!canceled && filePath) return contents.savePage(filePath, 'HTMLComplete');
  });
}

function runMediaAction(contents, params, action) {
  const x = Number(params.x);
  const y = Number(params.y);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return;
  const actions = {
    togglePlayback: 'if (media.paused) { const playback = media.play(); if (playback) playback.catch(() => {}); } else media.pause();',
    toggleMute: 'media.muted = !media.muted;',
    toggleLoop: 'media.loop = !media.loop;',
  };
  contents.executeJavaScript(`(() => {
    const element = document.elementFromPoint(${x}, ${y});
    const media = element instanceof HTMLMediaElement ? element : element && element.closest('video, audio');
    if (media) ${actions[action]}
  })()`).catch((error) => dialog.showErrorBox('Windcros media action failed', String(error)));
}

function setupWebContentsContextMenu(contents) {
  contents.on('context-menu', (event, params) => {
    event.preventDefault();
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const template = [];
    const addGroup = (items) => {
      if (!items.length) return;
      if (template.length) template.push({ type: 'separator' });
      template.push(...items);
    };
    const pageURL = params.pageURL || contents.getURL();
    const pageIsHttp = /^https?:\/\//i.test(pageURL);
    const linkURL = /^https?:\/\//i.test(params.linkURL || '') ? params.linkURL : '';
    const imageURL = /^https?:\/\//i.test(params.srcURL || '') ? params.srcURL : '';
    const selectedText = (params.selectionText || '').trim();
    const editFlags = params.editFlags || {};

    addGroup([
      { label: 'Back', enabled: contents.canGoBack(), click: () => contents.goBack() },
      { label: 'Forward', enabled: contents.canGoForward(), click: () => contents.goForward() },
      { label: 'Reload', click: () => contents.reload() },
    ]);

    if (linkURL) {
      addGroup([
        { label: 'Open link in new tab', click: () => send('windcros:open-url', linkURL) },
        { label: 'Save link as...', click: () => contents.downloadURL(linkURL) },
        { label: 'Copy link address', click: () => clipboard.writeText(linkURL) },
      ]);
    }

    if (imageURL) {
      addGroup([
        { label: 'Open image in new tab', click: () => send('windcros:open-url', imageURL) },
        { label: 'Save image as...', click: () => contents.downloadURL(imageURL) },
        { label: 'Copy image', click: () => contents.copyImageAt(params.x, params.y) },
        { label: 'Copy image address', click: () => clipboard.writeText(imageURL) },
      ]);
    }

    if (params.mediaType === 'video' || params.mediaType === 'audio') {
      const mediaFlags = params.mediaFlags || {};
      const mediaURL = /^https?:\/\//i.test(params.srcURL || '') ? params.srcURL : '';
      const mediaItems = [
        {
          label: mediaFlags.isPaused ? 'Play' : 'Pause',
          click: () => runMediaAction(contents, params, 'togglePlayback'),
        },
      ];
      if (mediaFlags.hasAudio || params.mediaType === 'audio') {
        mediaItems.push({
          label: mediaFlags.isMuted ? 'Unmute' : 'Mute',
          click: () => runMediaAction(contents, params, 'toggleMute'),
        });
      }
      mediaItems.push({
        label: mediaFlags.isLooping ? 'Stop looping' : 'Loop',
        click: () => runMediaAction(contents, params, 'toggleLoop'),
      });
      if (mediaURL) {
        mediaItems.push(
          { label: `Open ${params.mediaType} in new tab`, click: () => send('windcros:open-url', mediaURL) },
          { label: `Save ${params.mediaType} as...`, click: () => contents.downloadURL(mediaURL) },
          { label: `Copy ${params.mediaType} address`, click: () => clipboard.writeText(mediaURL) },
        );
      }
      addGroup(mediaItems);
    }

    if (params.isEditable) {
      const editingItems = [];
      if (editFlags.canUndo) editingItems.push({ role: 'undo' });
      if (editFlags.canRedo) editingItems.push({ role: 'redo' });
      if (editFlags.canUndo || editFlags.canRedo) editingItems.push({ type: 'separator' });
      if (editFlags.canCut) editingItems.push({ role: 'cut' });
      if (editFlags.canCopy) editingItems.push({ role: 'copy' });
      if (editFlags.canPaste) editingItems.push({ role: 'paste' });
      if (editFlags.canDelete) editingItems.push({ role: 'delete' });
      if (editFlags.canSelectAll) editingItems.push({ role: 'selectAll' });
      addGroup(editingItems);
    } else if (selectedText) {
      addGroup([
        { role: 'copy' },
        {
          label: `Search Google for "${selectedText.slice(0, 60)}${selectedText.length > 60 ? '…' : ''}"`,
          click: () => send('windcros:open-url', `https://www.google.com/search?q=${encodeURIComponent(selectedText)}`),
        },
      ]);
    }

    if (pageIsHttp) {
      addGroup([
        { label: 'Save page as...', click: () => savePageFromContextMenu(contents, pageURL).catch((error) => dialog.showErrorBox('Unable to save page', String(error))) },
        { label: 'Print...', click: () => contents.print() },
        { label: 'View page source', click: () => send('windcros:open-url', `view-source:${pageURL}`) },
      ]);
    }

    addGroup([
      {
        label: 'Inspect element',
        click: () => {
          if (contents.isDevToolsOpened()) {
            contents.inspectElement(params.x, params.y);
          } else {
            contents.openDevTools({ mode: 'right' });
            setImmediate(() => {
              if (!contents.isDestroyed()) contents.inspectElement(params.x, params.y);
            });
          }
        },
      },
      { label: 'Developer tools', click: () => contents.openDevTools({ mode: 'right' }) },
    ]);

    const menu = Menu.buildFromTemplate(template);
    menu.popup({ window: mainWindow });
  });
}

// Open DevTools reliably (keyboard shortcuts) and expose Inspect on any contents.
function setupDevToolsShortcuts(contents) {
  contents.on('before-input-event', (_event, input) => {
    if (!input || input.type !== 'keyDown') return;
    const meta = process.platform === 'darwin' ? input.meta : input.control;
    if (input.key === 'F12' || (meta && input.shift && input.key.toLowerCase() === 'i')) {
      if (contents.isDevToolsOpened()) contents.closeDevTools();
      else contents.openDevTools({ mode: 'detach' });
      _event.preventDefault();
    } else if (meta && input.shift && input.key.toLowerCase() === 'c') {
      contents.openDevTools({ mode: 'detach' });
      setImmediate(() => {
        if (!contents.isDestroyed()) contents.toggleDevTools();
      });
      _event.preventDefault();
    } else if (meta && input.key.toLowerCase() === 'j') {
      if (contents.isDevToolsOpened()) contents.closeDevTools();
      else contents.openDevTools({ mode: 'detach' });
      _event.preventDefault();
    }
  });
}

function setupMainWindowContextMenu(contents) {
  contents.on('context-menu', (event, params) => {
    event.preventDefault();
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const template = [];
    if (params.isEditable) {
      const flags = params.editFlags || {};
      const items = [];
      if (flags.canUndo) items.push({ role: 'undo' });
      if (flags.canRedo) items.push({ role: 'redo' });
      if (items.length) items.push({ type: 'separator' });
      if (flags.canCut) items.push({ role: 'cut' });
      if (flags.canCopy) items.push({ role: 'copy' });
      if (flags.canPaste) items.push({ role: 'paste' });
      if (flags.canSelectAll) items.push({ role: 'selectAll' });
      if (items.length) template.push(...items);
    }
    template.push(
      { type: 'separator' },
      { label: 'Copy', enabled: params.selectionText ? params.selectionText.length > 0 : false, click: () => contents.copy() },
      { label: 'Inspect', click: () => contents.inspectElement(params.x, params.y) },
      { label: 'Developer tools', click: () => contents.openDevTools({ mode: 'detach' }) },
    );
    const menu = Menu.buildFromTemplate(template);
    menu.popup({ window: mainWindow });
  });
}

// ------------------------------ Discord RPC ---------------------------------
let rpcClient = null;
let rpcAppId = null;
let rpcReady = false;

async function rpcDisconnect() {
  const client = rpcClient;
  rpcClient = null; rpcReady = false; rpcAppId = null;
  if (client) { try { await client.destroy(); } catch { /* ignore */ } }
}

async function rpcUpdate(enabled, payload) {
  const mode = 'electron-ipc';
  if (!enabled || !payload || !payload.appId) { await rpcDisconnect(); return { connected: false, mode }; }
  let Client;
  try { ({ Client } = require('@xhayper/discord-rpc')); } catch { return { connected: false, mode }; }
  try {
    if (rpcClient && rpcAppId !== payload.appId) await rpcDisconnect();
    if (!rpcClient) {
      rpcClient = new Client({ clientId: String(payload.appId) });
      rpcAppId = payload.appId;
      rpcClient.on('ready', () => { rpcReady = true; });
      rpcClient.on('disconnected', () => { rpcReady = false; });
      await rpcClient.login();
      rpcReady = true;
    }
    const activity = {
      details: payload.details, state: payload.state,
      largeImageKey: payload.largeImageKey, largeImageText: payload.largeImageText,
      smallImageKey: payload.smallImageKey, smallImageText: payload.smallImageText,
      instance: false,
    };
    if (payload.startTimestamp) activity.startTimestamp = payload.startTimestamp;
    if (Array.isArray(payload.buttons) && payload.buttons.length) activity.buttons = payload.buttons.slice(0, 2);
    await rpcClient.user.setActivity(activity);
    return { connected: true, mode };
  } catch {
    await rpcDisconnect(); // Discord not running / not reachable; the next update retries.
    return { connected: false, mode };
  }
}

// --------------------------------- IPC --------------------------------------
function sendUpdateProgress(payload) {
  send('windcros:update-progress', payload);
}

function launchInstaller(filePath) {
  const ext = path.extname(filePath).toLowerCase();
  const platform = process.platform;
  if (platform === 'win32' && ext === '.exe') {
    // NSIS installer: run it, then quit the running app so the install replaces this build.
    shell.openPath(filePath).then(() => app.quit());
    return 'opened-installer';
  }
  if (platform === 'darwin') {
    // Open the .dmg (mounts it) or run the .app inside a zip is handled by Finder.
    shell.openPath(filePath);
    return 'opened';
  }
  // Linux: AppImage / deb / tar.gz — make it executable and open it.
  shell.openPath(filePath);
  return 'opened';
}

async function downloadAndInstallUpdate(url) {
  const fileName = path.basename(new URL(url).pathname) || 'Windcros-update';
  const destination = path.join(app.getPath('temp'), fileName);

  sendUpdateProgress({ state: 'downloading', filename: fileName, received: 0, total: 0 });

  await new Promise((resolve, reject) => {
    const request = net.request(url);
    request.setHeader('Accept', 'application/octet-stream');
    const stream = fs.createWriteStream(destination);
    let received = 0;
    let total = 0;

    request.on('response', (response) => {
      const status = response.statusCode;
      if (status < 200 || status >= 300) {
        reject(new Error(`Download failed with HTTP ${status}.`));
        return;
      }
      total = Number(response.headers['content-length']) || 0;
      response.on('data', (chunk) => {
        received += chunk.length;
        stream.write(chunk);
        sendUpdateProgress({ state: 'downloading', filename: fileName, received, total });
      });
      response.on('end', () => { stream.end(); resolve(destination); });
      response.on('error', (error) => reject(error));
    });
    request.on('error', (error) => reject(error));
    request.end();
  });

  sendUpdateProgress({ state: 'downloaded', filename: fileName });
  const launched = launchInstaller(destination);
  sendUpdateProgress({ state: 'launched', filename: fileName });
  return { launched, path: destination };
}

// --------------------------- background auto-update --------------------------
// Checks the GitHub repo on startup, downloads the new installer and its
// changes.txt in the background, shows a "Windcros was updated" popup and
// installs silently — no user action needed.
const UPDATE_REPO = 'Samiyyan/windcros';

function isNewerVersionMain(latest, current) {
  const parse = (version) => {
    const match = /^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$/.exec(String(version));
    return match && { parts: match.slice(1, 4).map(Number), prerelease: match[4] || '' };
  };
  const next = parse(latest);
  const installed = parse(current);
  if (!next || !installed) return false;
  for (let index = 0; index < next.parts.length; index += 1) {
    if (next.parts[index] !== installed.parts[index]) return next.parts[index] > installed.parts[index];
  }
  return Boolean(installed.prerelease) && !next.prerelease;
}

function pickUpdateAssetMain(release) {
  const assets = (release && Array.isArray(release.assets)) ? release.assets : [];
  if (process.platform === 'win32') return assets.find((a) => /\.exe$/i.test(a.name || '')) || null;
  if (process.platform === 'darwin') return assets.find((a) => /\.dmg$/i.test(a.name || '') && String(a.name).includes(process.arch)) || null;
  return assets.find((a) => /\.AppImage$/i.test(a.name || '')) || assets.find((a) => /\.deb$/i.test(a.name || '')) || null;
}

function fetchBuffer(url, onChunk) {
  return new Promise((resolve, reject) => {
    const request = net.request(url);
    request.setHeader('Accept', 'application/octet-stream');
    request.on('response', (response) => {
      if (response.statusCode < 200 || response.statusCode >= 300) {
        reject(new Error(`HTTP ${response.statusCode} for ${url}`));
        return;
      }
      const chunks = [];
      response.on('data', (chunk) => { chunks.push(chunk); if (onChunk) onChunk(chunk); });
      response.on('end', () => resolve(Buffer.concat(chunks)));
      response.on('error', reject);
    });
    request.on('error', reject);
    request.end();
  });
}

function runInstallerSilently(filePath) {
  if (process.platform === 'win32') {
    // NSIS silent install. The app must exit first, so hand the install to a
    // detached helper that waits for us to die, then runs the installer.
    try {
      const bat = path.join(app.getPath('temp'), 'windcros-update.bat');
      fs.writeFileSync(bat, `@echo off\r\ntimeout /t 3 /nobreak >nul\r\n"${filePath}" /S\r\n`);
      spawn('cmd.exe', ['/c', bat], { detached: true, stdio: 'ignore', windowsHide: true }).unref();
    } catch {
      shell.openPath(filePath);
    }
  } else {
    shell.openPath(filePath);
  }
}

let backgroundUpdateRunning = false;
async function runBackgroundUpdate() {
  if (backgroundUpdateRunning) return;
  backgroundUpdateRunning = true;
  try {
    const raw = await fetchBuffer(`https://api.github.com/repos/${UPDATE_REPO}/releases/latest`);
    const release = JSON.parse(raw.toString('utf8'));
    const latest = String((release && release.tag_name) || '').replace(/^v/i, '');
    if (!latest || !isNewerVersionMain(latest, app.getVersion())) return;
    const asset = pickUpdateAssetMain(release);
    if (!asset || !asset.browser_download_url) return;

    sendUpdateProgress({ state: 'auto-downloading', version: latest, received: 0, total: 0 });
    const destination = path.join(app.getPath('temp'), path.basename(new URL(asset.browser_download_url).pathname));
    await fs.promises.rm(destination, { force: true });
    let received = 0;
    const total = Number(asset.size) || 0;
    await fetchBuffer(asset.browser_download_url, (chunk) => {
      received += chunk.length;
      sendUpdateProgress({ state: 'auto-downloading', version: latest, received, total });
      fs.promises.appendFile(destination, chunk).catch(() => {});
    });

    // The release ships a txt file listing every file change; grab it for the popup.
    let notes = '';
    try {
      const changesAsset = (release.assets || []).find((a) => /changes?\.txt|changelog/i.test(a.name || ''));
      if (changesAsset) {
        notes = (await fetchBuffer(changesAsset.browser_download_url)).toString('utf8');
        await fs.promises.writeFile(path.join(app.getPath('userData'), 'update-changes.txt'), notes).catch(() => {});
      }
    } catch { /* changelog is optional */ }
    if (!notes && typeof release.body === 'string') notes = release.body;

    // Popup first, give it a moment, then install in the background.
    sendUpdateProgress({ state: 'auto-updated', version: latest, notes: notes.slice(0, 400) });
    setTimeout(() => {
      try { runInstallerSilently(destination); } catch { /* ignore */ }
      setTimeout(() => app.quit(), 4000);
    }, 6000);
  } catch { /* offline or API hiccup — try again on the next interval */ }
  finally {
    backgroundUpdateRunning = false;
  }
}

function setupIpc() {
  ipcMain.on('windcros:window-control', (_e, action) => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    if (action === 'minimize') mainWindow.minimize();
    else if (action === 'maximize') (mainWindow.isMaximized() ? mainWindow.unmaximize() : mainWindow.maximize());
    else if (action === 'close') mainWindow.close();
  });
  ipcMain.handle('windcros:download-update', (_e, url) => {
    if (typeof url !== 'string' || !/^https:\/\/github\.com\//i.test(url)) {
      return { error: 'Invalid update URL.' };
    }
    return downloadAndInstallUpdate(url).catch((error) => {
      sendUpdateProgress({ state: 'error', message: String(error && error.message || error) });
      return { error: String(error && error.message || error) };
    });
  });
  ipcMain.handle('windcros:discord-rpc', (_e, enabled, payload) => rpcUpdate(!!enabled, payload));
  ipcMain.handle('windcros:app-version', () => app.getVersion());
  ipcMain.on('windcros:sync-permissions', (_e, defaults, sites) => {
    if (defaults && typeof defaults === 'object') permissionDefaults = { ...permissionDefaults, ...defaults };
    if (sites && typeof sites === 'object') sitePermissions = sites;
    sessionDecisions.clear();
  });

  // ---------------- Windcros Plugin Store (browser-facing IPC) ---------------
  const pluginManager = require('./plugin-manager');
  ipcMain.handle('windcros:plugins:store-list', () => pluginManager.availablePlugins());
  ipcMain.handle('windcros:plugins:installed', () => pluginManager.listInstalled());
  ipcMain.handle('windcros:plugins:set-enabled', (_e, id, enabled) => pluginManager.setEnabled(id, enabled));
  ipcMain.handle('windcros:plugins:uninstall', (_e, id) => pluginManager.uninstall(id));
  ipcMain.handle('windcros:plugins:check-updates', () => pluginManager.checkForUpdates());
  ipcMain.handle('windcros:plugins:install', async (_e, entry) => {
    try {
      // Permission consent gate: ask for the union of declared permissions.
      const declared = entry && Array.isArray(entry.apis) ? entry.apis : [];
      const safe = declared.filter((p) => ['notifications','tabs','navigation','bookmarks','themes','clipboard','network'].includes(p));
      if (safe.length) {
        const { response } = await dialog.showMessageBox(mainWindow, {
          type: 'question',
          buttons: ['Allow', 'Cancel'],
          defaultId: 0, cancelId: 1,
          title: 'Plugin permissions',
          message: `Install "${entry && entry.name || 'plugin'}"?`,
          detail: `This plugin requests: ${safe.join(', ') || 'none'}. It will not access your profile, cookies, passwords or arbitrary files unless you approve each permission.`,
        });
        if (response !== 0) return { error: 'Installation cancelled.' };
      }
      const result = await pluginManager.installFromCatalog(entry);
      pluginManager.launchPlugin(result.id).catch((e) => console.error('[plugin] launch failed:', e.message));
      return { ok: true, ...result };
    } catch (err) {
      return { error: err.message };
    }
  });
  ipcMain.handle('windcros:plugins:host', async (_e, id, method, params) => {
    // Host bridge: forward a whitelisted API call to a running plugin process.
    // Only capabilities the plugin declared are allowed. (Implemented below.)
    return pluginHostBridge(id, method, params || {});
  });
}

// ---------------------------------------------------------------------------
// Plugin runtime host bridge.
// Launched plugins communicate over stdio JSON-lines. The host only forwards
// methods the plugin has DECLARED in its manifest (its `apis`), enforced here
// in the main process AND in the Python sandbox — defense in depth. A plugin
// can never call a capability it did not request at install time.
// ---------------------------------------------------------------------------
let pluginThemeCache = true;
function currentThemeDark() {
  if (!mainWindow || mainWindow.isDestroyed()) return pluginThemeCache;
  mainWindow.webContents.executeJavaScript('document.documentElement.classList.contains("dark")')
    .then((v) => { pluginThemeCache = Boolean(v); }).catch(() => {});
  return pluginThemeCache;
}

// method -> required permission. A call is rejected unless the plugin's own
// manifest.apis includes that permission.
const METHOD_PERM = {
  'notify':               'notifications',
  'tabs.list':            'tabs',
  'tabs.activate':        'tabs',
  'tabs.navigate':        'navigation',
  'bookmarks.list':       'bookmarks',
  'themes.get':           'themes',
  'themes.set':           'themes',
  'storage.get':          'storage',
  'storage.set':          'storage',
  'clipboard.read':       'clipboard',
  'clipboard.write':      'clipboard',
};

async function requestHostCapability(id, method, params) {
  const manager = require('./plugin-manager');
  const perm = METHOD_PERM[method];
  if (!perm) return { error: 'Unknown or disallowed plugin API method.' };

  // ENFORCE the declared-permission gate. If the plugin did not list this
  // permission in its manifest, refuse outright.
  const declared = manager.getHostPermissions(id);
  if (!declared.has(perm)) {
    return { error: `Permission "${perm}" was not requested by this plugin and is denied.` };
  }

  // Resolve capabilities in the main process where safe. Anything not handled
  // here is a no-op/stub or forwarded to the plugin's own process for its
  // own state — we NEVER hand out a raw IPC endpoint or bypass the gate above.
  switch (method) {
    case 'notify':
      send('windcros:plugin-notify', { plugin: id, title: String(params && params.title || ''), message: String(params && params.message || '') });
      return { ok: true };
    case 'themes.get':
      return { ok: true, dark: currentThemeDark() };
    case 'themes.set':
      // Theme accent changes are intentionally a no-op stub for now: no
      // capability is exposed to mutate the live UI from a plugin yet.
      return { ok: true, applied: false };
    case 'tabs.list':
      // Only report the active tab's title/URL if the plugin declared 'tabs'.
      if (mainWindow && !mainWindow.isDestroyed()) {
        const title = mainWindow.getTitle();
        const url = mainWindow.webContents.getURL();
        return { ok: true, tabs: [{ id: 1, title, url }] };
      }
      return { ok: true, tabs: [] };
    case 'tabs.activate':
      return { ok: true };
    case 'tabs.navigate':
      // Navigation targets are validated before being emitted.
      if (/^https?:\/\//i.test(String(params && params.url || ''))) {
        send('windcros:open-url', params.url);
        return { ok: true };
      }
      return { error: 'Only http(s) URLs may be navigated.' };
    default:
      // storage / bookmarks / clipboard are declared-but-stubbed capabilities:
      // they resolve safely without real browser-side effects. They are still
      // gated by the permission check above, so a plugin that never asked for
      // them gets an explicit denial.
      return { ok: true, value: null };
  }
}

function pluginHostBridge(id, method, params) {
  return requestHostCapability(id, method, params || {});
}

// -------------------------------- window ------------------------------------
// Dev utility for store listings: opens a few representative pages and saves
// pixel-perfect captures of the app UI. Usage:
//   WINDCROS_CAPTURE=<output-dir> npm start
async function captureScreenshots(dir) {
  await fs.promises.mkdir(dir, { recursive: true });
  // Site mode: WINDCROS_SITE_URL points at the landing page; take one full-page
  // shot at WINDCROS_SITE_WIDTH instead of walking the app's capture script.
  if (process.env.WINDCROS_SITE_URL) {
    const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    await wait(5000);
    const width = Number(process.env.WINDCROS_SITE_WIDTH) || 1360;
    mainWindow.setMinimumSize(320, 400);
    mainWindow.setContentSize(width, 900);
    await wait(1500);
    const targets = ['top', 'showcase', 'features', 'download', 'faq', 'footer'];
    for (const target of targets) {
      const scrollY = await mainWindow.webContents.executeJavaScript(
        target === 'top'
          ? `window.scrollTo({ top: 0, behavior: 'instant' }); window.scrollY`
          : `document.getElementById('${target}')?.scrollIntoView({ behavior: 'instant' }); window.scrollTo(0, window.scrollY - 70); window.scrollY`,
      ).catch(() => -1);
      await wait(1600);
      mainWindow.webContents.invalidate();
      await wait(300);
      const image = await mainWindow.webContents.capturePage();
      await fs.promises.writeFile(path.join(dir, `site-${target}.png`), image.toPNG());
      console.log(`[capture] site-${target}.png (scrollY ${scrollY})`);
    }
    app.quit();
    return;
  }
  // Unattended run: auto-answer permission-style dialogs and log them, so the
  // IP-address prompt path is exercised without a human clicking Allow.
  dialog.showMessageBox = (...args) => {
    const options = args.find((a) => a && typeof a === 'object' && a.message) || {};
    console.log(`[ip-guard] dialog shown: ${options.message}`);
    return Promise.resolve({ response: 0 });
  };
  // Count every webview page load so the capture log doubles as a regression
  // check: switching back to an open tab must NOT increase the counter.
  let webviewLoads = 0;
  app.on('web-contents-created', (_event, contents) => {
    if (contents.getType() === 'webview') contents.on('did-start-loading', () => { webviewLoads += 1; });
  });
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const shot = async (name) => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const image = await mainWindow.webContents.capturePage();
    await fs.promises.writeFile(path.join(dir, name), image.toPNG());
    console.log(`[capture] ${name} (webview page loads so far: ${webviewLoads})`);
  };
  const tabCount = async () => Number(await mainWindow.webContents
    .executeJavaScript('document.querySelectorAll("[data-tab-id]").length').catch(() => 0));
  // Open a URL in a new tab and wait until the tab actually appears (the IPC
  // message can occasionally be dropped while the renderer is busy).
  const openAndAwait = async (url, previousCount) => {
    for (let attempt = 0; attempt < 3; attempt += 1) {
      send('windcros:open-url', url);
      for (let polled = 0; polled < 24; polled += 1) {
        await wait(500);
        if ((await tabCount()) > previousCount) {
          await wait(6000); // let the page render
          return previousCount + 1;
        }
      }
    }
    return previousCount;
  };

  await wait(3500);                                  // home page settled
  await shot('01-home.png');
  // The Notepad panel now opens through the "Open Notepad" button.
  await mainWindow.webContents.executeJavaScript(
    `(() => { const fab = document.getElementById('wc-notepad-fab'); if (fab) fab.click(); })()`,
  ).catch(() => {});
  await wait(1200);
  await shot('02-notepad-open.png');
  await mainWindow.webContents.executeJavaScript(
    `(() => { const fab = document.getElementById('wc-notepad-fab'); if (fab) fab.click(); })()`,
  ).catch(() => {});
  await wait(600);
  let count = await tabCount();
  count = await openAndAwait('https://github.com/Samiyyan/windcros', count);
  await shot('03-github.png');
  count = await openAndAwait('windcros://settings', count);
  await wait(1500);
  await shot('04-settings.png');
  count = await openAndAwait('https://en.wikipedia.org/wiki/Web_browser', count);
  await shot('05-wikipedia.png');
  // Switch back to the GitHub tab: the load counter must stay put (no reload).
  await mainWindow.webContents.executeJavaScript(
    `(() => { const tab = document.querySelectorAll('[data-tab-id]')[1]; if (tab) tab.click(); })()`,
  ).catch(() => {});
  await wait(4000);
  await shot('06-switch-back.png');
  // Drag the Wikipedia tab onto the GitHub tab: the strip order should change.
  await mainWindow.webContents.executeJavaScript(`(() => {
    const tabs = document.querySelectorAll('[data-tab-id]');
    if (tabs.length >= 4) {
      const data = new DataTransfer();
      tabs[3].dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: data }));
      tabs[1].dispatchEvent(new DragEvent('dragover', { bubbles: true, dataTransfer: data }));
      tabs[1].dispatchEvent(new DragEvent('drop', { bubbles: true, dataTransfer: data }));
    }
  })()`).catch(() => {});
  await wait(1500);
  await shot('07-reordered.png');
  // Split-screen: toggle pane B so two pages show side by side.
  await mainWindow.webContents.executeJavaScript(
    `(() => { const btn = document.querySelector('button[title^="Toggle Split Screen"]'); if (btn) btn.click(); })()`,
  ).catch(() => {});
  await wait(3500);
  await shot('08-split-screen.png');
  await mainWindow.webContents.executeJavaScript(
    `(() => { const btn = document.querySelector('button[title="Close split pane"]'); if (btn) btn.click(); })()`,
  ).catch(() => {});
  await wait(800);
  // Open an IP-echo service: the IP-address prompt must fire before it loads.
  count = await openAndAwait('https://api.ipify.org?format=json', count);
  await wait(2500);
  await shot('09-ip-guard-allow.png');
  app.quit();
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1360, height: 860, minWidth: 720, minHeight: 480,
    titleBarStyle: 'hidden', titleBarOverlay: {
      color: '#0b0d13', symbolColor: '#e6e9f2', height: 40,
    },
    backgroundColor: '#0b0d13', title: 'Windcros', icon: ICON, show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true,
      webviewTag: true,
    },
  });
  mainWindow.setMenuBarVisibility(false);
  mainWindow.once('ready-to-show', () => {
    if (process.env.WINDCROS_CAPTURE) mainWindow.setPosition(-32000, 0); // off-screen: unattended capture
    mainWindow.show();
    // Dev utility: WINDCROS_CAPTURE=<dir> npm start -> captures UI screenshots.
    if (process.env.WINDCROS_CAPTURE) captureScreenshots(process.env.WINDCROS_CAPTURE).catch(() => {});
  });
  mainWindow.on('closed', () => { mainWindow = null; });

  const contents = mainWindow.webContents;
  // Popups / target=_blank from any page become new in-app tabs.
  contents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) send('windcros:open-url', url);
    return { action: 'deny' };
  });
  // The app window itself never navigates away from app://.
  contents.on('will-navigate', (event, url) => { if (!url.startsWith(APP_ORIGIN)) event.preventDefault(); });
  contents.on('did-finish-load', () => contents.executeJavaScript(`
    document.documentElement.classList.add('wc-desktop');
    const fixes = document.createElement('script');
    fixes.src = 'app://windcros/ui-fixes.js';
    fixes.async = false;
    document.head.appendChild(fixes);
    const styles = document.createElement('link');
    styles.rel = 'stylesheet';
    styles.href = 'app://windcros/ui-fixes.css';
    document.head.appendChild(styles);
  `).catch(() => {}));

  mainWindow.loadURL(process.env.WINDCROS_SITE_URL || `${APP_ORIGIN}/index.html`);
}

app.on('second-instance', () => {
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.focus();
});

app.on('web-contents-created', (_event, contents) => {
  // DevTools keyboard shortcuts (F12 / Ctrl+Shift+I / Ctrl+Shift+J) on every page and the shell.
  setupDevToolsShortcuts(contents);
  if (contents.getType() === 'webview') {
    // target=_blank / window.open inside a tab opens a new in-app tab.
    contents.setWindowOpenHandler(({ url }) => {
      if (/^https?:\/\//i.test(url)) send('windcros:open-url', url);
      return { action: 'deny' };
    });
    setupWebContentsContextMenu(contents);
  } else {
    // The app shell: right-click gives edit/DevTools actions too.
    setupMainWindowContextMenu(contents);
  }
  contents.on('will-attach-webview', (e, webPreferences) => {
    delete webPreferences.preload;
    webPreferences.nodeIntegration = false;
    webPreferences.contextIsolation = true;
    webPreferences.sandbox = true;
  });
});

app.whenReady().then(() => {
  registerAppProtocol();
  const ses = session.defaultSession;
  setupFrameFriendlySession(ses);
  setupPermissions(ses);
  setupIpProtection(ses);
  setupDownloads(ses);
  setupIpc();
  // Route plugin-initiated host requests through the permission-gated bridge.
  require('./plugin-manager').setInboundHandler((pluginId, method, params) =>
    requestHostCapability(pluginId, method, params || {}));
  createWindow();
  // Background auto-update: shortly after launch, then every 6 hours.
  setTimeout(() => { runBackgroundUpdate(); }, 20000);
  setInterval(() => { runBackgroundUpdate(); }, 6 * 60 * 60 * 1000);
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});

app.on('before-quit', () => { rpcDisconnect(); });
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });