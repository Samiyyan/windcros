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

  const desktop = window.windcrosDesktop;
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
