'use strict';
/* Windcros Plugin Workspace — GitHub-first single-page editor.
 *
 * Lets a signed-in developer edit a plugin's files and submit them as a pull
 * request. Files live in-memory (and in a localStorage draft), never on the
 * server until the PR is created. Monaco (CDN) with a plain-textarea fallback.
 *
 * API routes used (all via window.WCPlatform.api.call):
 *   GET  /api/auth/github/me     identity (via auth.me())
 *   GET  /api/plugins/<id>        workspace metadata + PR ref (best-effort seed)
 *   POST /api/plugins/submit      create the PR
 *   POST /api/plugins             create a workspace row if none exists (best-effort)
 *
 * Workspace is keyed by ?plugin=<id> in the query string.
 */
const P = window.WCPlatform;
if (!P) { document.body.innerHTML = '<div style="padding:40px;color:#f87171">Platform client not loaded.</div>'; throw new Error('no platform'); }

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));
const esc = P.escapeHtml;

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------
const MAX_FILE_BYTES = 512 * 1024;       // must match the server
const MAX_FILES = 100;                    // must match the server
const ID_RE = /^[a-z][a-z0-9_-]{2,63}$/;
const PERMISSIONS = ['notifications', 'tabs', 'navigation', 'bookmarks', 'themes', 'clipboard', 'network', 'storage'];
const DRAFT_KEY_PREFIX = 'wc_ws_';

// Editor language by file extension.
const EXT_LANG = {
  py: 'python', json: 'json', js: 'javascript', mjs: 'javascript', ts: 'typescript',
  css: 'css', scss: 'scss', html: 'html', md: 'markdown', txt: 'plaintext',
  yml: 'yaml', yaml: 'yaml', xml: 'xml', sh: 'shell', sql: 'sql',
};

// File tree icon-ish labels (single char glyphs, not emoji).
const FOLDER_GLYPH = '+';
const FILE_GLYPH = '.';

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
const state = {
  pluginId: null,       // from ?plugin=  (the workspace key)
  name: '',             // display name (seeded from workspace/draft)
  files: new Map(),     // path -> content (flat, submission order not meaningful)
  activePath: null,     // currently open file path
  monaco: null,         // global monaco (after load)
  editor: null,         // monaco editor instance
  fallback: null,       // textarea used when monaco unavailable
  dirty: false,         // unsaved (localStorage) changes pending
  savedTimer: null,
  workspaceFallback: null, // { name, version, description } metadata if server row found
};

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------
function toast(m, t, title) { P.toast(m, t || 'info', title || ''); }
function uid() { return Math.random().toString(36).slice(2, 10); }
function byteLen(s) { return new Blob([String(s ?? '')]).size; }
function parseId() {
  const u = new URLSearchParams(window.location.search);
  return String(u.get('plugin') || '').trim();
}
function draftKey(id) { return DRAFT_KEY_PREFIX + id; }

/* Read a manifest.json into stable fields, tolerating common aliases. */
function readManifest(content, pluginId) {
  let obj = {};
  try { obj = JSON.parse(content || '{}'); } catch { /* keep {} */ }
  // id prefers the manifest; the workspace key is the fallback.
  const id = String(obj.id || pluginId || '');
  return {
    id,
    name: String(obj.name || ''),
    version: String(obj.version || '0.1.0'),
    short_description: String(obj.short_description ?? obj.description ?? ''),
    entry: String(obj.entry || 'main.py'),
    apis: Array.isArray(obj.apis) ? obj.apis : [],
  };
}

// ---------------------------------------------------------------------------
// Starter project seed
// ---------------------------------------------------------------------------
function starterFiles(id) {
  const manifest = {
    id,
    name: state.name || id,
    version: '0.1.0',
    short_description: 'A new Windcros plugin.',
    entry: 'main.py',
    apis: [],
  };
  const mainPy = `import windcros\n\ndef main():\n    windcros.log("${id} is ready")\n\nwindcros.on_ready(main)\n`;
  const readme = `# ${manifest.name}\n\nA plugin for the Windcros browser.\n\n## Permissions\n\nNone requested yet. Declare only what you need in \`manifest.json\`.\n`;
  const map = new Map();
  map.set('manifest.json', JSON.stringify(manifest, null, 2));
  map.set('main.py', mainPy);
  map.set('README.md', readme);
  return map;
}

