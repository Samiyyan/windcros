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

  const updateStorageKey = 'windcros.update_check.v1';
  const notifiedVersionKey = 'windcros.update_notified.v1';
  const updateCheckInterval = 6 * 60 * 60 * 1000;
  const releasesUrl = 'https://github.com/Samiyyan/windcros/releases';
  let pendingUpdateCheck = null;
  // The latest status worked out here from the real installed version.
  let latestStatus = null;
  // True only while refreshHomepageUpdateCard() presses the card's button.
  let redrawingCard = false;

  function readUpdateCache() {
    try {
      return JSON.parse(localStorage.getItem(updateStorageKey) || 'null');
    } catch (error) {
      console.error('Unable to read the cached update status.', error);
      return null;
    }
  }

  function isNewerVersion(latest, current) {
    const parse = (version) => {
      const match = /^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$/.exec(String(version));
      return match && {
        parts: match.slice(1, 4).map(Number),
        prerelease: match[4] || '',
      };
    };
    const next = parse(latest);
    const installed = parse(current);
    if (!next || !installed) return false;

    for (let index = 0; index < next.parts.length; index += 1) {
      if (next.parts[index] !== installed.parts[index]) return next.parts[index] > installed.parts[index];
    }
    return Boolean(installed.prerelease) && !next.prerelease;
  }

  function trustedReleaseUrl(value) {
    try {
      const url = new URL(value);
      return url.protocol === 'https:' && url.hostname === 'github.com'
        ? url.href
        : releasesUrl;
    } catch {
      return releasesUrl;
    }
  }

  function showUpdatePopup(update) {
    if (!update.hasUpdate || !update.latestVersion) return;
    try {
      if (localStorage.getItem(notifiedVersionKey) === update.latestVersion) return;
      localStorage.setItem(notifiedVersionKey, update.latestVersion);
    } catch (error) {
      console.error('Unable to save the update notification state.', error);
    }

    document.getElementById('wc-update-toast')?.remove();
    const toast = document.createElement('section');
    toast.id = 'wc-update-toast';
    toast.setAttribute('role', 'status');
    toast.setAttribute('aria-live', 'polite');

    const copy = document.createElement('div');
    const title = document.createElement('strong');
    title.textContent = `Windcros update available · v${update.latestVersion}`;
    const message = document.createElement('p');
    const notes = String(update.notes || '').trim().replace(/\s+/g, ' ');
    message.textContent = notes
      ? `${notes.slice(0, 180)}${notes.length > 180 ? '…' : ''}`
      : 'A new version is ready to view and download.';
    copy.append(title, message);

    const actions = document.createElement('div');
    actions.className = 'wc-update-toast-actions';
    const link = document.createElement('a');
    link.href = trustedReleaseUrl(update.releaseUrl);
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.textContent = 'View update';
    const dismiss = document.createElement('button');
    dismiss.type = 'button';
    dismiss.setAttribute('aria-label', 'Dismiss update notification');
    dismiss.textContent = '×';
    dismiss.addEventListener('click', () => toast.remove());
    actions.append(link, dismiss);
    toast.append(copy, actions);
    document.body.appendChild(toast);
    window.setTimeout(() => toast.remove(), 15000);
  }

  function refreshHomepageUpdateCard(attempt = 0) {
    const buttons = Array.from(document.querySelectorAll('button'));
    const checkButton = buttons.find((button) => button.textContent.trim() === 'Check Updates');
    if (checkButton && !checkButton.disabled) {
      // The card requests /api/updates from inside its click handler; that request is
      // answered with latestStatus (see the fetch wrapper below) instead of a new check.
      redrawingCard = true;
      try {
        checkButton.click();
      } finally {
        redrawingCard = false;
      }
      return;
    }
    // While the card runs a check of its own, its button reads "Checking". Wait for
    // that to finish so its result cannot land after (and replace) this one.
    const busy = buttons.some((button) => button.textContent.trim() === 'Checking');
    if (busy && attempt < 40) window.setTimeout(() => refreshHomepageUpdateCard(attempt + 1), 500);
  }

  // Asks GitHub for the latest release and compares it with the installed version.
  async function requestUpdateStatus() {
    const previous = readUpdateCache();
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 10000);

    try {
      const [currentVersion, response] = await Promise.all([
        desktop.getAppVersion(),
        fetch('https://api.github.com/repos/Samiyyan/windcros/releases/latest', { signal: controller.signal }),
      ]);
      if (!response.ok) throw new Error(`Update check failed with HTTP ${response.status}.`);
      const release = await response.json();
      const latestVersion = String(release.tag_name || '').replace(/^v/i, '');
      if (!latestVersion) throw new Error('The latest release did not include a version tag.');

      const hasUpdate = isNewerVersion(latestVersion, currentVersion);
      const update = {
        currentVersion,
        latestVersion,
        hasUpdate,
        status: hasUpdate ? 'update-available' : 'up-to-date',
        releaseUrl: trustedReleaseUrl(release.html_url),
        notes: typeof release.body === 'string' ? release.body : '',
        checkedAt: Date.now(),
      };
      localStorage.setItem(updateStorageKey, JSON.stringify(update));
      latestStatus = update;
      showUpdatePopup(update);
      return update;
    } catch (error) {
      const failure = {
        ...(previous || {}),
        status: 'error',
        notes: 'Unable to reach the update service.',
      };
      try {
        localStorage.setItem(updateStorageKey, JSON.stringify(failure));
      } catch (storageError) {
        console.error('Unable to save the failed update check.', storageError);
      }
      console.warn('Unable to check for Windcros updates.', error);
      return failure;
    } finally {
      window.clearTimeout(timeout);
    }
  }

  function fetchUpdateStatus() {
    if (!pendingUpdateCheck) {
      pendingUpdateCheck = requestUpdateStatus().finally(() => { pendingUpdateCheck = null; });
    }
    return pendingUpdateCheck;
  }

  async function checkForUpdates() {
    const update = await fetchUpdateStatus();
    if (update.status !== 'error') refreshHomepageUpdateCard();
  }

  // The bundled UI answers its own /api/updates request (the homepage card and its
  // "Check Updates" button) with a version number baked in at build time, so the card
  // showed the wrong installed version. Answer it with the real one instead: a click
  // by the user runs a real check, a redraw requested here reuses the latest status.
  const bundledFetch = window.fetch;
  window.fetch = async (input, init) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input && input.url;
    if (url !== '/api/updates') return bundledFetch.call(window, input, init);
    const update = redrawingCard && latestStatus ? latestStatus : await fetchUpdateStatus();
    return new Response(JSON.stringify(update), {
      status: update.status === 'error' ? 503 : 200,
      headers: { 'content-type': 'application/json; charset=utf-8' },
    });
  };

  // Settings > About prints a version that is baked into the UI bundle as well.
  let installedVersion = '';

  function updateAboutVersion() {
    if (!installedVersion) return;
    const label = `Windcros Browser v${installedVersion}`;
    for (const element of document.querySelectorAll('.font-display.font-extrabold')) {
      if (/^Windcros Browser v\d/.test(element.textContent) && element.textContent !== label) {
        element.textContent = label;
      }
    }
  }

  new MutationObserver(updateAboutVersion).observe(document.body, { childList: true, subtree: true });
  desktop.getAppVersion().then((currentVersion) => {
    installedVersion = currentVersion;
    updateAboutVersion();
  }).catch((error) => console.error('Unable to read the installed Windcros version.', error));

  const cachedUpdate = readUpdateCache();
  if (cachedUpdate) {
    desktop.getAppVersion().then((currentVersion) => {
      const update = {
        ...cachedUpdate,
        currentVersion,
        hasUpdate: isNewerVersion(cachedUpdate.latestVersion, currentVersion),
      };
      update.status = update.hasUpdate ? 'update-available' : 'up-to-date';
      localStorage.setItem(updateStorageKey, JSON.stringify(update));
      latestStatus = update;
      showUpdatePopup(update);
      // The card already rendered the cached status; redraw it if that was for another version.
      if (cachedUpdate.currentVersion !== currentVersion) refreshHomepageUpdateCard();
    }).catch((error) => console.error('Unable to verify the cached update version.', error));
  }
  if (!cachedUpdate || Date.now() - Number(cachedUpdate.checkedAt || 0) >= updateCheckInterval) {
    checkForUpdates();
  }
  window.setInterval(checkForUpdates, updateCheckInterval);
})();
