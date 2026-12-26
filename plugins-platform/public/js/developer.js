'use strict';
/* Windcros Developer Portal — GitHub-first controller.
 *
 * GitHub is the source of truth. Sessions are handled server-side by
 * WCPlatform.auth (HTTP-only cookie). No tokens in the browser, no email OTP,
 * no password, no Supabase client.
 *
 * Routes consumed:
 *   GET  /api/auth/me            identity (via WCPlatform.auth.me())
 *   GET  /api/plugins            developer's plugin workspaces + PR refs
 *   POST /api/plugins            create a draft workspace
 *   POST /api/plugins/submit     create a PR
 *   GET  /api/plugins/[id]       one workspace + its PR (best-effort)
 *   GET  /api/plugins/public     published catalog (best-effort)
 *   GET  /api/admin/overview     maintainer stats (best-effort)
 */
const P = window.WCPlatform;
if (!P) { document.body.innerHTML = '<div style="padding:40px;color:#f87171">Platform client not loaded.</div>'; throw new Error('no platform'); }

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));
const esc = P.escapeHtml;

const state = {
  user: null,          // { github, profile, isOwner }
  plugins: [],         // workspace rows from GET /api/plugins
  catalogue: null,     // GET /api/plugins/public (may be null)
  ownerOverview: null, // GET /api/admin/overview (may be null)
};

const VIEWS = ['overview', 'plugins', 'create', 'activity', 'docs'];

/* Status values the backend may emit are normalized to a pill class. */
const STATUS_PILL = {
  draft: 'pill-draft',
  pr_open: 'pill-submitted',
  open: 'pill-submitted',
  changes_requested: 'pill-changes_requested',
  under_review: 'pill-changes_requested',
  approved: 'pill-approved',
  merged: 'pill-published',
  merged_pending_catalog: 'pill-published',
  published: 'pill-published',
};
function statusPill(status) {
  const map = STATUS_PILL[status] || 'pill-draft';
  return `<span class="pill ${map}"><span class="sd"></span>${esc(status || 'draft').replace(/_/g, ' ')}</span>`;
}

/* Colored status dot used in activity items. */
const ACTIVITY_DOT = {
  created: 'var(--muted)',
  submitted: 'var(--accent)',
  pr_opened: 'var(--accent)',
  changes_requested: 'var(--amber)',
  approved: 'var(--green)',
  pr_merged: 'var(--green)',
  published: 'var(--green)',
};
// ------------------------------ helpers -------------------------------
function toast(m, t = 'info', title = '') { P.toast(m, t, title); }

function showView(name) {
  VIEWS.forEach((v) => { const el = $('#view-' + v); if (el) el.hidden = v !== name; });
  $$('#nav-tabs a').forEach((a) => a.classList.toggle('active', a.dataset.view === name));
  window.scrollTo({ top: 0 });
}

function isEmpty(v) { return v == null || v === '' || (Array.isArray(v) && v.length === 0); }

function fromWorkspace(w) {
  // Normalize a plugin_workspaces row into a card-friendly object.
  return {
    id: w.id,
    plugin_id: w.plugin_id,
    name: w.name || w.plugin_id,
    description: w.description || w.short_description || '',
    version: w.version || '0.1.0',
    status: w.status || 'draft',
    branch: w.branch || '',
    pr_number: w.pr_number || null,
    pr_url: w.pr_url || (w.pr && w.pr.pr_url) || null,
  };
}

function workspaceLink(p) {
  return `/workspace?plugin=${encodeURIComponent(p.plugin_id)}`;
}

/* Merge PR metadata on top of workspaces when the list route attaches it. */
function decorate(plugin) {
  const w = fromWorkspace(plugin);
  const pr = plugin.pr || plugin.prs || null;
  if (pr) {
    if (!w.pr_url) w.pr_url = pr.pr_url || pr.html_url || null;
    if (!w.pr_number) w.pr_number = pr.pr_number || pr.number || null;
    if (pr.branch) w.branch = pr.branch;
    // A present PR implies an open submission even if status didn't say so.
    if (pr.state === 'open' && (w.status === 'draft' || !w.status)) w.status = 'pr_open';
  }
  return w;
}