// ---------------------------------------------------------------------------
// Draft persistence (client-only; real persistence is the PR on GitHub)
// ---------------------------------------------------------------------------
function saveDraft() {
  clearTimeout(state.savedTimer);
  state.savedTimer = setTimeout(() => {
    try {
      const data = {
        pluginId: state.pluginId,
        name: state.name,
        manifest: readManifest(state.files.get('manifest.json'), state.pluginId),
        files: Array.from(state.files.entries()).map(([p, c]) => [p, c]),
      };
      localStorage.setItem(draftKey(state.pluginId), JSON.stringify(data));
      setSaveState('saved');
    } catch (e) {
      setSaveState('dirty');
      // Quota errors are non-fatal; drafts are best-effort.
    }
  }, 400);
}

function loadDraft() {
  try {
    const raw = localStorage.getItem(draftKey(state.pluginId));
    if (!raw) return null;
    const data = JSON.parse(raw);
    if (!data || !Array.isArray(data.files)) return null;
    const files = new Map();
    for (const [p, c] of data.files) {
      if (typeof p === 'string' && typeof c === 'string' && isValidStoredPath(p)) files.set(p, c);
    }
    if (!files.size) return null;
    return {
      name: data.name || '',
      manifest: data.manifest || null,
      files,
    };
  } catch { return null; }
}

function clearDraft() {
  try { localStorage.removeItem(draftKey(state.pluginId)); } catch { /* ignore */ }
}

/* Paths stored in a draft must be safe: no .., no leading / , no backslash. */
function isValidStoredPath(p) {
  if (!p) return false;
  if (p.includes('..') || p.includes('\\') || p.startsWith('/')) return false;
  if (decodeURIComponent(p).includes('..')) return false;
  return true;
}

function setSaveState(mode) {
  const chip = $('#save-chip');
  if (!chip) return;
  chip.classList.remove('dirty', 'saved');
  if (mode === 'saved') { chip.classList.add('saved'); $('#save-label').textContent = 'Saved'; }
  else if (mode === 'dirty') { chip.classList.add('dirty'); $('#save-label').textContent = 'Unsaved…'; }
  else { $('#save-label').textContent = 'Saving…'; }
}

// ---------------------------------------------------------------------------
// File tree rendering
// ---------------------------------------------------------------------------
function buildTree() {
  const tree = {};
  state.files.forEach((_c, path) => {
    const parts = path.split('/');
    let node = tree;
    parts.forEach((seg, i) => {
      const isFile = i === parts.length - 1;
      if (isFile) node['\u0000file:' + seg] = true;
      else { node[seg] = node[seg] || {}; node = node[seg]; }
    });
  });
  return tree;
}

function renderTree() {
  const tree = buildTree();
  const shell = $('#file-tree');
  const parts = [];
  const renderNode = (node, depth) => {
    const keys = Object.keys(node).sort((a, b) => {
      const aF = a.startsWith('\u0000file:'), bF = b.startsWith('\u0000file:');
      if (aF !== bF) return aF ? 1 : -1;
      return a.localeCompare(b);
    });
    for (const k of keys) {
      if (k.startsWith('\u0000file:')) {
        const path = k.slice(7);
        if (path.endsWith('/.keep')) continue; // folder placeholder, hidden from tree
        const active = path === state.activePath;
        parts.push(`<div class="file ${active ? 'active' : ''}" data-path="${esc(path)}" style="padding-left:${10 + depth * 16}px">
          <span style="color:var(--muted);width:12px;text-align:center">${FILE_GLYPH}</span>
          <span class="grow2 nm">${esc(lastSeg(path))}</span>
          <span class="del" data-del="${esc(path)}" title="Delete file">x</span>
        </div>`);
      } else {
        parts.push(`<div class="tree-folder" style="padding-left:${7 + depth * 16}px">
          <span class="fi">v</span><span>${esc(k)}</span></div>`);
        renderNode(node[k], depth + 1);
      }
    }
  };
  renderNode(tree, 0);
  shell.innerHTML = parts.length ? parts.join('') : `<div class="empty" style="padding:24px 10px">No files yet.<br>Create one with + File.</div>`;
  $('#file-count').textContent = state.files.size;
}
function lastSeg(p) { const i = p.lastIndexOf('/'); return i < 0 ? p : p.slice(i + 1); }

// ---------------------------------------------------------------------------
// Monaco editor (with plain-textarea fallback)
// ---------------------------------------------------------------------------
const MONACO_CDN = 'https://cdnjs.cloudflare.com/ajax/libs/monaco-editor/0.52.0/min/vs';

