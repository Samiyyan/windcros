'use strict';
// Windcros Plugin Manager (Electron main process).
// Owns the on-disk plugin directory, install/activate/deactivate/uninstall,
// update checks against the catalog, and spawns the isolated Python runtime.
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');
const crypto = require('crypto');

const PLUGINS_DIR_ENV = 'WINDCROS_PLUGINS_DIR';

function pluginsDir() {
  if (process.env[PLUGINS_DIR_ENV]) return process.env[PLUGINS_DIR_ENV];
  // In the repo: <repo>/plugins (gitignored). In a packaged app: userData.
  const repoDir = path.join(__dirname, '..', '..', 'plugins');
  try { fs.mkdirSync(repoDir, { recursive: true }); return repoDir; } catch { /* continue */ }
  const { app } = require('electron');
  return path.join(app.getPath('userData'), 'plugins');
}

// Super-simple lock-free JSON store for installed plugin records + settings.
function storeFile() {
  return path.join(pluginsDir(), 'windcros-state.json');
}
function readState() {
  try { return JSON.parse(fs.readFileSync(storeFile(), 'utf8')); }
  catch { return { installed: {}, enabled: {} }; }
}
function writeState(state) {
  fs.mkdirSync(path.dirname(storeFile()), { recursive: true });
  fs.writeFileSync(storeFile(), JSON.stringify(state, null, 2), { mode: 0o600 });
}

// ---------------------------------------------------------------------------
// Manifest reading / validation
// ---------------------------------------------------------------------------
function readManifest(pluginDir, id) {
  const file = path.join(pluginDir, 'manifest.json');
  try {
    const manifest = JSON.parse(fs.readFileSync(file, 'utf8'));
    if (!manifest || manifest.id !== id) throw new Error('missing');
    return manifest;
  } catch {
    throw new Error('Plugin manifest is missing or invalid.');
  }
}

// Resolve the plugin directory for a catalog id (path-traversal safe).
function resolvePluginDir(root, id) {
  const safe = /^[a-z][a-z0-9_-]{2,63}$/.test(String(id));
  if (!safe) throw new Error('Invalid plugin identifier.');
  return path.join(root, String(id));
}

// ---------------------------------------------------------------------------
// Catalog + update checking
// Reads the committed plugin catalog (maintained by the GitHub publisher at
// src/plugins/catalog.json). No Supabase dependency here — the browser app must
// never require server-only packages.
// ---------------------------------------------------------------------------
const catalogPath = () => path.join(__dirname, '..', 'src', 'plugins', 'catalog.json');

function readLocalCatalog() {
  try { return JSON.parse(fs.readFileSync(catalogPath(), 'utf8')); } catch { return []; }
}

async function fetchCatalog() {
  // Prefer the committed file (works offline and in the packaged app). The
  // GitHub publisher keeps it in sync with published plugins.
  return readLocalCatalog();
}

// Available plugins shaped for the store UI.
async function availablePlugins() {
  const list = await fetchCatalog();
  return (Array.isArray(list) ? list : []).map((p) => ({
    id: p.id,
    name: p.name,
    developer: p.developer || 'Windcros',
    short_description: p.short_description || '',
    version: p.version,
    apis: p.apis || [],
    entry: p.entry || 'plugin.py',
    logo: p.logo || '',
    // package_url points at the release asset / raw archive; resolved by the
    // publisher. Fall back to a raw source directory fetch below.
    package_url: p.package_url || '',
    download_url: p.download_url || '',
  }));
}

function latestLocal(data) {
  try { return JSON.parse(data.then).version; } catch { return null; }
  void data;
}

const semverGt = (a, b) => {
  const pa = String(a).split('.').map(Number), pb = String(b).split('.').map(Number);
  for (let i = 0; i < 3; i++) {
    const x = Number(pa[i] || 0), y = Number(pb[i] || 0);
    if (x !== y) return x > y;
  }
  return false;
};

