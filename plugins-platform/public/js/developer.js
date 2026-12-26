'use strict';
/* Windcros Developer Platform — developer portal controller. */
const P = window.WCPlatform;
if (!P) { document.body.innerHTML = '<div style="padding:40px;color:#f87171">Platform client not loaded.</div>'; throw new Error('no platform'); }

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));
const esc = P.escapeHtml;

const state = {
  user: null,
  plugin: null,       // currently open plugin workspace
  files: {},          // path -> content
  fileName: 'plugin.py',
  saveTimer: null,
};

// ------------------------------ helpers -------------------------------
function toast(m, t = 'info') { P.toast(m, t); }

function showView(name) {
  ['overview', 'plugins', 'docs', 'workspace'].forEach((v) => { const el = $('#view-' + v); if (el) el.hidden = v !== name; });
  $$('#nav-tabs a').forEach((a) => a.classList.toggle('active', a.dataset.view === name));
}

function statusPill(status) {
  const map = { draft: 'pill-draft', submitted: 'pill-submitted', under_review: 'pill-under_review', changes_requested: 'pill-changes_requested', approved: 'pill-approved', rejected: 'pill-rejected', published: 'pill-published' };
  return `<span class="pill ${map[status] || 'pill-draft'}"><span class="sd"></span>${esc(status).replace(/_/g, ' ')}</span>`;
}

function pluginCard(p) {
  const logo = p.logo_url
    ? `<img src="${esc(p.logo_url)}" alt="">`
    : `<span class="ph">${esc((p.name || p.plugin_id || '?').charAt(0).toUpperCase())}</span>`;
  const openWs = p.status === 'published'
    ? `<a class="btn btn-ghost btn-sm" href="#view-plugins" data-open-ws="${esc(p.id)}">View</a>`
    : `<a class="btn btn-ghost btn-sm" href="#view-workspace" data-open-ws="${esc(p.id)}">Open workspace</a>`;
  return `<div class="plugin-row">
    <div class="logo-box">${logo}</div>
    <div class="grow">
      <div class="row between">
        <strong>${esc(p.name || p.plugin_id)}</strong>
        ${statusPill(p.status)}
      </div>
      <div class="small muted">${esc(p.plugin_id)} · v${esc(p.version || '0.1.0')}${p.short_description ? ' · ' + esc(p.short_description) : ''}</div>
    </div>
    ${openWs}
  </div>`;
}

// ------------------------------ auth -------------------------------
async function loadPlugins() {
  const token = P.auth.getToken();
  const { data } = await P.sb('plugins').select('*').order('updated_at', { ascending: false }).run(token).catch(() => ({ data: null }));
  return Array.isArray(data) ? data : [];
}

async function refreshDashboard() {
  const plugins = await loadPlugins();
  const counts = { total: plugins.length, draft: 0, submitted: 0, published: 0 };
  plugins.forEach((p) => { if (['submitted','under_review'].includes(p.status)) counts.submitted++; else counts[p.status] = (counts[p.status] || 0) + 1; });
  $('#stat-total').textContent = counts.total;
  $('#stat-drafts').textContent = counts.draft;
  $('#stat-submitted').textContent = counts.submitted;
  $('#stat-published').textContent = counts.published;
  $('#plugins-count').textContent = `${plugins.length} total`;
  const recent = plugins.slice(0, 5);
  $('#recent-list').innerHTML = recent.map(pluginCard).join('');
  $('#recent-empty').hidden = recent.length > 0;
  $('#plugins-list').innerHTML = plugins.map(pluginCard).join('');
  $('#plugins-empty').hidden = plugins.length > 0;
  state.plugins = plugins;
}

async function loadNotifications() {
  const token = P.auth.getToken();
  const { data } = await P.sb('notifications').select('*').order('created_at', { ascending: false }).run(token).catch(() => ({ data: null }));
  const list = $('#notif-list');
  if (!Array.isArray(data) || !data.length) { list.innerHTML = `<div class="empty">No notifications</div>`; return; }
  list.innerHTML = data.map((n) => `<div class="plugin-row"><div class="grow">${esc(n.title)}</div><span class="muted small">${new Date(n.created_at).toLocaleString()}</span></div>`).join('');
}

