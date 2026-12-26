'use strict';

(() => {
  const settingsKey = 'windcros.settings.v1';
  try {
    const settings = JSON.parse(localStorage.getItem(settingsKey) || '{}');
    if (!settings.searchEngine || settings.searchEngine === 'windcros') {
      settings.searchEngine = 'google';
      localStorage.setItem(settingsKey, JSON.stringify(settings));
      window.location.reload();
      return;
    }
  } catch (error) {
    console.error('Unable to migrate the default search engine to Google.', error);
  }

  const downloads = new Map();
  const progressSelector = '[data-windcros-download-progress]';

  function updateDownloadRows() {
    const panel = document.querySelector('[role="dialog"][aria-label="Recent Downloads"]');
    const list = panel && panel.querySelector('.wc-scrollbar');
    if (!list) return;

    for (const row of list.children) {
      const details = row.children[1];
      const filename = details && details.children[0] && details.children[0].textContent.trim();
      const item = filename && downloads.get(filename);
      if (!item) continue;

      let progress = details.querySelector(progressSelector);
      if (!progress) {
        progress = document.createElement('div');
        progress.dataset.windcrosDownloadProgress = '';
        progress.innerHTML = '<div class="wc-muted text-[11px] mb-1"></div><div role="progressbar" aria-label="Download progress" aria-valuemin="0" aria-valuemax="100"><span></span></div>';
        details.appendChild(progress);
      }

      const received = Math.max(0, Number(item.receivedBytes) || 0);
      const total = Math.max(0, Number(item.sizeBytes) || 0);
      const percentage = item.state === 'completed'
        ? 100
        : total > 0
          ? Math.min(100, Math.round(received / total * 100))
          : null;
      const status = progress.firstElementChild;
      const meter = progress.querySelector('[role="progressbar"]');
      const fill = meter && meter.firstElementChild;
      const label = item.state === 'in-progress'
        ? percentage === null ? 'Downloading' : `Downloading · ${percentage}%`
        : item.state === 'completed' ? 'Completed' : item.state === 'cancelled' ? 'Cancelled' : 'Failed';

      if (status.textContent !== label) status.textContent = label;
      progress.dataset.indeterminate = String(item.state === 'in-progress' && percentage === null);
      if (meter) {
        if (percentage === null) {
          meter.removeAttribute('aria-valuenow');
        } else {
          meter.setAttribute('aria-valuenow', String(percentage));
        }
      }
      if (fill) fill.style.width = `${percentage === null ? 35 : percentage}%`;
    }
  }

  const observer = new MutationObserver(updateDownloadRows);
  observer.observe(document.body, { childList: true, subtree: true });

  // ----------------------------- Notepad area ------------------------------
  // The home page no longer dedicates a large, permanently visible panel to
  // the Notepad. The panel is collapsed by default and an "Open Notepad"
  // button (bottom-right) opens it as a floating card. All of this is done
  // from the outside (CSS selectors + a body-level button) so React never
  // has its managed DOM touched.
  const NOTEPAD_TEXTAREA = 'textarea[placeholder^="Write notes"]';
  const NOTEPAD_AREA = `div.z-10:has(> div > div.wc-glass > ${NOTEPAD_TEXTAREA})`;

  const notepadFab = document.createElement('button');
  notepadFab.id = 'wc-notepad-fab';
  notepadFab.type = 'button';
  notepadFab.hidden = true;
  notepadFab.setAttribute('aria-expanded', 'false');
  notepadFab.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg><span>Open Notepad</span>';
  notepadFab.addEventListener('click', () => {
    document.body.classList.toggle('wc-notepad-open');
    syncNotepad();
  });
  document.body.appendChild(notepadFab);

  const closeNotepad = () => {
    document.body.classList.remove('wc-notepad-open');
    syncNotepad();
  };
  // Clicking the dimmed backdrop (rendered as body::after) closes the panel.
  document.addEventListener('mousedown', (event) => {
    if (!document.body.classList.contains('wc-notepad-open')) return;
    if (event.target === document.body || event.target === document.documentElement) closeNotepad();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && document.body.classList.contains('wc-notepad-open')) closeNotepad();
  });

  function syncNotepad() {
    const open = document.body.classList.contains('wc-notepad-open');
    // The area element itself is hidden by our CSS when closed, so judge
    // visibility by its ancestors (the tab's keep-alive wrapper hides
    // inactive tabs' home pages).
    const visible = Array.from(document.querySelectorAll(NOTEPAD_AREA))
      .some((area) => {
        for (let node = area.parentElement; node && node !== document.documentElement; node = node.parentElement) {
          if (getComputedStyle(node).display === 'none') return false;
        }
        return true;
      });
    notepadFab.hidden = !visible;
    notepadFab.setAttribute('aria-expanded', String(open));
    const label = notepadFab.querySelector('span');
    if (label) label.textContent = open ? 'Close Notepad' : 'Open Notepad';
  }

  let notepadSyncQueued = false;
  const scheduleNotepadSync = () => {
    if (notepadSyncQueued) return;
    notepadSyncQueued = true;
    window.setTimeout(() => { notepadSyncQueued = false; syncNotepad(); }, 200);
  };
  new MutationObserver(scheduleNotepadSync).observe(document.body, { childList: true, subtree: true });
  syncNotepad();

  // --------------------------- Plugin Store ---------------------------
  // A "Plugins" button beside Open Notepad opens the in-app Plugin Store:
  //   - Browse published plugins from the catalog
  //   - Install (with a permission-consent confirmation)
  //   - Manage installed: enable/disable/uninstall + check for updates
  //   - Toggle between "Store" and "Installed" views
  const desktop = window.windcrosDesktop;
  const pluginApi = desktop && desktop.pluginApi;
  const pluginsFab = document.createElement('button');
  pluginsFab.id = 'wc-plugins-fab';
  pluginsFab.type = 'button';
  pluginsFab.hidden = true;
  pluginsFab.setAttribute('aria-expanded', 'false');
  pluginsFab.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M9 1v4M15 1v4M9 19v4M15 19v4M1 9h4M1 15h4M19 9h4M19 15h4"/></svg><span>Plugins</span>';
  pluginsFab.addEventListener('click', () => { document.body.classList.toggle('wc-store-open'); renderStore(); });
  document.body.appendChild(pluginsFab);

  document.addEventListener('mousedown', (event) => {
    if (!document.body.classList.contains('wc-store-open')) return;
    const panel = document.getElementById('wc-plugin-store');
    if (panel && !panel.contains(event.target) && event.target !== pluginsFab) {
      document.body.classList.remove('wc-store-open');
    }
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && document.body.classList.contains('wc-store-open')) {
      document.body.classList.remove('wc-store-open');
    }
  });

  let storeView = 'store';
  let storeCatalog = [];
  let storeInstalled = [];

  function syncPluginsFab() {
    const onHome = location.hash === '' || !location.hash.startsWith('#/');
    pluginsFab.hidden = !onHome;
  }
  window.addEventListener('hashchange', syncPluginsFab);
  setInterval(syncPluginsFab, 1500);
  syncPluginsFab();

  function storeToast(message, type = 'info') {
    const wrap = document.getElementById('wc-store-toasts') || (() => {
      const w = document.createElement('div'); w.id = 'wc-store-toasts'; document.body.appendChild(w); return w;
    })();
    const el = document.createElement('div');
    el.className = 'wc-store-toast wc-store-toast-' + type;
    el.textContent = message;
    wrap.appendChild(el);
    setTimeout(() => el.remove(), 3800);
  }

  async function renderStore() {
    if (!pluginApi) return;
    let panel = document.getElementById('wc-plugin-store');
    if (!panel) {
      panel = document.createElement('section');
      panel.id = 'wc-plugin-store';
      panel.setAttribute('role', 'dialog');
      panel.setAttribute('aria-label', 'Plugin Store');
      panel.innerHTML = `
        <header class="wc-store-head">
          <strong>Windcros Plugins</strong>
          <div class="wc-store-tabs">
            <button type="button" data-view="store" class="active">Store</button>
            <button type="button" data-view="installed">Installed</button>
          </div>
          <button type="button" class="wc-store-close" aria-label="Close">&times;</button>
        </header>
        <div class="wc-store-toolbar">
          <input type="search" class="wc-store-search" placeholder="Search plugins…" aria-label="Search plugins">
          <button type="button" class="wc-store-refresh" aria-label="Check for updates">↻ Check updates</button>
        </div>
        <div class="wc-store-body"><div class="wc-store-loading">Loading…</div></div>
      `;
      document.body.appendChild(panel);
      panel.querySelector('.wc-store-close').addEventListener('click', () => document.body.classList.remove('wc-store-open'));
      panel.querySelectorAll('.wc-store-tabs button').forEach((btn) =>
        btn.addEventListener('click', () => {
          storeView = btn.dataset.view;
          panel.querySelectorAll('.wc-store-tabs button').forEach((b) => b.classList.toggle('active', b === btn));
          paintStore();
        }));
      panel.querySelector('.wc-store-search').addEventListener('input', (e) => paintStore(e.target.value));
      panel.querySelector('.wc-store-refresh').addEventListener('click', async (ev) => {
        const btn = ev.currentTarget; btn.disabled = true;
        const updates = await pluginApi.pluginCheckUpdates().catch(() => []);
        btn.disabled = false;
        if (updates && updates.length) storeToast(`Updates available: ${updates.map((u) => u.newVersion).join(', ')}`, 'info');
        else storeToast('All plugins are up to date.', 'success');
      });
    }
    document.body.classList.add('wc-store-open');
    storeCatalog = await pluginApi.storeGetCatalog().catch(() => []);
    storeInstalled = await pluginApi.pluginListInstalled().catch(() => []);
    paintStore();
  }

  function paintStore(filter = '') {
    const panel = document.getElementById('wc-plugin-store');
    if (!panel) return;
    const body = panel.querySelector('.wc-store-body');
    const q = (filter || panel.querySelector('.wc-store-search').value || '').toLowerCase();
    if (storeView === 'store') {
      const list = storeCatalog.filter((p) => !q || (p.name || '').toLowerCase().includes(q) || (p.short_description || '').toLowerCase().includes(q));
      if (!list.length) { body.innerHTML = '<div class="wc-store-empty">No plugins published yet.</div>'; return; }
      body.innerHTML = list.map((p) => {
        const isInstalled = storeInstalled.some((i) => i.id === p.id);
        return `<article class="wc-store-card" data-id="${escapeAttr(p.id)}">
          <div class="wc-store-logo">${logoHtml(p.logo, p.name)}</div>
          <div class="wc-store-info">
            <div class="wc-store-name">${escapeHtml(p.name)} <span class="wc-store-ver">v${escapeHtml(p.version)}</span></div>
            <div class="wc-store-dev">by ${escapeHtml(p.developer || 'Windcros')}</div>
            <div class="wc-store-desc">${escapeHtml(p.short_description || '')}</div>
            <div class="wc-store-perms">${(p.apis || []).map((a) => `<span>${escapeHtml(a)}</span>`).join('')}</div>
          </div>
          <div class="wc-store-actions">
            ${isInstalled
              ? '<span class="wc-store-installed">Installed</span>'
              : `<button type="button" class="wc-store-install" data-id="${escapeAttr(p.id)}">Install</button>`}
          </div>
        </article>`;
      }).join('');
      body.querySelectorAll('.wc-store-install').forEach((btn) => btn.addEventListener('click', () => installPrompt(btn.dataset.id)));
    } else {
      storeInstalled = storeInstalled || [];
      if (!storeInstalled.length) { body.innerHTML = '<div class="wc-store-empty">No plugins installed yet.</div>'; return; }
      body.innerHTML = storeInstalled.map((i) => {
        const m = i.manifest || {};
        return `<article class="wc-store-card" data-id="${escapeAttr(i.id)}">
          <div class="wc-store-logo">${logoHtml(i.logo || m.logo, m.name || i.id)}</div>
          <div class="wc-store-info">
            <div class="wc-store-name">${escapeHtml(m.name || i.id)} <span class="wc-store-ver">v${escapeHtml(m.version || '')}</span></div>
            <div class="wc-store-dev">${escapeHtml((m.apis || []).join(', ') || 'no permissions')}</div>
            <div class="wc-store-desc">${escapeHtml(m.short_description || '')}</div>
          </div>
          <div class="wc-store-actions">
            <label class="wc-store-switch"><input type="checkbox" data-enable="${escapeAttr(i.id)}" ${i.enabled ? 'checked' : ''}><span></span></label>
            <button type="button" class="wc-store-uninstall" data-id="${escapeAttr(i.id)}">Uninstall</button>
          </div>
        </article>`;
      }).join('');
      body.querySelectorAll('.wc-store-switch input').forEach((cb) => cb.addEventListener('change', (e) => {
        pluginApi.pluginSetEnabled(cb.dataset.enable, cb.checked).then(() => storeToast(cb.checked ? 'Plugin enabled' : 'Plugin disabled'));
      }));
      body.querySelectorAll('.wc-store-uninstall').forEach((btn) => btn.addEventListener('click', async () => {
        if (!window.confirm('Uninstall this plugin?')) return;
        const r = await pluginApi.pluginUninstall(btn.dataset.id).catch(() => ({ error: 'failed' }));
        if (r && r.error && !r.ok) storeToast(r.error, 'error');
        else { storeToast('Plugin uninstalled.'); storeInstalled = await pluginApi.pluginListInstalled().catch(() => []); paintStore(); }
      }));
    }
  }

  function logoHtml(src, name) {
    if (src) return `<img src="${escapeAttr(src)}" alt="" loading="lazy">`;
    return `<span class="wc-store-logo-fallback">${escapeHtml((name || '?').charAt(0).toUpperCase())}</span>`;
  }
  function escapeHtml(s) { return String(s ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
  function escapeAttr(s) { return escapeHtml(s); }

  async function installPrompt(id) {
    const p = storeCatalog.find((c) => c.id === id);
    if (!p) return;
    const perms = (p.apis || []).join(', ') || 'none';
    if (window.confirm(`Install "${p.name}"?\n\nThis plugin requests permissions: ${perms}\nIt runs in an isolated sandbox.`)) {
      const r = await pluginApi.pluginInstall(p).catch(() => ({ error: 'Install failed.' }));
      if (r && r.error && !r.ok) storeToast(r.error, 'error');
      else {
        storeToast(`Installed ${p.name}`, 'success');
        storeInstalled = await pluginApi.pluginListInstalled().catch(() => []);
        paintStore();
      }
    }
  }

  // Listen for plugin-originated notifications and surface them as toasts.
  if (desktop && typeof desktop.onPluginNotify === 'function') {
    desktop.onPluginNotify((n) => { if (n) storeToast(`${n.plugin}: ${n.title || n.message || ''}`, 'info'); });
  }

  if (!desktop || typeof desktop.onDownloadEvent !== 'function') return;

  desktop.onDownloadEvent((item) => {
    downloads.set(item.filename, item);
    if (item.state === 'in-progress') {
      const popup = document.querySelector('[role="dialog"][aria-label="Recent Downloads"]');
      const button = document.querySelector('button[title="Downloads"]');
      if (!popup && button) button.click();
    }
    updateDownloadRows();
    window.setTimeout(updateDownloadRows, 0);
  });

  // ------------------------ background auto-update ------------------------
  // The main process checks GitHub, downloads the new installer and its
  // changes.txt, and installs silently. This side only announces the result.
  function showUpdatedToast(state) {
    document.getElementById('wc-update-toast')?.remove();
    const toast = document.createElement('section');
    toast.id = 'wc-update-toast';
    toast.setAttribute('role', 'status');
    toast.setAttribute('aria-live', 'polite');

    const copy = document.createElement('div');
    const title = document.createElement('strong');
    title.textContent = `Windcros was updated in the background${state.version ? ` · v${state.version}` : ''}`;
    const message = document.createElement('p');
    const notes = String(state.notes || '')
      .replace(/\*\*([^*]+)\*\*/g, '$1')
      .replace(/\s+/g, ' ')
      .trim();
    message.textContent = notes
      ? `${notes.slice(0, 160)}${notes.length > 160 ? '…' : ''}`
      : 'Restart Windcros to start using the new version.';
    copy.append(title, message);

    const actions = document.createElement('div');
    actions.className = 'wc-update-toast-actions';
    const dismiss = document.createElement('button');
    dismiss.type = 'button';
    dismiss.setAttribute('aria-label', 'Dismiss update notification');
    dismiss.textContent = '×';
    dismiss.addEventListener('click', () => toast.remove());
    actions.append(dismiss);
    toast.append(copy, actions);
    document.body.appendChild(toast);
  }

  if (typeof desktop.onUpdateProgress === 'function') {
    desktop.onUpdateProgress((state) => {
      if (state && state.state === 'auto-updated') showUpdatedToast(state);
    });
  }
})();