// ---------------------------------------------------------------------------
// Install: copy the approved plugin from the source of truth.
// Sources, in order:
//   1. entry.package_url / entry.download_url  -> a .zip served by GitHub
//   2. the committed src/plugins/<id>/ in this repo (dev/packaged with the
//      source present)
// No source is fetched from an arbitrary host the publisher didn't control.
// ---------------------------------------------------------------------------
async function installFromCatalog(entry) {
  if (!entry || !entry.id) throw new Error('Invalid catalog entry.');
  const root = pluginsDir();
  const target = resolvePluginDir(root, entry.id);
  if (fs.existsSync(target) && fs.existsSync(path.join(target, 'manifest.json'))) {
    throw new Error('Plugin is already installed.');
  }
  const { fetch } = globalThis;

  // Option A: provider URL (a .zip archive we trust from the publisher).
  const providerUrl = entry.package_url || entry.download_url;
  let usedZip = false;
  if (providerUrl && /\.zip(\?|$)/i.test(providerUrl)) {
    const res = await fetch(providerUrl);
    if (!res.ok) throw new Error('Failed to download plugin package.');
    const buf = Buffer.from(await res.arrayBuffer());
    const zipPath = path.join(root, `${entry.id}.zip`);
    fs.writeFileSync(zipPath, buf);
    const { extract } = require('./extract-zip');
    await extract(zipPath, target);
    fs.unlinkSync(zipPath);
    usedZip = true;
  }

  // Option B: committed repo source at src/plugins/<id>/
  if (!usedZip) {
    const srcDir = path.join(__dirname, '..', 'src', 'plugins', entry.id);
    if (!fs.existsSync(srcDir)) {
      throw new Error('No install source available for this plugin. The publisher must provide a package_url or the repo source.');
    }
    fs.mkdirSync(target, { recursive: true });
    copyTree(srcDir, target);
  }

  // Validate manifest + record as installed.
  try {
    const manifest = readManifest(target, entry.id);
    const state = readState();
    state.installed[entry.id] = { ...manifest, source: usedZip ? 'package' : 'repo', installedAt: new Date().toISOString() };
    if (state.enabled[entry.id] === undefined) state.enabled[entry.id] = true;
    writeState(state);
    return { id: entry.id, manifest, target };
  } catch (err) {
    fs.rmSync(target, { recursive: true, force: true });
    throw err;
  }
}

function copyTree(src, dest) {
  const entries = fs.readdirSync(src, { withFileTypes: true });
  for (const ent of entries) {
    const s = path.join(src, ent.name);
    const d = path.join(dest, ent.name);
    if (ent.isDirectory()) { fs.mkdirSync(d, { recursive: true }); copyTree(s, d); }
    else if (ent.isFile()) fs.copyFileSync(s, d);
  }
}

async function uninstall(id) {
  const root = pluginsDir();
  const target = resolvePluginDir(root, id);
  fs.rmSync(target, { recursive: true, force: true });
  const state = readState();
  delete state.installed[id];
  delete state.enabled[id];
  writeState(state);
  return { ok: true };
}

async function setEnabled(id, enabled) {
  const root = pluginsDir();
  resolvePluginDir(root, id);
  const state = readState();
  state.enabled[id] = Boolean(enabled);
  writeState(state);
  // Disabling immediately stops the plugin process so it can no longer make
  // host API calls. Enabling does NOT auto-restart (the UI calls launchPlugin
  // explicitly if it wants to).
  if (!enabled) {
    stopPlugin(id);
    // Drop it from the running registry even if stopPlugin already cleared it.
    running.delete(id);
  }
  return { ok: true };
}

async function listInstalled() {
  const state = readState();
  return Object.entries(state.installed).map(([id, manifest]) => ({
    id, manifest, enabled: state.enabled[id] !== false,
  }));
}

async function checkForUpdates() {
  const catalog = await availablePlugins();
  const state = readState();
  const updates = [];
  for (const entry of catalog) {
    const local = state.installed[entry.id];
    if (local && semverGt(entry.version, local.version || '0.0.0')) {
      updates.push({ id: entry.id, localVersion: local.version, newVersion: entry.version });
    }
  }
  return updates;
}

// ---------------------------------------------------------------------------
// Python runtime — isolated subprocess.
// A plugin is launched as an external `python3 -I windcros_runtime` process
// with NO network/browser integration baked in. The bridge only exposes the
// whitelisted API surface the plugin declared in its manifest.
// ---------------------------------------------------------------------------
function pythonBridgePath() {
  return path.join(__dirname, 'python_runtime.py');
}