// ------------------------------ workspace -------------------------------
async function openWorkspace(pluginId) {
  const plugins = await loadPlugins();
  const plugin = plugins.find((p) => p.id === pluginId);
  if (!plugin) { toast('Plugin not found', 'error'); return; }
  state.plugin = plugin;
  $('#ws-title').textContent = plugin.name || plugin.plugin_id;
  $('#ws-id').textContent = plugin.plugin_id;
  $('#ws-status').outerHTML = statusPill(plugin.status);
  showView('workspace');

  // load files (plugin_files)
  const token = P.auth.getToken();
  const { data: files } = await P.sb('plugin_files').select('*').eq('plugin_id', plugin.id).list(token).catch(() => ({ data: [] }));
  state.files = {};
  (files || []).forEach((f) => { state.files[f.path] = f.content; });
  if (!state.files['plugin.py']) {
    // seed from starter (best-effort offline fallback)
    const starter = await fetch('assets/starter/plugin.py').then((r) => (r.ok ? r.text() : '')).catch(() => '');
    state.files['plugin.py'] = starter || '# import windcros\n\n';
  }
  renderFileTree();
  openFile('plugin.py');
  renderMeta();
  renderHistory();
}

function renderFileTree() {
  const paths = Object.keys(state.files).sort();
  $('#ws-files').innerHTML = paths.map((p) =>
    `<div class="ft-item ${p === state.fileName ? 'active' : ''}" data-file="${esc(p)}">
       <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 3h18v18H3z"/></svg>${esc(p)}
     </div>`).join('') || '<div class="ft-item muted">no files</div>';
}

function openFile(path) {
  state.fileName = path;
  $('#ws-filename').textContent = path;
  $('#ws-code').value = state.files[path] || '';
  renderLines();
  renderFileTree();
}

function renderLines() {
  const n = (state.files[state.fileName] || '').split('\n').length;
  $('#lines').innerHTML = Array.from({ length: Math.max(n, 1) }, (_, i) => i + 1).join('\n');
  $('#ws-code').style.height = (Math.max(n, 1) * 1.5) + 'em';
  $('#ws-saved').textContent = '';
}

function renderMeta() {
  const p = state.plugin;
  $('#ws-meta').innerHTML = `
    <div class="badge-h">Metadata</div>
    <div class="card">
      <div class="grid-2">
        <div class="field"><label>Name</label><input class="input" id="meta-name" value="${esc(p.name || '')}"></div>
        <div class="field"><label>Version</label><input class="input" id="meta-version" value="${esc(p.version || '0.1.0')}"></div>
        <div class="field"><label>Short description</label><input class="input" id="meta-short" value="${esc(p.short_description || '')}" placeholder="One line"></div>
        <div class="field"><label>Full description</label><textarea class="textarea" id="meta-full">${esc(p.full_description || '')}</textarea></div>
      </div>
      <div class="badge-h">Features (comma-separated)</div>
      <input class="input" id="meta-features" value="${esc((p.features || []).join(', '))}">
      <div class="badge-h">Required permissions</div>
      <div id="meta-perms"></div>
      <div class="badge-h">Logo</div>
      <div class="row">
        <div class="logo-box" id="meta-logo-preview">${p.logo_url ? `<img src="${esc(p.logo_url)}">` : '<span class="ph">?'}</div>
        <input type="file" id="meta-logo" accept="image/*">
      </div>
    </div>`;
  const known = ['notifications', 'tabs', 'navigation', 'bookmarks', 'themes', 'clipboard', 'network', 'storage'];
  const current = p.permissions || [];
  $('#meta-perms').innerHTML = known.map((k) =>
    `<label class="perm-chip"><input type="checkbox" value="${k}" ${current.includes(k) ? 'checked' : ''}> ${k}</label>`).join('');
  $('#meta-logo').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => { $('#meta-logo-preview').innerHTML = `<img src="${reader.result}">`; state.logoData = reader.result; };
    reader.readAsDataURL(file);
  });
}

