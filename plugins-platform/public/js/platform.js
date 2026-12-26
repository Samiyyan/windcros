'use strict';
/* Windcros Plugin Platform — shared browser client (GitHub-first).
 *
 * Authentication is GitHub OAuth handled server-side. Sessions are HTTP-only
 * cookies (SameSite=Lax, HttpOnly) — the browser NEVER holds a GitHub token or
 * an admin password. All API calls are same-origin and carry the session cookie
 * automatically (credentials: 'include').
 *
 * Exposes `window.WCPlatform` with:
 *   auth.start()      -> redirect to /api/auth/github/start
 *   auth.me()         -> { authenticated, github, profile } | { authenticated:false }
 *   auth.signOut()    -> clears the session
 *   api.call(method, route, body) -> { ok, status, data, error }
 *
 * No email OTP, no password, no client secret anywhere.
 */
window.WCPlatform = (() => {
  function toast(message, type = 'info', title = '') {
    let wrap = document.getElementById('toast-wrap');
    if (!wrap) { wrap = document.createElement('div'); wrap.id = 'toast-wrap'; document.body.appendChild(wrap); }
    const el = document.createElement('div');
    el.className = `toast toast-${type}`;
    el.innerHTML = `${title ? `<strong>${escapeHtml(title)}</strong>` : ''}<div>${escapeHtml(message)}</div>`;
    wrap.appendChild(el);
    setTimeout(() => el.remove(), 4200);
    return el;
  }
  function escapeHtml(s) {
    return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  const auth = {
    start(extra = '') {
      window.location.href = '/api/auth/github/start' + (extra ? '?' + extra : '');
    },
    async me() {
      try {
        const r = await fetch('/api/auth/github/me', { credentials: 'include' });
        const data = await r.json();
        return { ok: r.ok, status: r.status, data };
      } catch {
        return { ok: false, status: 500, data: null };
      }
    },
    async signOut() {
      await fetch('/api/auth/github/logout', { method: 'POST', credentials: 'include' });
    },
  };

  const api = {
    base: '/api',
    async call(method, route, body) {
      const r = await fetch(`${api.base}${route}`, {
        method,
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
      });
      const text = await r.text();
      let data = null;
      try { data = JSON.parse(text); } catch { data = text || null; }
      return { ok: r.ok, status: r.status, data, error: data && data.error };
    },
  };

  return { auth, api, toast, escapeHtml };
})();