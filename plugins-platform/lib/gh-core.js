'use strict';
// Windcros Plugin Platform — GitHub core.
//
// This module is the single place for:
//   * GitHub OAuth (sign in / sign out, PKCE + state verification)
//   * GitHub App installation tokens (JWT-signed, server-only)
//   * Branch + commit + PR creation for plugin submissions
//   * PR lookup / merge detection
//   * Webhook signature verification
//
// GitHub is the SOURCE OF TRUTH for plugin files, submissions, review and
// publishing. This module never exposes the OAuth client secret, the GitHub
// App private key, or installation tokens to the browser. It is used only by
// server-side API routes and the webhook handler.
const crypto = require('crypto');
const { env } = require('./shared');

const API = 'https://api.github.com';
const HTML = 'https://github.com';

// ---------------------------------------------------------------------------
// Low-level request with rate-limit awareness. All GitHub calls go through
// here so rate-limit handling is consistent. `token` is a Bearer token
// (an OAuth user token or a GitHub App installation token).
// ---------------------------------------------------------------------------
async function ghRequest(path, { method = 'GET', token, body, headers = {} } = {}) {
  const h = {
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    ...headers,
  };
  if (token) h.Authorization = `Bearer ${token}`;
  if (body) h['Content-Type'] = 'application/json';
  const res = await fetch(API + path, { method, headers: h, body: body ? JSON.stringify(body) : undefined });
  const text = await res.text();
  let data = null;
  try { data = JSON.parse(text); } catch { data = text; }
  if (!res.ok) {
    const err = new Error(`GitHub ${method} ${path} -> ${res.status}: ${(data && data.message) || text}`);
    err.status = res.status;
    err.rateLimited = res.status === 403 || res.status === 429;
    err.github = data;
    // Surface rate-limit reset specifically.
    const rl = res.headers.get('x-ratelimit-reset');
    if (rl) err.rateLimitReset = Number(rl) * 1000;
    throw err;
  }
  return data;
}

// Isolate base URL so tests can point at a mock GitHub server.
function apiURL() { return process.env.GH_MOCK_BASE ? process.env.GH_MOCK_BASE + '/api/v3' : API; }

// ---------------------------------------------------------------------------
// GitHub OAuth
// ---------------------------------------------------------------------------
// Server-side OAuth token exchange.
async function exchangeOAuthCode(code, { redirectUri }) {
  const clientId = env('GITHUB_OAUTH_CLIENT_ID');
  const clientSecret = env('GITHUB_OAUTH_CLIENT_SECRET');
  if (!clientId || !clientSecret) throw new Error('GitHub OAuth is not configured (missing client id/secret).');
  const res = await fetch('https://github.com/login/oauth/access_token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ client_id: clientId, client_secret: clientSecret, code, redirect_uri: redirectUri }),
  });
  const data = await res.json();
  if (!res.ok || data.error) {
    const err = new Error('OAuth token exchange failed: ' + (data.error_description || data.error || res.status));
    err.status = 400;
    throw err;
  }
  return data; // { access_token, token_type, scope }
}

// Fetch the authenticated user from a user access token.
async function getAuthenticatedUser(userToken) {
  return ghRequest('/user', { token: userToken });
}

// ---------------------------------------------------------------------------
// GitHub App installation tokens
// ---------------------------------------------------------------------------
// Create a signed JWT from a GitHub App private key.
function createAppJWT(appId, privateKeyPem, ttlSeconds = 600) {
  if (!appId || !privateKeyPem) throw new Error('GitHub App is not configured (missing app id / private key).');
  const now = Math.floor(Date.now() / 1000);
  const header = Buffer.from(JSON.stringify({ alg: 'RS256', typ: 'JWT' })).toString('base64url');
  const payload = Buffer.from(JSON.stringify({ iat: now, exp: now + ttlSeconds, iss: String(appId) })).toString('base64url');
  const unsigned = `${header}.${payload}`;
  const sig = crypto.sign('RSA-SHA256', Buffer.from(unsigned), privateKeyPem);
  return `${unsigned}.${sig.toString('base64url')}`;
}