function loadMonaco() {
  return new Promise((resolve) => {
    if (window.monaco && window.monaco.editor) { resolve(true); return; }
    let done = false;
    const finish = (ok) => { if (!done) { done = true; resolve(ok); } };
    const script = document.createElement('script');
    script.src = MONACO_CDN + '/loader.js';
    script.onload = () => {
      try {
        window.require.config({ paths: { vs: MONACO_CDN } });
        window.require(['vs/editor/editor.main'], () => {
          // The cdnjs loader sets a global `monaco` once editor.main loads.
          finish(Boolean(window.monaco && window.monaco.editor));
        });
      } catch { finish(false); }
    };
    script.onerror = () => finish(false);
    document.head.appendChild(script);
    // Never hang forever waiting on the CDN.
    setTimeout(() => finish(Boolean(window.monaco && window.monaco.editor)), 8000);
  });
}

function initEditor() {
  const host = $('#editor-host');
  $('#editor-empty').hidden = false;

  loadMonaco().then((ok) => {
    if (!ok) {
      enableFallbackEditor();
      return;
    }
    try {
      state.monaco = window.monaco;
      state.monaco.editor.defineTheme('ws-dark', {
        base: 'vs-dark', inherit: true, rules: [], colors: {
          'editor.background': '#0f1220',
          'editor.lineHighlightBackground': 'rgba(255,255,255,.03)',
        },
      });
      const el = $('#editor');
      el.hidden = false;
      $('#fallback-editor-wrap').hidden = true;
      state.editor = state.monaco.editor.create(el, {
        value: '',
        language: 'plaintext',
        theme: 'ws-dark',
        automaticLayout: true,
        minimap: { enabled: false },
        fontSize: 13,
        lineNumbers: 'on',
        scrollBeyondLastLine: false,
        wordWrap: 'off',
        tabSize: 2,
        renderWhitespace: 'selection',
        folding: true,
      });
      state.editor.onDidChangeModelContent(() => {
        if (state.activePath) {
          state.files.set(state.activePath, state.editor.getValue());
          state.dirty = true;
          setSaveState('saving');
          saveDraft();
          scheduleValidation();
          syncManifestFromEditor();
        }
      });
      openFile(state.activePath);
    } catch {
      enableFallbackEditor();
    }
  });
}

function enableFallbackEditor() {
  $('#editor').hidden = true;
  $('#fallback-editor-wrap').hidden = false;
  $('#editor-empty').hidden = true;
  state.fallback = $('#fallback-editor');
  state.fallback.addEventListener('input', () => {
    if (state.activePath) {
      state.files.set(state.activePath, state.fallback.value);
      state.dirty = true;
      setSaveState('saving');
      saveDraft();
      scheduleValidation();
      syncManifestFromEditor();
    }
  });
  setupGutter(state.fallback);
  if (state.activePath) loadIntoActiveEditor();
}

function setupGutter(ta) {
  const g = $('#gutter');
  const render = () => {
    if (!ta) return;
    const n = (ta.value.match(/\n/g) || []).length + 1;
    g.innerHTML = Array.from({ length: n }, (_, i) => i + 1).join('\n');
  };
  render();
  ta.addEventListener('input', render);
  ta.addEventListener('scroll', () => { g.scrollTop = ta.scrollTop; });
}

function langFor(path) {
  const i = path.lastIndexOf('.');
  const ext = i < 0 ? '' : path.slice(i + 1).toLowerCase();
  return EXT_LANG[ext] || (path.endsWith('manifest.json') ? 'json' : 'plaintext');
}

function loadIntoActiveEditor() {
  const path = state.activePath;
  if (!path || !state.files.has(path)) return;
  const content = state.files.get(path);
  const lang = langFor(path);
  $('#editor-path').textContent = path;
  $('#editor-lang').textContent = lang;
  $('#rename-btn').hidden = false;
  $('#delete-btn').hidden = false;
  if (state.editor) {
    const model = state.monaco.editor.getModel(state.monaco.Uri.parse('file:///' + urlSafe(path))) ||
      state.monaco.editor.createModel(content, lang, state.monaco.Uri.parse('file:///' + urlSafe(path)));
    state.editor.setModel(model);
  } else if (state.fallback) {
    state.fallback.value = content;
    state.fallback.scrollTop = 0;
    setupGutter(state.fallback);
  }
  toggleManifestPanel(path);
  renderValidation();
}