async function renderHistory() {
  const p = state.plugin;
  const box = $('#ws-history');
  box.innerHTML = `<div class="badge-h">Submission & review history</div>`;
  const token = P.auth.getToken();
  const { data: subs } = await P.sb('submissions').select('*').eq('plugin_id', p.id).order('created_at', { ascending: false }).run(token).catch(() => ({ data: [] }));
  if (!Array.isArray(subs) || !subs.length) { box.innerHTML += `<div class="empty">No submissions yet.</div>`; return; }
  box.innerHTML += subs.map((sub) => `
    <div class="review-row">
      <div class="row between"><strong>${statusPill(sub.status)}</strong><span class="muted small">${new Date(sub.submitted_at || sub.created_at).toLocaleString()}</span></div>
      <div class="small muted">${esc(sub.change_summary || 'No summary')}</div>
    </div>`).join('') +
    `<div class="badge-h">Reviews</div>`;
  const { data: reviews } = await P.sb('reviews').select('*').eq('plugin_id', p.id).order('created_at', { ascending: false }).run(token).catch(() => ({ data: [] }));
  if (Array.isArray(reviews) && reviews.length) {
    box.innerHTML += reviews.map((rw) => `
      <div class="review-row">
        <div class="row between"><strong>${statusPill(rw.action)}</strong><span class="muted small">${new Date(rw.created_at).toLocaleString()}</span></div>
        <div class="small muted">${esc(rw.note || '—')}</div>
      </div>`).join('');
  }
}

// ------------------------------ submission -------------------------------
async function submitForReview() {
  const p = state.plugin;
  const files = Object.entries(state.files).map(([path, content]) => ({ path, content }));
  const perms = Array.from(document.querySelectorAll('#meta-perms input:checked')).map((i) => i.value);
  const metadata = {
    name: $('#meta-name').value,
    version: $('#meta-version').value,
    short_description: $('#meta-short').value,
    full_description: $('#meta-full').value,
    features: $('#meta-features').value.split(',').map((s) => s.trim()).filter(Boolean),
    permissions: perms,
  };
  const body = { plugin_id: p.id, files, permissions: perms, metadata };
  const res = await P.api.call('POST', '/submit', body);
  if (res.ok) { toast('Submitted for review. It moved to "submitted".', 'success'); await openWorkspace(p.id); }
  else toast((res.error && res.error.error) || 'Submission failed', 'error');
}

