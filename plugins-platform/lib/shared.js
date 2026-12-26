'use strict';
// Shared server helpers for the Windcros Plugin Developer Platform.
// Used by Vercel API routes and the local admin runner.
const crypto = require('crypto');

function env(name, fallback = undefined) {
  const value = process.env[name];
  return value === undefined || value === '' ? fallback : value;
}

// Load @supabase/supabase-js lazily so files that only need helpers don't
// require it to be installed (e.g. the Electron plugin manager).
function loadSupabase() {
  let createClient = null;
  try {
    ({ createClient } = require('@supabase/supabase-js'));
  } catch (err) {
    const e = new Error('@supabase/supabase-js is not installed. Run `npm i @supabase/supabase-js` in the plugins-platform folder.');
    e.cause = err;
    throw e;
  }
  const url = env('SUPABASE_URL');
  const anonKey = env('SUPABASE_ANON_KEY');
  if (!url || !anonKey) {
    throw new Error('SUPABASE_URL and SUPABASE_ANON_KEY must be set.');
  }
  return createClient(url, anonKey);
}

function getAdminClient() {
  let createClient = null;
  try {
    ({ createClient } = require('@supabase/supabase-js'));
  } catch (err) {
    throw err;
  }
  const url = env('SUPABASE_URL');
  const serviceRoleKey = env('SUPABASE_SERVICE_ROLE_KEY');
  if (!url || !serviceRoleKey) {
    throw new Error('SUPABASE_SERVICE_ROLE_KEY must be set on the server. Never ship it to the browser.');
  }
  return createClient(url, serviceRoleKey, { auth: { persistSession: false } });
}

function adminUsername() {
  return env('ADMIN_USERNAME', '');
}

// The single admin sign-in email (password is ADMIN_USERNAME). These are the
// credentials checked by the server-side admin-login gate. Never shipped to
// the browser.
function adminCredentials() {
  return { email: env('ADMIN_EMAIL', ''), password: env('ADMIN_USERNAME', '') };
}

// Constant-time string comparison (avoid timing side channels on the gate).
function safeEqual(a, b) {
  const ba = Buffer.from(String(a || ''));
  const bb = Buffer.from(String(b || ''));
  if (ba.length !== bb.length) return false;
  return crypto.timingSafeEqual(ba, bb);
}

// ---------------------------------------------------------------------------
// Sanitizers — every developer-supplied string and path goes through these.
// ---------------------------------------------------------------------------
const PLUGIN_ID_RE = /^[a-z][a-z0-9_-]{2,63}$/; // lowercase, starts with letter, 3..64 chars

function sanitizePluginId(input) {
  const s = String(input || '').trim().toLowerCase();
  if (!PLUGIN_ID_RE.test(s)) {
    throw new Error('plugin_id must be 3-64 chars, lowercase letters, digits, underscore or hyphen, starting with a letter.');
  }
  return s;
}

// Prevent path traversal: only relative paths with safe segments.
function sanitizeRelPath(input) {
  const raw = String(input || '').replace(/\\/g, '/');
  const cleaned = raw.trim().replace(/^\/+/, '');
  const segments = cleaned.split('/');
  for (const seg of segments) {
    if (!seg || seg === '.' || seg === '..') {
      throw new Error(`Unsafe file path: "${input}"`);
    }
    // Only allow letters, digits, _, -, ., in a segment.
    if (!/^[A-Za-z0-9_.-]+$/.test(seg)) {
      throw new Error(`Unsafe file path segment: "${seg}"`);
    }
  }
  return segments.join('/');
}

const MAX_FILES = 100;
const MAX_FILE_BYTES = 512 * 1024; // 512 KB per file

function sanitizeFiles(files) {
  if (!Array.isArray(files) || files.length === 0) {
    throw new Error('At least one plugin file is required.');
  }
  if (files.length > MAX_FILES) {
    throw new Error(`Too many files (max ${MAX_FILES}).`);
  }
  const seen = new Set();
  return files.map((file) => {
    const path = sanitizeRelPath(file.path || file.name || file.filename);
    if (seen.has(path)) throw new Error(`Duplicate file path "${path}".`);
    seen.add(path);
    const content = String(file.content ?? '');
    const bytes = Buffer.byteLength(content, 'utf8');
    if (bytes > MAX_FILE_BYTES) {
      throw new Error(`File "${path}" exceeds the ${MAX_FILE_BYTES / 1024} KB limit.`);
    }
    return { path, content, size_bytes: bytes };
  });
}