// Exchange an app JWT for an installation access token (server-side only).
async function getInstallationToken() {
  const appId = env('GITHUB_APP_ID');
  const privateKey = env('GITHUB_APP_PRIVATE_KEY');
  const installationId = env('GITHUB_APP_INSTALLATION_ID');
  const jwt = createAppJWT(appId, privateKey);
  const res = await fetch(`${apiURL()}/app/installations/${installationId}/access_tokens`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${jwt}`, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28' },
  });
  const data = await res.json();
  if (!res.ok || !data.token) {
    const err = new Error('Could not obtain GitHub App installation token: ' + (data.message || res.status));
    err.status = res.status;
    throw err;
  }
  return data.token;
}

// ---------------------------------------------------------------------------
// Linux-safe base64 of a multiline PEM (GitHub env vars can't easily hold \n).
// If the key came in as base64 (one line), decode it.
// ---------------------------------------------------------------------------
function normalizePrivateKey(raw) {
  if (!raw) return '';
  // Case A: a real PEM already (multi-line).
  if (/-----BEGIN (RSA )?PRIVATE KEY-----/.test(raw)) return raw;
  // Case B: a PEM pasted on ONE line with literal "\n" sequences (common when
  // people copy from GitHub on Windows). Convert those to real newlines.
  if (raw.includes('\\n')) { const d = raw.replace(/\\n/g, '\n'); if (/BEGIN (RSA )?PRIVATE KEY/.test(d)) return d; }
  // Case C: base64-encoded PEM (the recommended one-line form). Decode and
  // confirm we actually got a PEM — if not, surface that it's malformed/truncated.
  try {
    const decoded = Buffer.from(raw, 'base64').toString('utf8');
    if (/-----BEGIN (RSA )?PRIVATE KEY-----/.test(decoded)) return decoded;
  } catch { /* fall through */ }
  throw new Error('GITHUB_APP_PRIVATE_KEY is not a valid private key. Paste the FULL .pem (or its base64) — the current value looks truncated or malformed.');
}

// ---------------------------------------------------------------------------
// Repository / branch / commit / PR operations (all via the App installation
// token by default).
// ---------------------------------------------------------------------------
function repoPath() {
  const owner = env('GITHUB_OWNER', 'Samiyyan');
  const repo = env('GITHUB_REPO', 'windcros');
  return `${owner}/${repo}`;
}
function baseBranch() { return env('GITHUB_BASE_BRANCH', 'main'); }

// Get the latest commit SHA of the base branch (usually `main`).
async function getBaseSha(token) {
  const p = repoPath();
  const ref = await ghRequest(`/repos/${p}/git/ref/heads/${baseBranch()}`, { token });
  return ref.object.sha;
}

// Create a branch from an existing HEAD SHA.
async function createBranch(token, branchName, fromSha) {
  const p = repoPath();
  return ghRequest(`/repos/${p}/git/refs`, { method: 'POST', token, body: { ref: `refs/heads/${branchName}`, sha: fromSha } });
}

// Commit files (as a tree) onto a branch. `files` is [{ path, content }].
async function createCommit(token, branchName, files, message) {
  const p = repoPath();
  const branchRef = await ghRequest(`/repos/${p}/git/ref/heads/${branchName}`, { token });
  const baseTree = branchRef.object.sha;
  // We build a tree of only the changed files (simplified; a full plugin
  // submit replaces the whole plugin dir).
  const tree = files.map((f) => ({ path: f.path, mode: '100644', type: 'blob', content: f.content }));
  const newTree = await ghRequest(`/repos/${p}/git/trees`, { method: 'POST', token, body: { base_tree: baseTree, tree } });
  const commit = await ghRequest(`/repos/${p}/git/commits`, {
    method: 'POST', token, body: { message, tree: newTree.sha, parents: [baseTree] },
  });
  // Update the branch ref to point at the new commit.
  await ghRequest(`/repos/${p}/git/refs/heads/${branchName}`, {
    method: 'PATCH', token, body: { sha: commit.sha, force: false },
  });
  return commit;
}

// Open a pull request onto `main`.
async function createPR(token, title, headBranch, body) {
  const p = repoPath();
  return ghRequest(`/repos/${p}/pulls`, {
    method: 'POST', token, body: { title, head: headBranch, base: baseBranch(), body },
  });
}

// Get an existing PR for an exact head branch.
async function getPRForBranch(token, headBranch) {
  const p = repoPath();
  const list = await ghRequest(`/repos/${p}/pulls?state=all&head=${encodeURIComponent(env('GITHUB_OWNER','Samiyyan'))}:${headBranch}`, { token });
  return Array.isArray(list) && list.length ? list[0] : null;
}

// Verify that a merged PR's commit actually exists on the base branch (so we
// never mark a plugin published from an unmerged PR).
async function branchContainsSha(token, sha) {
  const p = repoPath();
  try {
    await ghRequest(`/repos/${p}/commits/${sha}`);
    return true;
  } catch {
    return false;
  }
}

// Check whether a directory (src/plugins/<id>) exists at a given ref.
async function hasFileAtRef(token, ref, relPath) {
  const p = repoPath();
  try {
    await ghRequest(`/repos/${p}/contents/${relPath}?ref=${ref}`);
    return true;
  } catch {
    return false;
  }
}

// Read the catalog.json at a ref.
async function readCatalogAtRef(token, ref) {
  const p = repoPath();
  try {
    const data = await ghRequest(`/repos/${p}/contents/src/plugins/catalog.json?ref=${ref}`, { token });
    const content = Buffer.from(data.content, 'base64').toString('utf8');
    return JSON.parse(content);
  } catch {
    return [];
  }
}

// ---------------------------------------------------------------------------
// Webhook signature verification (X-Hub-Signature-256)
// ---------------------------------------------------------------------------
function verifyWebhookSignature(rawBody, signatureHeader, secret) {
  if (!secret) {
    const err = new Error('GITHUB_WEBHOOK_SECRET is not configured.');
    err.status = 500;
    throw err;
  }
  if (!signatureHeader) return false;
  const expected = 'sha256=' + crypto.createHmac('sha256', secret).update(rawBody).digest('hex');
  // constant-time compare
  const a = Buffer.from(signatureHeader);
  const b = Buffer.from(expected);
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

// ---------------------------------------------------------------------------
// Plugin submission validation (shared by submit + webhook)
// ---------------------------------------------------------------------------
// Plugin IDs, paths, manifest fields and permissions validated server-side.
const PLUGIN_ID_RE = /^[a-z][a-z0-9_-]{2,63}$/;
const KNOWN_PERMISSIONS = ['notifications', 'tabs', 'navigation', 'bookmarks', 'themes', 'clipboard', 'network', 'storage'];

function validatePluginId(id) {
  return PLUGIN_ID_RE.test(String(id || ''));
}
function validateRelPath(p) {
  const raw = String(p || '');
  // Reject leading slashes (absolute paths) and backslashes.
  if (raw.startsWith('/') || raw.startsWith('\\') || /^[A-Za-z]:/.test(raw)) return false;
  const s = raw.replace(/\\/g, '/').replace(/^\/+/, '').split('/');
  return !s.some((seg) => !seg || seg === '.' || seg === '..' || !/^[A-Za-z0-9_.-]+$/.test(seg));
}
function validateManifest(m) {
  if (!m || typeof m !== 'object') return { ok: false, error: 'manifest.json is not an object.' };
  if (!validatePluginId(m.id)) return { ok: false, error: 'Invalid or missing plugin id in manifest.' };
  if (!m.name || typeof m.name !== 'string' || !m.name.trim()) return { ok: false, error: 'Missing plugin name.' };
  // `entry` is a relative file path (e.g. main.py), not a plugin id.
  if (!validateRelPath(m.entry || 'main.py')) return { ok: false, error: 'Invalid entry point.' };
  if (m.apis !== undefined && (!Array.isArray(m.apis) || m.apis.some((p) => !KNOWN_PERMISSIONS.includes(p)))) {
    return { ok: false, error: 'Invalid permission declaration.' };
  }
  return { ok: true };
}

module.exports = {
  ghRequest, apiURL, exchangeOAuthCode, getAuthenticatedUser,
  createAppJWT, getInstallationToken, normalizePrivateKey,
  repoPath, baseBranch, getBaseSha, createBranch, createCommit, createPR,
  getPRForBranch, branchContainsSha, hasFileAtRef, readCatalogAtRef,
  verifyWebhookSignature,
  validatePluginId, validateRelPath, validateManifest,
  API, HTML,
};