function pluginCard(p) {
  const row = decorate(p);
  const sub = []
    .concat(row.plugin_id)
    .concat('v' + row.version)
    .concat(row.description || '')
    .filter(Boolean).join(' · ');
  const prLink = row.pr_url
    ? `<a class="pill-link" href="${esc(row.pr_url)}" target="_blank" rel="noopener">
         <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/></svg>
         PR #${esc(row.pr_number || '')}</a>`
    : '';
  const openWs = `<a class="btn btn-ghost btn-sm" href="${workspaceLink(row)}">Open workspace</a>`;
  return `<div class="plugin-row">
    <div class="logo-box"><span class="ph">${esc((row.name || '?').charAt(0).toUpperCase())}</span></div>
    <div class="meta grow">
      <strong>${esc(row.name)}</strong>
      <div class="sub">${esc(sub) || '&nbsp;'}</div>
    </div>
    ${prLink}
    <span>${statusPill(row.status)}</span>
    <div class="actions">${openWs}</div>
  </div>`;
}

const SVG_ACT = `<svg width="44" height="44" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M22 6 12 16 8 12 2 18"/><path d="M16 6h6v6"/></svg>`;

// ------------------------------ data loading -------------------------------
async function loadPlugins() {
  const res = await P.api.call('GET', '/plugins');
  if (res.ok) return Array.isArray(res.data) ? res.data : [];
  if (res.status === 403 || res.status === 401) {
    // Route may be admin-only in the running backend; show a clear state.
    return [];
  }
  toast(`Could not load plugins (${res.status})`, 'error');
  return [];
}

async function loadCatalogue() {
  // Best-effort: a published catalog may exist or not.
  const res = await P.api.call('GET', '/plugins/public').catch(() => ({ ok: false }));
  if (res.ok && Array.isArray(res.data)) return res.data;
  return null;
}

async function loadOwnerOverview() {
  // Only meaningful for the repo owner; silently ignore otherwise.
  const res = await P.api.call('GET', '/admin/overview').catch(() => ({ ok: false }));
  if (res.ok && res.data && res.data.counts) { state.ownerOverview = res.data; return true; }
  return false;
}

// ------------------------------ rendering -------------------------------
function renderHeader(user) {
  const gh = (user.github || {});
  $('#avatar').src = gh.avatar_url || '';
  $('#greet-avatar').src = gh.avatar_url || '';
  $('#whoami').textContent = gh.name || gh.login || 'signed in';
  $('#greet-name').textContent = gh.name || gh.login || 'there';
  $('#greet-login').textContent = gh.login || '';
  const isOwner = Boolean(user.isOwner);
  if (isOwner) { $('#owner-tag').hidden = false; $('#owner-tag-2').hidden = false; }
}

function countByStatus(plugins) {
  const c = { draft: 0, pr_open: 0, pending: 0, merged: 0, published: 0 };
  plugins.forEach((p) => {
    const s = (p.status || 'draft');
    if (s === 'draft') c.draft++;
    else if (['pr_open', 'open', 'changes_requested', 'approved', 'under_review'].includes(s)) c.pr_open++;
    else if (s === 'merged' || s === 'merged_pending_catalog' || s === 'published') c.merged++;
    else c.pending++;
  });
  return c;
}

async function renderDashboard() {
  state.plugins = await loadPlugins();
  const list = state.plugins.map(decorate);
  const counts = countByStatus(state.plugins);

  $('#stat-drafts').textContent = counts.draft;
  $('#stat-prs').textContent = counts.pr_open;
  $('#stat-released').textContent = counts.merged;

  const recent = list.slice(0, 5);
  $('#overview-list').innerHTML = recent.map(pluginCard).join('');
  $('#overview-empty').hidden = recent.length > 0;

  $('#plugins-list').innerHTML = list.map(pluginCard).join('');
  $('#plugins-empty').hidden = list.length > 0;

  await loadCatalogue().then((c) => { state.catalogue = c; }).catch(() => { state.catalogue = null; });
  await loadOwnerOverview();
  renderMaintainer();
  renderActivity();
}