// Safe permission list (the only permissions the runtime will ever honor).
const KNOWN_PERMISSIONS = ['notifications', 'tabs', 'navigation', 'bookmarks', 'themes', 'clipboard', 'network'];

function sanitizePermissions(perms) {
  if (!Array.isArray(perms)) return [];
  const seen = new Set();
  return perms
    .map((p) => String(p).trim().toLowerCase())
    .filter((p) => KNOWN_PERMISSIONS.includes(p) && !seen.has(p) && (seen.add(p), true));
}

function sanitizeManifestFields(plugin) {
  return {
    name: String(plugin.name || '').trim().slice(0, 80),
    short_description: String(plugin.short_description || '').trim().slice(0, 160),
    full_description: String(plugin.full_description || '').trim().slice(0, 4000),
    features: (Array.isArray(plugin.features) ? plugin.features : [])
      .map((f) => String(f).trim()).filter(Boolean).slice(0, 20).map((f) => f.slice(0, 80)),
    version: String(plugin.version || '0.1.0').trim().slice(0, 24),
    logo_url: String(plugin.logo_url || '').trim().slice(0, 500),
    permissions: sanitizePermissions(plugin.permissions),
  };
}

// ---------------------------------------------------------------------------
// Auth helpers for Vercel API routes
// ---------------------------------------------------------------------------
function parseBearer(req) {
  const h = req.headers.authorization || '';
  const m = /^Bearer\s+(.+)$/i.exec(h);
  return m ? m[1].trim() : null;
}

// Validate the caller's JWT against Supabase Auth and return the profile row,
// or throw. Used by Vercel routes. Admin gates to the configured username.
async function requireProfile(req, { admin = false } = {}) {
  const token = parseBearer(req);
  if (!token) {
    const err = new Error('Missing authentication.');
    err.status = 401;
    throw err;
  }
  const sb = loadSupabase();
  const { data: { user }, error: uerr } = await sb.auth.getUser(token);
  if (uerr || !user) {
    const err = new Error('Invalid session.');
    err.status = 401;
    throw err;
  }
  // Map auth user -> profile. Use the SERVICE-ROLE client for all profile
  // reads/writes so RLS can never hide or block the admin's own row (the anon
  // client's read policy can hide a fresh admin profile). Identity of the
  // caller still comes from the verified JWT.
  const adminClient = getAdminClient();
  const { data: existing } = await adminClient.from('profiles').select('*').eq('auth_user_id', user.id).maybeSingle();
  let profile = existing;
  if (!existing) {
    const username = (user.email ? user.email.split('@')[0] : 'dev') + '-' + user.id.slice(0, 5);
    const { data: inserted, error: ierr } = await adminClient.from('profiles').insert({
      auth_user_id: user.id,
      username,
      display_name: user.user_metadata?.full_name || username,
      email: user.email || '',
      avatar_url: user.user_metadata?.avatar_url || null,
    }).select('*').single();
    if (ierr) { const e = new Error('Could not create profile: ' + ierr.message); e.status = 500; throw e; }
    profile = inserted;
  }
  // Admin identity is now the admin EMAIL (ADMIN_EMAIL), not username. The
  // password (ADMIN_USERNAME) is verified on the server by admin-login.
  const expectedEmail = (adminCredentials().email || '').toLowerCase();
  const isAdmin = (profile.email ? String(profile.email).toLowerCase() === expectedEmail : false) || profile.role === 'admin';
  if (admin && !isAdmin) {
    const err = new Error('Forbidden: admin only.');
    err.status = 403;
    throw err;
  }
  return { user, profile, isAdmin };
}

function httpError(res, err) {
  const status = err.status || 500;
  res.status(status).json({ error: err.message || 'Internal server error' });
}

// ---------------------------------------------------------------------------
// Incoming form/JSON body helper
// ---------------------------------------------------------------------------
function readBody(req) {
  return new Promise((resolve, reject) => {
    let body = '';
    req.on('data', (c) => { body += c; if (body.length > 5e6) req.destroy(); });
    req.on('end', () => {
      try { resolve(body ? JSON.parse(body) : {}); } catch { reject(new Error('Invalid JSON body.')); }
    });
    req.on('error', reject);
  });
}

module.exports = {
  env, loadSupabase, getAdminClient, adminUsername, adminCredentials, safeEqual,
  parseBearer, requireProfile, httpError, readBody,
  sanitizePluginId, sanitizeRelPath, sanitizeFiles, sanitizePermissions,
  sanitizeManifestFields, KNOWN_PERMISSIONS, PLUGIN_ID_RE,
};