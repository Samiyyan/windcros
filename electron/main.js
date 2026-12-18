'use strict';

const { app, BrowserWindow, ipcMain, session, protocol, dialog, shell } = require('electron');
const path = require('path');
const fs = require('fs');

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

let mainWindow = null;
let permissionDefaults = { camera: 'ask', microphone: 'ask', geolocation: 'ask', notifications: 'ask', clipboard: 'ask', autoplay: 'allow' };
let sitePermissions = {};
const sessionDecisions = new Map(); // "host|permission" -> boolean (remembered until quit)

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

  ses.webRequest.onHeadersReceived((details, callback) => {
    const headers = { ...details.responseHeaders };
    const isAppRequest = details.url.startsWith(APP_ORIGIN);

    if (!isAppRequest) {
      // 1) Frame-blocking headers
      stripHeader(headers, 'x-frame-options');
      stripHeader(headers, 'cross-origin-embedder-policy');
      stripHeader(headers, 'cross-origin-opener-policy');
      for (const key of Object.keys(headers)) {
        const lower = key.toLowerCase();
        if (lower === 'content-security-policy' || lower === 'content-security-policy-report-only') {
          headers[key] = headers[key]
            .map((policy) => policy.split(';').filter((d) => !/^\s*frame-ancestors\b/i.test(d)).join(';'))
            .filter((policy) => policy.trim() !== '');
          if (headers[key].length === 0) delete headers[key];
        }
      }

      // 2) Cookies must survive being embedded (third-party context)
      if (details.url.startsWith('https:')) {
        for (const key of Object.keys(headers)) {
          if (key.toLowerCase() !== 'set-cookie') continue;
          headers[key] = headers[key].map((cookie) => {
            const cleaned = cookie.replace(/;\s*SameSite=[^;]*/gi, '').replace(/;\s*Secure/gi, '');
            return `${cleaned}; SameSite=None; Secure`;
          });
        }
      }

      // 3) Let the app's own fetch() calls (search suggestions etc.) read cross-origin responses.
      //    Only for requests that were made by the app:// page itself.
      if (details.referrer && details.referrer.startsWith(APP_ORIGIN)) {
        stripHeader(headers, 'access-control-allow-origin');
        headers['Access-Control-Allow-Origin'] = ['*'];
      }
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
    const { response } = await dialog.showMessageBox(mainWindow, {
      type: 'question',
      buttons: ['Allow', 'Block'],
      defaultId: 1,
      cancelId: 1,
      title: 'Site permission',
      message: `${host || 'This site'} wants to use your ${key}.`,
      detail: 'You can change this anytime in Windcros settings.',
    });
    const allowed = response === 0;
    sessionDecisions.set(cacheKey, allowed);
    if (!allowed) allAllowed = false;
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
      sizeBytes: item.getTotalBytes() || item.getReceivedBytes(),
      receivedBytes: item.getReceivedBytes(),
      state,
      startedAt,
      mimeType: item.getMimeType() || 'application/octet-stream',
    });
    send('windcros:download', snapshot('downloading'));
    item.on('updated', () => send('windcros:download', snapshot('downloading')));
    item.once('done', (_e, state) => {
      send('windcros:download', snapshot(state === 'completed' ? 'completed' : state === 'cancelled' ? 'cancelled' : 'failed'));
      if (state === 'completed') shell.showItemInFolder(savePath);
    });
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
function setupIpc() {
  ipcMain.on('windcros:window-control', (_e, action) => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    if (action === 'minimize') mainWindow.minimize();
    else if (action === 'maximize') (mainWindow.isMaximized() ? mainWindow.unmaximize() : mainWindow.maximize());
    else if (action === 'close') mainWindow.close();
  });
  ipcMain.handle('windcros:discord-rpc', (_e, enabled, payload) => rpcUpdate(!!enabled, payload));
  ipcMain.on('windcros:sync-permissions', (_e, defaults, sites) => {
    if (defaults && typeof defaults === 'object') permissionDefaults = { ...permissionDefaults, ...defaults };
    if (sites && typeof sites === 'object') sitePermissions = sites;
    sessionDecisions.clear();
  });
}

// -------------------------------- window ------------------------------------
function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1360, height: 860, minWidth: 720, minHeight: 480,
    frame: false, backgroundColor: '#0b0d13', title: 'Windcros', icon: ICON, show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true,
    },
  });
  mainWindow.setMenuBarVisibility(false);
  mainWindow.once('ready-to-show', () => mainWindow.show());
  mainWindow.on('closed', () => { mainWindow = null; });

  const contents = mainWindow.webContents;
  // Popups / target=_blank from any page become new in-app tabs.
  contents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) send('windcros:open-url', url);
    return { action: 'deny' };
  });
  // The app window itself never navigates away from app://.
  contents.on('will-navigate', (event, url) => { if (!url.startsWith(APP_ORIGIN)) event.preventDefault(); });
  contents.on('did-finish-load', () => contents.executeJavaScript("document.documentElement.classList.add('wc-desktop')").catch(() => {}));

  mainWindow.loadURL(`${APP_ORIGIN}/index.html`);
}

app.on('second-instance', () => {
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.focus();
});

app.whenReady().then(() => {
  registerAppProtocol();
  const ses = session.defaultSession;
  setupFrameFriendlySession(ses);
  setupPermissions(ses);
  setupDownloads(ses);
  setupIpc();
  createWindow();
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});

app.on('before-quit', () => { rpcDisconnect(); });
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
