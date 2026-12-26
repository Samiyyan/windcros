'use strict';
/* Windcros Plugin Platform — shared browser client.
 * Loaded BEFORE the page's own script. Exposes global `window.WCPlatform`.
 *
 * Bundles a tiny Supabase REST client (gives us auth for anon-key + user-key
 * requests) plus helpers for our API routes. No service-role key ever appears
 * here — only the public anon key and the user's session token.
 */
window.WCPlatform = (() => {
  // Config is mutable so it can be hydrated from /api/config on Vercel (where
  // these data-* attributes may be blank) or from the data-* attributes the
  // local admin runner injects. Never holds any secret.
  const cfg = {
    url: document.documentElement.dataset.supabaseUrl || '',
    anonKey: document.documentElement.dataset.supabaseAnonKey || '',
    adminUsername: document.documentElement.dataset.adminUsername || '',
  };

  cfg.configError = null;
  // Hydrate config from the same-origin /api/config endpoint (safe, public).
  // This endpoint is served by the local runner and by Vercel. A plain static
  // server (e.g. Live Server) has no /api/config, so we surface a clear error.
  async function refreshConfig() {
    try {
      const r = await fetch('/api/config');
      if (r.ok) {
        const c = await r.json();
        if (c.supabaseUrl) cfg.url = c.supabaseUrl;
        if (c.supabaseAnonKey) cfg.anonKey = c.supabaseAnonKey;
        if (c.adminUsername) cfg.adminUsername = c.adminUsername;
        cfg.configError = null;
      } else {
        cfg.configError = `/api/config returned HTTP ${r.status}`;
      }
    } catch {
      cfg.configError = 'Could not reach /api/config on this origin. ' +
        'Serve this app via the local runner (npm run admin -> /developer) or deploy to Vercel.';
    }
  }

  const REALTIME = {
    current: () => ({ url: cfg.url, anonKey: cfg.anonKey }),
  };

  // -------- tiny REST client (supabase-js-style subset) --------
  const jsonRequest = async (method, path, { body, token } = {}) => {
    if (!cfg.url) await refreshConfig(); // ensure config before first call
    const headers = { 'Content-Type': 'application/json' };
    if (cfg.anonKey) headers.apikey = cfg.anonKey;
    if (token) headers.Authorization = `Bearer ${token}`;
    const res = await fetch(`${cfg.url}${path}`, {
      method, headers, body: body ? JSON.stringify(body) : undefined,
    });
    const text = await res.text();
    let data = null;
    try { data = JSON.parse(text); } catch { data = text; }
    return { ok: res.ok, status: res.status, data, error: res.ok ? null : (data && (data.msg || data.message)) || text };
  };

  const sbFrom = (table) => ({
    select: (cols = '*') => ({
      eq: (col, val) => ({
        single: async (token) => {
          const r = await jsonRequest('GET', `/rest/v1/${table}?select=${encodeURIComponent(cols)}&${encodeURIComponent(col)}=eq.${encodeURIComponent(val)}`, { token });
          return { data: r.ok ? (Array.isArray(r.data) ? r.data[0] : r.data) : null, error: r.error };
        },
        order: (col, { ascending = true, limit = 1000 } = {}) => ({
          run: async (token) => {
            let p = `/rest/v1/${table}?select=${encodeURIComponent(cols)}&${encodeURIComponent(col)}=eq.${encodeURIComponent(val)}&order=${encodeURIComponent(col)}.${ascending ? 'asc' : 'desc'}&limit=${limit}`;
            const r = await jsonRequest('GET', p, { token });
            return { data: r.ok ? r.data : null, error: r.error };
          },
        }),
        list: async (token) => {
          const r = await jsonRequest('GET', `/rest/v1/${table}?select=${encodeURIComponent(cols)}&${encodeURIComponent(col)}=eq.${encodeURIComponent(val)}`, { token });
          return { data: r.ok ? r.data : null, error: r.error };
        },
      }),
      order: (col, { ascending = true, limit = 1000 } = {}) => ({
        run: async (token) => {
          const r = await jsonRequest('GET', `/rest/v1/${table}?select=${encodeURIComponent(cols)}&order=${encodeURIComponent(col)}.${ascending ? 'asc' : 'desc'}&limit=${limit}`, { token });
          return { data: r.ok ? r.data : null, error: r.error };
        },
      }),
      list: async (token) => {
        const r = await jsonRequest('GET', `/rest/v1/${table}?select=${encodeURIComponent(cols)}`, { token });
        return { data: r.ok ? r.data : null, error: r.error };
      },
    }),
    insert: (rows) => ({
      select: (cols = '*') => ({
        single: async (token) => {
          const r = await jsonRequest('POST', `/rest/v1/${table}?select=${encodeURIComponent(cols)}`, { token, body: Array.isArray(rows) ? rows[0] : rows });
          return { data: r.ok ? (Array.isArray(r.data) ? r.data[0] : r.data) : null, error: r.error };
        },
      }),
      run: async (token) => {
        const r = await jsonRequest('POST', `/rest/v1/${table}?select=*`, { token, body: Array.isArray(rows) ? rows : [rows] });
        return { data: r.ok ? r.data : null, error: r.error };
      },
    }),
    update: (patch) => ({
      eq: (col, val) => ({
        single: async (token) => {
          const r = await jsonRequest('PATCH', `/rest/v1/${table}?${encodeURIComponent(col)}=eq.${encodeURIComponent(val)}`, { token, body: patch });
          return { data: r.ok ? r.data : null, error: r.error };
        },
        run: async (token) => {
          const r = await jsonRequest('PATCH', `/rest/v1/${table}?${encodeURIComponent(col)}=eq.${encodeURIComponent(val)}&select=*`, { token, body: patch });
          return { data: r.ok ? r.data : null, error: r.error };
        },
      }),
    }),
    delete: () => ({
      eq: (col, val) => ({
        run: async (token) => {
          const r = await jsonRequest('DELETE', `/rest/v1/${table}?${encodeURIComponent(col)}=eq.${encodeURIComponent(val)}`, { token });
          return { data: r.ok ? r.data : null, error: r.error };
        },
      }),
    }),
  });

  const auth = {
    signInWithOtp: async ({ email }) => {
      const r = await jsonRequest('POST', '/auth/v1/otp', { body: { email, create_user: true } });
      return { error: r.error, data: r.data };
    },
    verifyOtp: async ({ email, token }) => {
      const r = await jsonRequest('POST', '/auth/v1/verify', { body: { email, token, type: 'email' } });
      if (r.ok && r.data) {
        const access = (r.data.session && r.data.session.access_token) || r.data.access_token;
        if (access) sessionStorage.setItem('wc_platform_token', access);
      }
      return r;
    },
    // Admin sign-in by email + password. Delegated to the SERVER
    // (/api/auth/admin-login) so the password value is checked in constant time
    // against env vars and never reaches the browser's Supabase calls.
    signInWithPassword: async ({ email, password }) => {
      const token = auth.getToken();
      const r = await fetch('/api/auth/admin-login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        body: JSON.stringify({ email, password }),
      });
      const text = await r.text();
      let data = null;
      try { data = JSON.parse(text); } catch { data = null; }
      if (r.ok && data && (data.access_token || (data.session && data.session.access_token))) {
        sessionStorage.setItem('wc_platform_token', data.access_token || data.session.access_token);
      }
      return { ok: r.ok, status: r.status, data, error: data && data.error };
    },
    signOut: () => {
      // Capture the token BEFORE clearing it so the revoke call carries the
      // real session; then clear local state regardless of network success.
      const token = auth.getToken();
      sessionStorage.removeItem('wc_platform_token');
      if (token && cfg.url) {
        return fetch(`${cfg.url}/auth/v1/logout`, {
          method: 'POST',
          headers: cfg.anonKey ? { apikey: cfg.anonKey, Authorization: `Bearer ${token}` } : {},
        }).catch(() => { /* local logout already done */ });
      }
      return Promise.resolve();
    },
    getUser: async () => {
      const token = auth.getToken();
      if (!token) return { data: { user: null } };
      const r = await jsonRequest('GET', '/auth/v1/user', { token });
      // Supabase's REST /auth/v1/user returns the user claims at the TOP level
      // (email, id, role, user_metadata, ...) — not wrapped in a `user` key.
      // Normalize both shapes so callers always see { data: { user } }.
      if (!r.ok) return { data: { user: null } };
      const body = r.data;
      const user = (body && body.user) || (body && (body.id || body.email) ? body : null);
      return { data: { user } };
    },
    getToken: () => sessionStorage.getItem('wc_platform_token') || '',
  };

  // -------- our API routes (Vercel) --------
  const api = {
    base: '/api', // same-origin under Vercel serverless; configurable
    async call(method, route, body) {
      const token = auth.getToken();
      const r = await fetch(`${api.base}${route}`, {
        method,
        headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        body: body ? JSON.stringify(body) : undefined,
      });
      const text = await r.text();
      let data = null;
      try { data = JSON.parse(text); } catch { data = null; }
      return { ok: r.ok, status: r.status, data, error: data && data.error };
    },
  };

  // -------- toast helpers --------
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

  // -------- admin gate (mirrors server; real enforcement is server-side) --------
  function isAdminUsername() { return cfg.adminUsername; }

  return { url: () => cfg.url, anonKey: () => cfg.anonKey, getConfig: () => Object.assign({}, cfg), refreshConfig, REALTIME, sb: (t) => sbFrom(t), auth, api, toast, escapeHtml, isAdminUsername };
})();

// Kick off config hydration early on same-origin deployments (Vercel).
if (window.WCPlatform) window.WCPlatform.refreshConfig();