function renderMaintainer() {
  const box = $('#maintainer-box');
  // Only render for the repo owner. Source: isOwner flag if provided, else the
  // data-owner attribute on <html>, else having a successful overview.
  const isOwner = Boolean(state.user && (state.user.isOwner || ownAttrMatch()));
  const overviewUsable = Boolean(state.ownerOverview);
  const show = isOwner || overviewUsable;
  box.hidden = !show;
  if (!show) { box.innerHTML = ''; return; }

  const oc = (state.ownerOverview && state.ownerOverview.counts) || {};
  const openPrs = state.ownerOverview
    ? ((oc.pending || 0) + (oc.byStatus ? (oc.byStatus.submitted || 0) + (oc.byStatus.under_review || 0) : 0))
    : state.plugins.filter((p) => ['pr_open', 'open', 'changes_requested', 'under_review'].includes(p.status)).length;

  box.innerHTML = `
    <div class="card maintainer mt-2">
      <div class="section-head" style="margin:0 0 10px">
        <h2><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v2M12 19v2M3 12h2M19 12h2M6 6l1.5 1.5M16.5 16.5 18 18M18 6l-1.5 1.5M7.5 16.5 6 18"/><circle cx="12" cy="12" r="3.2"/></svg>Maintainer</h2>
        <a class="btn btn-ghost btn-sm" href="https://github.com/Samiyyan/windcros/pulls?q=is%3Apr%20label%3Aplugin" target="_blank" rel="noopener">Review open PRs</a>
      </div>
      <div class="stat-line">
        <div class="kv"><b>${openPrs}</b><span>open plugin PRs</span></div>
        ${oc.developers != null ? `<div class="kv"><b>${oc.developers}</b><span>developers</span></div>` : ''}
        ${oc.total != null ? `<div class="kv"><b>${oc.total}</b><span>total plugins</span></div>` : ''}
      </div>
      <p class="small muted mt-1" style="margin-bottom:0">Review and merge happen on GitHub. This panel is read-only.</p>
    </div>`;
}

function ownAttrMatch() {
  const owner = (document.documentElement.dataset.owner || '').toLowerCase();
  const login = ((state.user && state.user.github && state.user.github.login) || '').toLowerCase();
  const ghUser = (state.user && state.user.profile && state.user.profile.github_username || '').toLowerCase();
  return (owner && (owner === login || owner === ghUser));
}

function renderActivity() {
  const box = $('#activity-list');
  // Prefer a real activity route if the list provides events; otherwise show a
  // friendly state derived only from real data (never fabricated events).
  const events = collectRealActivity(state.plugins);
  if (!events.length) {
    box.innerHTML = `<div class="empty" style="padding:36px 20px">
      <div class="big" style="color:var(--accent)">${SVG_ACT}</div>
      <div>Your recent submissions will appear here.</div>
      <div class="muted small mt-1">Create a plugin and submit it to see activity.</div>
    </div>`;
    return;
  }
  box.innerHTML = events.map((e) => `
    <div class="activity-item">
      <span class="dot" style="background:${ACTIVITY_DOT[e.action] || 'var(--muted)'}"></span>
      <div class="body">
        <div class="t">${e.title}</div>
        ${e.detail ? `<div class="d">${e.detail}</div>` : ''}
      </div>
      <div class="when">${esc(e.when || '')}</div>
    </div>`).join('');
}

/* Build an activity feed strictly from data already fetched — real only. */
function collectRealActivity(plugins) {
  const items = [];
  plugins.forEach((p) => {
    const w = decorate(p);
    if (w.status === 'draft') items.push({ action: 'created', title: `Created "${w.name}"`, detail: w.plugin_id, when: '' });
    else if (w.status === 'pr_open' || w.status === 'open') items.push({ action: 'pr_opened', title: `Submitted "${w.name}"`, detail: w.pr_url ? `PR #${w.pr_number}` : w.plugin_id, when: prAge(w) });
    else if (w.status === 'changes_requested' || w.status === 'under_review') items.push({ action: 'changes_requested', title: `Changes requested on "${w.name}"`, detail: w.plugin_id, when: '' });
    else if (w.status === 'approved') items.push({ action: 'approved', title: `"${w.name}" approved`, detail: w.plugin_id, when: '' });
    else if (w.status === 'merged' || w.status === 'published') items.push({ action: 'pr_merged', title: `"${w.name}" merged`, detail: w.status === 'published' ? 'published to catalog' : 'merged', when: '' });
  });
  return items.slice(0, 12);
}