// In-flight bridge request registry: plugin_id -> { methods, calling }
const running = new Map(); // id -> { proc, token, manifest, lines }

// The main process registers a handler for inbound (plugin->host) requests.
// This lets the permission-gated host bridge live in main.js while the plugin
// manager stays a transport. Set via `setInboundHandler`.
let inboundHandler = null;
function setInboundHandler(fn) { inboundHandler = fn; }
function getInboundHandler() { return inboundHandler; }

function ensurePython() {
  const candidates = ['python3', 'python'];
  for (const bin of candidates) {
    try {
      const out = require('child_process').spawnSync(bin, ['--version'], { encoding: 'utf8' });
      if (out.status === 0 && /Python 3/.test(out.stdout || out.stderr || '')) {
        return { bin, version: (out.stdout || out.stderr).trim() };
      }
    } catch { /* try next */ }
  }
  return null;
}

// Launch a plugin in an isolated subprocess. Returns { proc, port } on success.
async function launchPlugin(id, { enableNetwork = false } = {}) {
  const python = ensurePython();
  if (!python) {
    throw new Error('Python 3 was not found on PATH. Install Python to run Python plugins.');
  }
  const root = pluginsDir();
  const dir = resolvePluginDir(root, id);
  if (!fs.existsSync(path.join(dir, 'plugin.py'))) {
    throw new Error('plugin.py is missing from the installed plugin.');
  }
  const manifest = readManifest(dir, id);
  // Build a SANITIZED environment for the plugin subprocess. We never pass the
  // host's full env — plugins are untrusted and must not see tokens, keys,
  // proxy/cookie-related vars or anything they didn't already have access to.
  const token = crypto.randomBytes(8).toString('hex');
  const sanitizedEnv = {};
  // Keep only harmless base-system vars; drop anything that hints at the real
  // profile (APPDATA / LOCALAPPDATA / USERPROFILE would point at Chromium's
  // session & password dirs) and never pass host secrets.
  const allowEnv = ['PATH', 'SystemRoot', 'WINDIR', 'TEMP', 'TMP', 'LANG', 'LC_ALL', 'PYTHONIOENCODING', 'COMSPEC', 'PATHEXT', 'PYTHONUTF8'];
  for (const key of allowEnv) {
    if (process.env[key] !== undefined) sanitizedEnv[key] = process.env[key];
  }
  // Plugin-scoped vars only.
  sanitizedEnv.WINDCROS_PLUGIN_ID = id;
  sanitizedEnv.WINDCROS_PLUGIN_TOKEN = token;
  sanitizedEnv.PYTHONPATH = dir;
  // Force all "profile" env vars to the sandboxed plugin dir so the real
  // Chromium session / cookie path is never even referenced.
  const isolate = ['HOME', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA'];
  for (const key of isolate) sanitizedEnv[key] = dir;
  const proc = spawn(python.bin, ['-I', pythonBridgePath(), id, manifest.entry || 'plugin.py', token], {
    cwd: dir,
    env: sanitizedEnv,
    stdio: ['pipe', 'pipe', 'pipe'],
    windowsHide: true,
  });
  const rec = { proc, id, token, manifest, lines: [] };
  running.set(id, rec);

  // Parse bridge messages from the child's stdout.
  let buf = '';
  proc.stdout.on('data', (d) => {
    buf += d.toString('utf8');
    let idx;
    while ((idx = buf.indexOf('\n')) !== -1) {
      const line = buf.slice(0, idx).trim();
      buf = buf.slice(idx + 1);
      if (!line) continue;
      let obj;
      try { obj = JSON.parse(line); } catch { continue; }
      if (!obj) continue;
      if (obj.t === 'res' && obj.id && rec.pending) {
        const waiter = rec.pending.get(obj.id);
        if (waiter) { rec.pending.delete(obj.id); obj.error ? waiter.reject(new Error(obj.error)) : waiter.resolve(obj.result); }
      } else if (obj.t === 'evt' && obj.method === 'ready') {
        rec.ready = true;
      } else if (obj.t === 'req' && obj.method) {
        // The PLUGIN is asking the host for a capability. Route it through the
        // permission-gated inbound handler registered by the main process, and
        // write the response (or the denial) back to the plugin.
        const onInbound = getInboundHandler();
        Promise.resolve(onInbound ? onInbound(id, obj.method, obj.params || {}) : { error: 'No host bridge.' })
          .then((result) => {
            const reply = JSON.stringify({ t: 'res', id: obj.id, result: result || {}, error: null });
            try { proc.stdin.write(reply + '\n'); } catch { /* plugin gone */ }
          })
          .catch((err) => {
            const reply = JSON.stringify({ t: 'res', id: obj.id, result: null, error: String(err && err.message || err) });
            try { proc.stdin.write(reply + '\n'); } catch { /* plugin gone */ }
          });
      }
    }
  });
  let stderr = '';
  proc.stderr.on('data', (d) => { stderr += d; process.stderr.write('[plugin:' + id + '] ' + d); });
  proc.on('exit', () => { running.delete(id); });

  // A tiny delay so the runtime prints 'ready'; then return.
  await new Promise((r) => setTimeout(r, 120));
  const state = readState();
  state.running = state.running || {};
  state.running[id] = { pid: proc.pid, startedAt: new Date().toISOString(), ready: rec.ready || null };
  writeState(state);
  return { proc, id, token, manifest, python, ready: rec.ready || null };
}

// Forward a whitelisted API call to a running plugin's process via stdio,
// and resolve with the plugin's reply.
function hostBridge(id, method, params) {
  const rec = running.get(id);
  if (!rec) return Promise.reject(new Error('Plugin is not running.'));
  const callId = (rec.seq = (rec.seq || 0) + 1);
  if (!rec.pending) rec.pending = new Map();
  return new Promise((resolve, reject) => {
    rec.pending.set(callId, { resolve, reject });
    rec.proc.stdin.write(JSON.stringify({ t: 'req', id: callId, method, params }) + '\n');
    // Timeout
    setTimeout(() => {
      if (rec.pending && rec.pending.has(callId)) {
        rec.pending.delete(callId);
        reject(new Error('Plugin bridge timeout.'));
      }
    }, 5000);
  });
}

function stopPlugin(id) {
  const rec = running.get(id);
  if (rec) {
    try { rec.proc.kill(); } catch { /* already gone */ }
    running.delete(id);
  }
  const state = readState();
  const runningState = state.running && state.running[id];
  if (runningState) {
    // fallback kill by pid
    try { process.kill(runningState.pid); } catch { /* already gone */ }
    delete state.running[id];
    writeState(state);
  } else {
    writeState(state);
  }
}

function stopAll() {
  for (const id of Array.from(running.keys())) stopPlugin(id);
  const state = readState();
  state.running = {};
  writeState(state);
}

// Return the set of permissions a currently-ENABLED plugin declared (from its
// installed manifest). The host bridge relies on this to gate every call: a
// disabled or unknown plugin returns an empty set, so the bridge denies every
// capability request. This makes "disable" take effect immediately, even for
// a process that somehow survives.
function getHostPermissions(id) {
  const safe = /^[a-z][a-z0-9_-]{2,63}$/.test(String(id || ''));
  if (!safe) return new Set();
  const state = readState();
  if (state.enabled[id] === false) return new Set(); // disabled -> no capabilities
  const rec = running.get(id);
  if (rec && rec.manifest && Array.isArray(rec.manifest.apis)) {
    return new Set(rec.manifest.apis);
  }
  // Fall back to reading the manifest from disk (plugin may not be "running"
  // in the registry map yet).
  try {
    const dir = resolvePluginDir(pluginsDir(), id);
    const manifest = readManifest(dir, id);
    return new Set(Array.isArray(manifest.apis) ? manifest.apis : []);
  } catch {
    return new Set();
  }
}

// ---------------------------------------------------------------------------
function sanitizeForSidebar(manifest) {
  return {
    id: manifest.id,
    name: manifest.name,
    version: manifest.version,
    description: manifest.short_description || '',
    apis: manifest.apis || [],
    enabled: true,
  };
}

module.exports = {
  pluginsDir, installFromCatalog, uninstall, setEnabled, listInstalled,
  checkForUpdates, availablePlugins, launchPlugin, stopPlugin, stopAll, ensurePython,
  readManifest, resolvePluginDir, sanitizeForSidebar, hostBridge, getHostPermissions,
  setInboundHandler,
};