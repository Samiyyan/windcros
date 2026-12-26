'use strict';
// Stateless, encrypted GitHub sessions for serverless deployments. The cookie
// is HttpOnly and authenticated with AES-GCM; no function-local Map is needed
// to recover a session in another Vercel instance.
const crypto = require('crypto');
const { env } = require('./shared');

const COOKIE = 'wc_session';
const DEFAULT_TTL = 60 * 60 * 24 * 7;

function sessionKey() {
  const secret = env('SESSION_SECRET');
  if (!secret) throw new Error('SESSION_SECRET is not configured.');
  return crypto.createHash('sha256').update(`windcros-session-v1:${secret}`).digest();
}

function ttlSeconds() {
  const configured = Number(env('SESSION_TTL_SECONDS', DEFAULT_TTL));
  return Number.isFinite(configured) && configured > 0 ? configured : DEFAULT_TTL;
}

function compactUser(user) {
  return {
    id: user.id,
    login: user.login,
    name: user.name || null,
    avatar_url: user.avatar_url || null,
    email: user.email || null,
  };
}

// Encrypt the token and the small identity payload before it leaves the server.
function createSession(githubToken, ghUser) {
  const now = Date.now();
  const ttl = ttlSeconds();
  const payload = Buffer.from(JSON.stringify({
    githubToken,
    user: compactUser(ghUser),
    createdAt: now,
    expiresAt: now + ttl * 1000,
  }));
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv('aes-256-gcm', sessionKey(), iv);
  const ciphertext = Buffer.concat([cipher.update(payload), cipher.final()]);
  const tag = cipher.getAuthTag();
  return [iv, tag, ciphertext].map((part) => part.toString('base64url')).join('.');
}

function readCookie(cookieHeader) {
  const match = new RegExp(`(?:^|;)\\s*${COOKIE}=([^;]+)`).exec(cookieHeader || '');
  if (!match) return null;
  try { return decodeURIComponent(match[1]); } catch { return null; }
}

function getSession(cookieHeader) {
  const raw = readCookie(cookieHeader);
  if (!raw) return null;
  try {
    const parts = raw.split('.');
    if (parts.length !== 3) return null;
    const [iv, tag, ciphertext] = parts.map((part) => Buffer.from(part, 'base64url'));
    if (iv.length !== 12 || tag.length !== 16 || !ciphertext.length) return null;
    const decipher = crypto.createDecipheriv('aes-256-gcm', sessionKey(), iv);
    decipher.setAuthTag(tag);
    const plaintext = Buffer.concat([decipher.update(ciphertext), decipher.final()]);
    const session = JSON.parse(plaintext.toString('utf8'));
    if (!session.githubToken || !session.user || session.expiresAt <= Date.now()) return null;
    return session;
  } catch {
    return null;
  }
}

function sessionCookieHeader(cookie, { persist = true } = {}) {
  const parts = [`${COOKIE}=${cookie}`, 'Path=/', 'HttpOnly'];
  if (env('NODE_ENV') === 'production') parts.push('Secure');
  if (persist) parts.push(`Max-Age=${ttlSeconds()}`);
  parts.push('SameSite=Lax');
  return parts.join('; ');
}

function clearCookieHeader() {
  const parts = [`${COOKIE}=`, 'Path=/', 'HttpOnly', 'Max-Age=0', 'SameSite=Lax'];
  if (env('NODE_ENV') === 'production') parts.push('Secure');
  return parts.join('; ');
}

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
  createSession, getSession,
  sessionCookieHeader, clearCookieHeader, requireSession,
};