function prAge(w) {
  /* Best-effort: no authoritative timestamp for PRs in the list shape, so say nothing rather than invent. */
  return '';
}

// ------------------------------ create plugin -------------------------------
function slugify(name) {
  return (String(name || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || '').slice(0, 64);
}

async function createPlugin() {
  const name = $('#np-name').value.trim();
  if (!name) { toast('Enter a plugin name first', 'warn'); return; }
  let pluginId = $('#np-id').value.trim().toLowerCase();
  if (!pluginId) pluginId = slugify(name);
  if (!pluginId) { toast('Enter a plugin ID or a name we can turn into one', 'warn'); return; }
  const btn = $('#np-create');
  btn.disabled = true;

  const res = await P.api.call('POST', '/plugins', { plugin_id: pluginId, name, description: $('#np-desc').value.trim() });
  btn.disabled = false;
  if (res.ok) {
    toast('Workspace created', 'success', 'Plugin created');
    $('#np-name').value = '';
    $('#np-id').value = '';
    $('#np-desc').value = '';
    const data = res.data;
    const pluginId2 = (data && (data.plugin_id || data.id)) || pluginId;
    const target = `/workspace?plugin=${encodeURIComponent(pluginId2)}`;
    // Navigate into the workspace. If the workspace page isn't present on this
    // host, fall back to the plugin list.
    const r = await P.api.call('GET', `/plugins/${encodeURIComponent(pluginId2)}`).catch(() => null);
    if (r && r.ok) {
      window.location.href = target;
    } else {
      showView('plugins');
      renderDashboard();
    }
    return;
  }
  const msg = (res.data && res.data.error) || res.error || 'Could not create plugin';
  toast(msg, 'error', 'Create failed');
}

// ------------------------------ auth -------------------------------
function getAuthResult() {
  const params = new URLSearchParams(window.location.search);
  const oauth = params.get('oauth');
  if (!oauth) return null;
  // Clean the URL so a refresh doesn't re-toast.
  const url = new URL(window.location.href);
  url.searchParams.delete('oauth');
  url.searchParams.delete('error');
  window.history.replaceState({}, document.title, url.pathname + url.search + url.hash);
  return oauth;
}

async function enter() {
  const me = await P.auth.me();
  const data = me.data || {};
  if (!data.authenticated) { showGate(); return; }
  state.user = { github: data.github || {}, profile: data.profile || null, isOwner: Boolean(data.isOwner) };
  renderHeader(state.user);
  $('#gate').hidden = true;
  $('#app').hidden = false;
  showView('overview');
  await renderDashboard();
}

function showGate() {
  $('#app').hidden = true;
  $('#gate').hidden = false;
}

// ------------------------------ init -------------------------------
async function init() {
  // OAuth redirect result -> toast, then authenticate.
  const oauthResult = getAuthResult();
  if (oauthResult === 'ok') toast('Signed in with GitHub', 'success', 'Welcome');
  else if (oauthResult === 'error') toast((new URLSearchParams(window.location.search).get('error')) || 'GitHub sign-in failed.', 'error', 'Sign-in');

  $('#signin-btn').addEventListener('click', () => P.auth.start());

  $('#sign-out').addEventListener('click', async () => {
    await P.auth.signOut();
    state.plugins = [];
    window.location.href = 'developer.html';
  });

  $('#np-create').addEventListener('click', createPlugin);
  $('#np-name').addEventListener('input', (e) => { if (!$('#np-id').value) $('#np-id').value = slugify(e.target.value); });
  $('#np-id').addEventListener('input', (e) => { e.target.value = e.target.value.toLowerCase(); });

  $$('#nav-tabs a').forEach((a) => a.addEventListener('click', (e) => { e.preventDefault(); showView(a.dataset.view); }));
  // Generic delegation for any in-page link that switches a view.
  document.addEventListener('click', (e) => {
    const a = e.target.closest('[data-view]');
    if (a && a.tagName === 'A') { e.preventDefault(); showView(a.dataset.view); }
  });

  await enter();
}

init();