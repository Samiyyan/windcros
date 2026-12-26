'use strict';
// Shared server helpers for the Windcros Plugin Platform (GitHub-first).
// Used by Vercel API routes and the local dev runner. Kept lean: auth and
// validation now live in lib/gh-core.js and lib/session.js.
const crypto = require('crypto');

function env(name, fallback = undefined) {
  const value = process.env[name];
  return value === undefined || value === '' ? fallback : value;
}

// Public anon client (rarely used; most routes need the service role).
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

// Service-role client — SERVER ONLY. Powers all reads/writes because RLS is
// fully locked down (see supabase.sql) and must not be gated on client claims.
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

function httpError(res, err) {
  const status = err.status || 500;
  res.status(status).json({ error: err.message || 'Internal server error' });
}

// Usage: const { env } = require('./shared');
module.exports = { env, loadSupabase, getAdminClient, httpError };