function urlSafe(path) { return path.split('/').map(encodeURIComponent).join('/'); }

// ---------------------------------------------------------------------------
// Manifest panel visibility + sync
// ---------------------------------------------------------------------------
function openFile(path) {
  state.activePath = path;
  loadIntoActiveEditor();
}

function toggleManifestPanel(path) {
  const showManifest = path === 'manifest.json';
  $('#manifest-panel').hidden = !showManifest;
  if (showManifest) refreshManifestForm();
}

const KNOWN_MANIFEST_KEYS = ['id', 'name', 'version', 'short_description', 'description', 'entry', 'apis'];

function currentManifestContent() {
  const existing = state.files.get('manifest.json');
  if (existing != null) return existing;
  const seed = readManifest('', state.pluginId);
  const str = JSON.stringify({ id: seed.id, name: seed.name || state.name, version: seed.version, short_description: seed.short_description, entry: 'main.py', apis: [] }, null, 2);
  state.files.set('manifest.json', str);
  return str;
}

function refreshManifestForm() {
  let obj = {};
  try { obj = JSON.parse(currentManifestContent() || '{}'); } catch { /* fall through */ }
  $('#mf-id').value = obj.id ?? state.pluginId ?? '';
  $('#mf-name').value = obj.name ?? '';
  $('#mf-version').value = obj.version ?? '0.1.0';
  $('#mf-entry').value = obj.entry ?? 'main.py';
  $('#mf-desc').value = obj.short_description ?? obj.description ?? '';
  const apis = new Set(Array.isArray(obj.apis) ? obj.apis : []);
  $$('#perm-checks input[type=checkbox]').forEach((cb) => { cb.checked = apis.has(cb.value); });
  syncNameFromManifest();
}

/* Take the JSON file and push order/values into the form inputs. */
function syncManifestFromEditor() {
  if (state.activePath !== 'manifest.json') return;
  let obj = {};
  try { obj = JSON.parse(state.files.get('manifest.json') || '{}'); } catch { return; }
  $('#mf-id').value = obj.id ?? state.pluginId ?? '';
  $('#mf-name').value = obj.name ?? '';
  $('#mf-version').value = obj.version ?? '0.1.0';
  $('#mf-entry').value = obj.entry ?? 'main.py';
  $('#mf-desc').value = obj.short_description ?? obj.description ?? '';
  const apis = new Set(Array.isArray(obj.apis) ? obj.apis : []);
  $$('#perm-checks input[type=checkbox]').forEach((cb) => { cb.checked = apis.has(cb.value); });
  syncNameFromManifest();
}

/* Push form values back into the JSON editor content (only when valid JSON). */
function syncManifestFromForm() {
  if (state.activePath !== 'manifest.json') return;
  const raw = currentManifestContent();
  let obj;
  try { obj = JSON.parse(raw); } catch { return; } // keep valid structure; report JSON error separately
  obj.id = $('#mf-id').value.trim().toLowerCase();
  obj.name = $('#mf-name').value.trim();
  obj.version = $('#mf-version').value.trim() || '0.1.0';
  obj.entry = $('#mf-entry').value.trim() || 'main.py';
  obj.short_description = $('#mf-desc').value.trim();
  delete obj.description; // canonicalize to short_description
  // keep alphabetical-ish ordering for readability
  const ordered = {};
  ['id', 'name', 'version', 'short_description', 'entry', 'apis'].forEach((k) => { if (obj[k] !== undefined) ordered[k] = obj[k]; });
  obj = ordered;
  const updated = JSON.stringify(obj, null, 2);
  if (updated !== raw) {
    state.files.set('manifest.json', updated);
    if (state.editor) {
      const model = state.monaco.editor.getModel(state.monaco.Uri.parse('file:///manifest.json'));
      if (model) model.setValue(updated);
    } else if (state.fallback && state.activePath === 'manifest.json') {
      state.fallback.value = updated;
    }
    state.dirty = true;
    setSaveState('saving');
    saveDraft();
    scheduleValidation();
  }
  renderPreview();
}

/* Keep the top-bar name in sync with manifest.name. */
function syncNameFromManifest() {
  const m = readManifest(state.files.get('manifest.json'), state.pluginId);
  if (m.name) { state.name = m.name; $('#ws-name').textContent = m.name; }
  $('#ws-id').textContent = state.pluginId;
}

