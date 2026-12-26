'use strict';
// Windcros Plugin Platform — session management.
//
// Server-side sessions stored in HTTP-only cookies. The session payload is a
// GitHub user access token (kept server-side, never in a cookie's visible
// value). A signed session id is placed in an httpOnly cookie; the actual
// GitHub token lives in a server-side map keyed by that session id.
//
// This keeps the GitHub token out of localStorage/sessionStorage (XSS-safe):
// the browser never holds the user's GitHub access token.
const crypto = require('crypto');
const { env } = require('./shared');

// In-memory session store (fine for a single Vercel function invocation; for
// multi-instance scale, swap this for a Supabase/S3-backed store).
const sessions = new Map(); // sessionId -> { githubToken, user, createdAt, expiresAt }

// Sign to prevent cookie forgery; the payload is opaque (a random id).
function sign(value) {
  const secret = env('SESSION_SECRET');
  if (!secret) throw new Error('SESSION_SECRET is not configured.');
  return crypto.createHmac('sha256', secret).update(String(value)).digest('hex');
}

const COOKIE = 'wc_session';

// Create a session for an authenticated GitHub user; returns the cookie value.
function createSession(githubToken, ghUser) {
  const id = crypto.randomBytes(24).toString('hex');
  const ttl = Number(env('SESSION_TTL_SECONDS', 60 * 60 * 24 * 7)); // default 7 days
  sessions.set(id, {
    githubToken,
    user: ghUser,
    createdAt: Date.now(),
    expiresAt: Date.now() + ttl * 1000,
  });
  const cookie = `${id}.${sign(id)}`;
  return cookie;
}

// Read the cookie header and return the session (validated + not expired).
function getSession(cookieHeader) {
  if (!cookieHeader) return null;
  // cookieHeader looks like "wc_session=<id>.<sig>"
  const m = new RegExp('(?:^|;)\\s*' + COOKIE + '=([^;]+)').exec(cookieHeader);
  const raw = m ? m[1] : null;
  if (!raw) return null;
  const [id, sig] = String(raw).split('.');
  if (!id || !sig || sign(id) !== sig) return null; // forged cookie
  const s = sessions.get(id);
  if (!s) return null;
  if (s.expiresAt < Date.now()) { sessions.delete(id); return null; }
  s.id = id;
  return s;
}

// Destroy a session.
function destroySession(cookieHeader) {
  const m = new RegExp('(?:^|;)\\s*' + COOKIE + '=([^;]+)').exec(cookieHeader || '');
  const raw = m ? m[1] : null;
  if (raw) {
    const id = String(raw).split('.')[0];
    sessions.delete(id);
  }
}

// Clear expired sessions periodically (best-effort; map will grow slightly).
setInterval(() => {
  const now = Date.now();
  for (const [id, s] of sessions) if (s.expiresAt < now) sessions.delete(id);
}, 60 * 60 * 1000).unref();

// Build the Set-Cookie header for a session cookie.
function sessionCookieHeader(cookie, { persist = true } = {}) {
  const secure = env('NODE_ENV') === 'production';
  const maxAge = persist ? Number(env('SESSION_TTL_SECONDS', 60 * 60 * 24 * 7)) : 0;
  const parts = [`wc_session=${cookie}`, 'Path=/', 'HttpOnly'];
  if (secure) parts.push('Secure');
  if (maxAge > 0) parts.push(`Max-Age=${maxAge}`);
  parts.push('SameSite=Lax');
  return parts.join('; ');
}

// Logout cookie (expired, no max-age).
function clearCookieHeader() {
  const parts = ['wc_session=;', 'Path=/', 'HttpOnly', 'Max-Age=0', 'SameSite=Lax'];
  return parts.join('; ');
}

// CSRF protection: for state-changing requests we require the session cookie
// AND (optionally) a SameSite origin check. Since SameSite=Lax already protects
// cross-site POSTs in modern browsers, the cookie presence is the primary guard.
function requireSession(req) {
  const session = getSession(req.headers.cookie);
  if (!session) {
    const err = new Error('Not authenticated.');
    err.status = 401;
    throw err;
  }
  return session;
}

module.exports = {
  createSession, getSession, destroySession,
  sessionCookieHeader, clearCookieHeader, requireSession,
};