// ------------------------------ init / listeners -------------------------------
async function init() {
  // Surface a clear message when the app is served somewhere that has no
  // /api/config (e.g. a plain static server / Live Server). Without config the
  // Supabase URL/anon key never load and email OTP can't work.
  const cfg = P.getConfig();
  if (!cfg.url) {
    await P.refreshConfig();
    if (!P.getConfig().url) {
      showLogin();
      const err = $('#login-error');
      err.textContent = 'No backend config reached (/api/config failed). Serve this app via the local runner: `npm run admin` then open /developer, or deploy to Vercel.';
      err.hidden = false;
    }
  }
  $('#login-send').addEventListener('click', async () => {
    const email = $('#login-email').value.trim();
    if (!/^\S+@\S+$/.test(email)) { toast('Enter a valid email', 'warn'); return; }
    const r = await P.auth.signInWithOtp({ email });
    if (r.error) { showLoginError(r.error); return; }
    state.email = email;
    $('#login-form').hidden = true; $('#verify-form').hidden = false; $('#login-error').hidden = true;
    toast('Code sent — check your inbox', 'info', 'Check your email');
  });
  $('#login-verify').addEventListener('click', async () => {
    const code = $('#login-code').value.trim();
    const r = await P.auth.verifyOtp({ email: state.email, token: code });
    if (!r.ok) { showLoginError(r.data && r.data.msg || r.error || 'Invalid code'); return; }
    await enter();
  });
  $('#login-back').addEventListener('click', (e) => { e.preventDefault(); $('#login-form').hidden = false; $('#verify-form').hidden = true; });
  $('#sign-out').addEventListener('click', async () => { await P.auth.signOut(); location.reload(); });

  $('#new-plugin-btn').addEventListener('click', async () => {
    const name = $('#new-plugin-name').value.trim();
    if (!name) { toast('Enter a plugin name first', 'warn'); return; }
    const id = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'plugin';
    const res = await P.api.call('POST', '/plugins', { plugin_id: id.slice(0, 60), name });
    if (res.ok) { toast('Plugin created', 'success'); $('#new-plugin-name').value = ''; await refreshDashboard(); await openWorkspace(res.data.id); }
    else toast((res.error && res.error.error) || 'Could not create', 'error');
  });

  document.addEventListener('click', (e) => {
    const open = e.target.closest('[data-open-ws]');
    if (open) { openWorkspace(open.dataset.openWs); return; }
  });
  $$('#nav-tabs a').forEach((a) => a.addEventListener('click', () => showView(a.dataset.view)));

  $('#ws-back').addEventListener('click', () => { saveNow(); showView('plugins'); });
  $('#ws-save').addEventListener('click', saveNow);
  $('#ws-submit').addEventListener('click', submitForReview);
  $('#ws-addfile').addEventListener('click', () => {
    const name = $('#ws-newfile').value.trim();
    if (!name) return;
    if (state.files[name] !== undefined) { toast('File already exists', 'warn'); return; }
    state.files[name] = '';
    $('#ws-newfile').value = '';
    renderFileTree(); openFile(name);
  });
  $('#ws-code').addEventListener('input', () => {
    state.files[state.fileName] = $('#ws-code').value;
    renderLines();
    $('#ws-saved').textContent = 'unsaved…';
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(saveNow, 1200);
  });
  $('#ws-files').addEventListener('click', (e) => { const item = e.target.closest('[data-file]'); if (item) openFile(item.dataset.file); });

  await enter();
}

async function enter() {
  const { data } = await P.auth.getUser().catch(() => ({ data: { user: null } }));
  if (!data || !data.user) { showLogin(); return; }
  state.user = data.user;
  $('#whoami').textContent = data.user.email || 'signed in';
  $('#login-gate').hidden = true;
  $('#app').hidden = false;
  await refreshDashboard();
  await loadNotifications();
  showView('overview');
}

function showLogin() { $('#app').hidden = true; $('#login-gate').hidden = false; }

function showLoginError(msg) {
  const el = $('#login-error');
  el.textContent = msg || 'Something went wrong.';
  el.hidden = false;
}

async function saveNow() {
  if (!state.plugin) return;
  const p = state.plugin;
  const token = P.auth.getToken();
  // persist metadata
  const permVal = () => Array.from(document.querySelectorAll('#meta-perms input:checked')).map((i) => i.value);
  try {
    await P.sb('plugin_files').delete().eq('plugin_id', p.id).run(token);
    await P.sb('plugin_files').insert(Object.entries(state.files).map(([path, content]) => ({ plugin_id: p.id, path, content }))).run(token);
    // update metadata via PATCH if fields exist
    const mname = $('#meta-name');
    if (mname) {
      await P.api.call('PATCH', `/plugins/${p.id}`, {
        name: mname.value, version: $('#meta-version').value, short_description: $('#meta-short').value,
        full_description: $('#meta-full').value,
        features: $('#meta-features').value.split(',').map((s) => s.trim()).filter(Boolean),
        permissions: permVal(),
        logo_url: state.logoData || p.logo_url,
      });
    }
    $('#ws-saved').textContent = 'saved ✓';
  } catch (err) { $('#ws-saved').textContent = 'save error'; toast('Could not save: ' + err.message, 'error'); }
}

init();