// ---------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------
let validateTimer = null;
function scheduleValidation() { clearTimeout(validateTimer); validateTimer = setTimeout(renderValidation, 250); }

/* Returns { errors:[], warnings:[] } where each item is { message } */
function validate() {
  const errors = [];
  const warnings = [];
  const manifestRaw = state.files.get('manifest.json');
  const hasManifest = manifestRaw != null;

  if (!hasManifest) {
    errors.push({ level: 'error', message: 'Missing manifest.json — required to submit.' });
  } else {
    let m;
    try { m = JSON.parse(manifestRaw); }
    catch { errors.push({ level: 'error', message: 'manifest.json is not valid JSON.' }); m = null; }
    if (m) {
      const id = String(m.id || '');
      if (!ID_RE.test(id)) {
        errors.push({ level: 'error', message: `manifest "id" must match ${ID_RE} (got "${id || 'empty'}").` });
      } else if (id !== state.pluginId) {
        warnings.push({ level: 'warn', message: `manifest "id" (${id}) differs from workspace id (${state.pluginId}). The manifest value wins on submit.` });
      }
      if (!m.name || !String(m.name).trim()) warnings.push({ level: 'warn', message: 'manifest "name" is empty — the store will fall back to the id.' });
      if (m.version && !/^\d+\.\d+\.\d+/.test(String(m.version))) warnings.push({ level: 'warn', message: `version "${m.version}" is not semver-shaped (x.y.z recommended).` });
      if (m.apis != null && (!Array.isArray(m.apis) || m.apis.some((a) => !PERMISSIONS.includes(a)))) {
        errors.push({ level: 'error', message: 'manifest "apis" must be a subset of known permissions.' });
      }
    }
  }

  // entry file must exist
  let entryName = 'main.py';
  try { const m = JSON.parse(manifestRaw || '{}'); entryName = m.entry || 'main.py'; } catch {}
  if (!state.files.has(entryName)) {
    errors.push({ level: 'error', message: `Entry file "${entryName}" (from manifest "entry") is missing from the file set.` });
  }

  // path / size guards (mirror the server)
  if (state.files.size > MAX_FILES) errors.push({ level: 'error', message: `Too many files (${state.files.size}; max ${MAX_FILES}).` });
  let total = 0;
  state.files.forEach((content, path) => {
    if (path.split('/').includes('..') || path.includes('..') || path.startsWith('/') || path.includes('\\')) {
      errors.push({ level: 'error', message: `Unsafe path "${path}" — path traversal is not allowed.` });
    }
    const bytes = byteLen(content);
    total += bytes;
    if (bytes > MAX_FILE_BYTES) errors.push({ level: 'error', message: `"${path}" is ${(bytes / 1024).toFixed(0)} KB — over the 512 KB per-file limit.` });
    if (/\.(py|pyc|txt|md)$/i.test(path) && /(\brm\s+-rf|shutil\.rmtree|os\.system|subprocess\.|Popen\s*\(|eval\s*\(|exec\s*\(|compile\s*\(|__import__\s*\(|base64\.b64decode)/i.test(content)) {
      errors.push({ level: 'error', message: `Suspicious pattern detected in "${path}" — it will be refused by the server.` });
    }
  });
  if (total > 4 * 1024 * 1024) errors.push({ level: 'error', message: `Total size ${(total / 1048576).toFixed(1)} MB exceeds the 4 MB limit.` });

  return { errors, warnings };
}

function renderValidation() {
  const { errors, warnings } = validate();
  const list = $('#val-list');
  if (!list) return; // panel may be hidden
  const all = [...errors.map((e) => ({ ...e, class: 'error' })), ...warnings.map((w) => ({ ...w, class: 'warn' }))];
  $('#val-count').innerHTML = all.length
    ? `<span class="count-err">${errors.length} error${errors.length === 1 ? '' : 's'}</span>, ${warnings.length} warn`
    : `<span class="count-ok">All checks pass</span>`;
  list.innerHTML = all.length
    ? all.map((i) => `<li class="${i.class}"><span class="ic">${i.level === 'error' ? '!' : 'i'}</span>${esc(i.message)}</li>`).join('')
    : `<li class="ok empty-ok"><span class="ic">✓</span>manifest valid, id ok, entry present, sizes within limits.</li>`;
}

// ---------------------------------------------------------------------------
// Store preview card
// ---------------------------------------------------------------------------
function renderPreview() {
  const wrap = $('#preview-panel');
  const m = readManifest(state.files.get('manifest.json'), state.pluginId);
  const perms = (m.apis || []).filter((a) => PERMISSIONS.includes(a));
  wrap.innerHTML = `
    <div class="row" style="justify-content:space-between;align-items:center">
      <h4 style="font-size:15px">Store preview</h4>
      <span class="muted small">how the catalog will present it</span>
    </div>
    <div class="logo">${esc((m.name || m.id || '?').charAt(0).toUpperCase())}</div>
    <h4>${esc(m.name || m.id || 'Untitled')}</h4>
    <div class="pid">${esc(m.id || '')}</div>
    <div class="pv">version ${esc(m.version || '0.1.0')}</div>
    <div class="desc">${esc(m.short_description || 'No description yet.')}</div>
    <div class="perms">${perms.length
      ? perms.map((p) => `<span class="perm">${esc(p)}</span>`).join('')
      : '<span class="perm-none">no permissions declared</span>'}
    </div>`;
}

// ---------------------------------------------------------------------------
// File explorer actions: create / rename / delete / upload
// ---------------------------------------------------------------------------
function normalizePath(raw, base) {
  // joins a new name under an existing folder (base), sanitises
  let p = String(raw || '').trim().replace(/\\/g, '/').replace(/^\/+/, '');
  if (base && !p.startsWith(base)) p = base + '/' + p;
  return p.replace(/\/+/g, '/').replace(/\/$/, '');
}

function pathExists(path) { return state.files.has(path) || Array.from(state.files.keys()).some((k) => k.startsWith(path + '/')); }

function addFile() {
  const name = prompt('New file path (e.g. utils.py, or lib/helper.py):', '');
  const base = folderOf(state.activePath);
  let path = normalizePath(name, base);
  if (!path) return;
  if (pathExists(path)) { toast('A file or folder with that name already exists.', 'warn'); return; }
  state.files.set(path, '');
  state.dirty = true; saveDraft();
  renderTree();
  openFile(path);
}

function addFolder() {
  const name = prompt('New folder path (e.g. data)', '');
  const base = folderOf(state.activePath);
  let path = normalizePath(name, base);
  if (!path) return;
  // Represent an empty folder with a hidden .keep file so it survives submission.
  const keepPath = path + '/.keep';
  if (pathExists(keepPath)) { toast('That folder already exists.', 'warn'); return; }
  state.files.set(keepPath, '');
  state.dirty = true; saveDraft();
  renderTree();
  openFile(keepPath);
}

/* The folder containing the active file ('' if none). */
function folderOf(path) {
  if (!path) return '';
  const i = path.lastIndexOf('/');
  return i <= 0 ? '' : path.slice(0, i);
}

function deleteFile(path) {
  if (!state.files.has(path)) return;
  if (!confirm(`Delete "${path}"?\nThis is removed from the draft and will not be submitted.`)) return;
  state.files.delete(path);
  state.dirty = true; saveDraft();
  if (state.activePath === path) {
    state.activePath = null;
    closeActiveEditor();
  }
  renderTree();
  scheduleValidation();
  renderPreview();
}

function renameFile(path) {
  const name = prompt('New path (relative, e.g. lib/helper.py):', path);
  if (!name || name === path) return;
  const target = normalizePath(name, '');
  if (!target) return;
  if (state.files.has(target)) { toast('That path already exists.', 'warn'); return; }
  const content = state.files.get(path);
  state.files.delete(path);
  state.files.set(target, content);
  state.dirty = true; saveDraft();
  if (state.activePath === path) openFile(target);
  renderTree();
  scheduleValidation();
  syncManifestFromEditor();
}

function closeActiveEditor() {
  $('#editor-path').textContent = 'select a file';
  $('#editor-lang').textContent = '';
  $('#rename-btn').hidden = true;
  $('#delete-btn').hidden = true;
  $('#manifest-panel').hidden = true;
  $('#editor-empty').hidden = false;
  if (state.editor) state.editor.setModel(null);
  else if (state.fallback) state.fallback.value = '';
}

function uploadAssets(files) {
  const base = 'assets/';
  const accepted = Array.from(files || []).filter((f) => f.type.startsWith('image/'));
  if (!accepted.length) { toast('No image files selected.', 'warn'); return; }
  let pending = accepted.length;
  let added = 0;
  accepted.forEach((file) => {
    if (file.size > 256 * 1024) { toast(`Skipping "${file.name}" — over 256 KB (base64 bloat keeps it under the 512 KB file cap).`, 'warn'); pending--; if (!pending) afterUpload(added); return; }
    const reader = new FileReader();
    reader.onload = () => {
      const data = String(reader.result); // data:image/png;base64,...
      const path = base + file.name;
      state.files.set(path, data);
      added++;
      if (--pending === 0) afterUpload(added);
    };
    reader.onerror = () => { if (--pending === 0) afterUpload(added); };
    reader.readAsDataURL(file);
  });
}
function afterUpload(added) {
  if (added) {
    state.dirty = true; saveDraft(); renderTree();
    toast(`${added} asset(s) uploaded as base64. They pin into the file set and will be submitted verbatim.`, 'success');
    renderValidation();
  }
}

// ---------------------------------------------------------------------------
// Manifest form input wiring + tab switching
// ---------------------------------------------------------------------------
function wireManifestForm() {
  ['mf-id', 'mf-name', 'mf-version', 'mf-entry', 'mf-desc'].forEach((id) => {
    $(`#${id}`).addEventListener('input', () => {
      if (id === 'mf-id') { const v = $('#mf-id').value; $('#mf-id').value = v.toLowerCase(); }
      syncManifestFromForm();
    });
  });
  $$('#perm-checks input[type=checkbox]').forEach((cb) => cb.addEventListener('change', syncManifestFromForm));

  $$('.ws-tabs button').forEach((btn) => {
    btn.addEventListener('click', () => {
      $$('.ws-tabs button').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      const tab = btn.dataset.mtab;
      const show = { form: '#mform-wrap', validate: '#validation-panel', preview: '#preview-panel' }[tab];
      $('#mform-wrap').hidden = tab !== 'form';
      $('#validation-panel').hidden = tab !== 'validate';
      $('#preview-panel').hidden = tab !== 'preview';
      if (tab === 'validate') renderValidation();
      if (tab === 'preview') renderPreview();
    });
  });
}

// ---------------------------------------------------------------------------
// Submit PR
// ---------------------------------------------------------------------------
async function submitPR() {
  const { errors } = validate();
  if (errors.length) {
    // reveal the validation tab so the developer sees the list
    $('#manifest-panel').hidden = false;
    const btn = $$('.ws-tabs button').find((b) => b.dataset.mtab === 'validate');
    if (btn) {
      $$('.ws-tabs button').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      $('#mform-wrap').hidden = true; $('#preview-panel').hidden = true; $('#validation-panel').hidden = false;
      renderValidation();
    }
    toast(`${errors.length} validation error(s) — fix them before submitting.`, 'error');
    return;
  }
  const m = readManifest(state.files.get('manifest.json'), state.pluginId);
  const pluginId = m.id || state.pluginId;
  if (!confirm(`Submit "${m.name || pluginId}" as a pull request on GitHub?\n\nFiles (${state.files.size}) will be committed under src/plugins/${pluginId}/ and a PR will be opened for review.`)) return;

  const btn = $('#submit-btn');
  btn.disabled = true;
  btn.textContent = 'Submitting…';

  // Build the file list. Drop empty `.keep` placeholders (they only mark a
  // folder client-side; GitHub tracks folders via their files).
  const files = Array.from(state.files.entries())
    .filter(([path]) => !path.endsWith('/.keep'))
    .map(([path, content]) => ({ path, content }));

  const body = {
    plugin_id: pluginId,
    name: m.name || pluginId,
    version: m.version || '0.1.0',
    files,
  };

  try {
    const res = await P.api.call('POST', '/plugins/submit', body);
    btn.disabled = false;
    btn.textContent = 'Submit Pull Request';
    if (res.ok && res.data) {
      showSuccess(res.data);
    } else if (res.status === 409) {
      const msg = (res.data && res.data.error) || 'A submission for this plugin is already open.';
      toast(msg, 'error', 'Duplicate submission');
    } else if (res.status === 400 || res.status === 422) {
      const msg = (res.data && res.data.error) || 'The submission was rejected by validation.';
      toast(msg, 'error', 'Validation failed');
    } else if (res.status === 401 || res.status === 403) {
      toast('Your session expired or you lack permission. Please sign in again.', 'error', 'Not authenticated');
    } else {
      toast((res.data && res.data.error) || res.error || 'Submission failed (server error).', 'error');
    }
  } catch (e) {
    btn.disabled = false;
    btn.textContent = 'Submit Pull Request';
    toast('Could not reach the server. Check your connection and try again.', 'error');
  }
}

function showSuccess(data) {
  const d = data || {};
  const url = d.pr_url || '';
  const num = d.pr_number || '';
  $('#success-overlay-wrap').innerHTML = `
    <div class="success-overlay">
      <div class="card success-card">
        <div class="big-check"><svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg></div>
        <h2>Pull request submitted</h2>
        <p class="psub">Your plugin was pushed to branch <strong class="muted">${esc(d.branch || 'plugin-submissions/' + (d.pluginId || ''))}</strong> and a PR for review is on GitHub.</p>
        ${url ? `<a class="btn btn-primary" href="${esc(url)}" target="_blank" rel="noopener">Open PR ${num ? '#&nbsp;' + esc(num) : ''}</a>` : `<a class="btn btn-primary" href="https://github.com/Samiyyan/windcros/pulls" target="_blank" rel="noopener">View open PRs</a>`}
        <div class="row2" style="margin-top:12px">
          <a class="btn btn-ghost btn-sm" href="developer.html">Back to dashboard</a>
        </div>
      </div>
    </div>`;
  $('#success-overlay-wrap').hidden = false;
  clearDraft();
}

// ---------------------------------------------------------------------------
// Auth + boot
// ---------------------------------------------------------------------------
function showGate(msg) {
  $('#app').hidden = true;
  $('#gate').hidden = false;
  if (msg) { const el = $('#gate-error'); el.textContent = msg; el.hidden = false; }
}

async function boot() {
  $('#signin-btn').addEventListener('click', () => P.auth.start());
  $('#submit-btn').addEventListener('click', submitPR);
  $('#new-file-btn').addEventListener('click', addFile);
  $('#new-dir-btn').addEventListener('click', addFolder);
  $('#upload-btn').addEventListener('click', () => $('#asset-input').click());
  $('#asset-input').addEventListener('change', (e) => { uploadAssets(e.target.files); e.target.value = ''; });
  $('#rename-btn').addEventListener('click', () => state.activePath && renameFile(state.activePath));
  $('#delete-btn').addEventListener('click', () => state.activePath && deleteFile(state.activePath));
  $('#file-tree').addEventListener('click', (e) => {
    const del = e.target.closest('[data-del]');
    if (del) { e.stopPropagation(); deleteFile(del.dataset.del); return; }
    const file = e.target.closest('.file');
    if (file) { openFile(file.dataset.path); return; }
  });
  wireManifestForm();

  const me = await P.auth.me();
  const data = me.data || {};
  if (!data.authenticated) { showGate(); return; }

  state.pluginId = parseId();
  if (!state.pluginId) {
    showGate('No plugin selected. Open this workspace from the dashboard.');
    return;
  }

  // Seed metadata from the server workspace row (best-effort — it is not
  // authoritative for content; the local draft is).
  const ws = await P.api.call('GET', `/plugins/${encodeURIComponent(state.pluginId)}`).catch(() => null);
  if (ws && ws.ok && ws.data) {
    state.workspaceFallback = { name: ws.data.name, version: ws.data.version, description: ws.data.description };
    state.name = ws.data.name || state.pluginId;
  }

  // Draft (localStorage) takes priority over a fresh seed; metadata merges.
  const draft = loadDraft();
  if (draft && draft.files.size) {
    state.files = draft.files;
    if (draft.name) state.name = draft.name;
    if (state.files.has('manifest.json')) { /* manifest will re-sync name later */ }
  } else {
    let seedName = state.name || state.pluginId;
    state.files = starterFiles(state.pluginId);
    state.name = seedName;
  }

  // Normalise: ensure manifest.json is present.
  if (!state.files.has('manifest.json')) {
    const m = readManifest('', state.pluginId);
    m.name = m.name || state.name || state.pluginId;
    state.files.set('manifest.json', JSON.stringify(m, null, 2));
  }

  $('#gate').hidden = true;
  $('#app').hidden = false;
  $('#initial-loading').hidden = true;
  $('#ws-body').hidden = false;
  $('#ws-id').textContent = state.pluginId;
  syncNameFromManifest();
  renderTree();

  // open a sensible default file, then bring up the editor
  state.activePath = state.files.has('main.py') ? 'main.py' : (state.files.has('manifest.json') ? 'manifest.json' : Array.from(state.files.keys())[0]);
  initEditor();
}

boot();
