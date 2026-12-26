'use strict';
// POST /api/auth/admin-login — server-side admin sign-in by email + password.
//
// Credentials are checked against env vars (ADMIN_EMAIL + ADMIN_USERNAME) in
// constant time, so the "password" value never leaves the server. On success
// we create the matching Supabase Auth user (if needed) and return a real
// session token so subsequent RLS-backed API calls authenticate normally.
// Returns 403 unless BOTH the email and password match.
const { env, adminCredentials, safeEqual, loadSupabase, getAdminClient, httpError } = require('../../lib/shared');

module.exports = async function handler(req, res) {
  try {
    if (req.method !== 'POST') return res.status(405).json({ error: 'POST only' });
    const { email, password } = await new Promise((res2, rej) => {
      let d = '';
      req.on('data', (c) => (d += c));
      req.on('end', () => { try { res2(JSON.parse(d || '{}')); } catch { rej(new Error('Invalid JSON')); } });
      req.on('error', rej);
    }) || {};

    const expected = adminCredentials();
    if (!expected.email || !expected.password) {
      return res.status(500).json({ error: 'ADMIN_EMAIL / ADMIN_USERNAME are not configured on the server.' });
    }

    const emailOk = safeEqual(String(email || '').trim().toLowerCase(), expected.email.toLowerCase());
    const passOk = safeEqual(String(password || ''), expected.password);
    if (!emailOk || !passOk) {
      return res.status(403).json({ error: 'Invalid admin credentials.' });
    }

    // Credentials accepted. Now obtain a Supabase session for that email so
    // subsequent /api calls (which use requireProfile) authenticate.
    const sb = loadSupabase();
    const admin = getAdminClient();
    const emailAddr = expected.email.toLowerCase();

    let token = null;
    // 1) Try normal password sign-in (works if the user already exists).
    let signIn = await sb.auth.signInWithPassword({ email: emailAddr, password: expected.password });
    if (signIn.error) {
      // 2) Maybe the user doesn't exist yet — create it, then sign in.
      const created = await admin.auth.admin.createUser({
        email: emailAddr, password: expected.password, email_confirm: true,
      });
      if (created.error) {
        return res.status(400).json({ error: 'Admin account unavailable: ' + (created.error.message || 'create failed') });
      }
      signIn = await sb.auth.signInWithPassword({ email: emailAddr, password: expected.password });
    }
    if (signIn.error || !signIn.data) {
      return res.status(401).json({ error: 'Could not sign in: ' + (signIn.error && signIn.error.message || 'no session') });
    }
    // supabase-js v2 returns the token under data.session.access_token.
    token = (signIn.data.session && signIn.data.session.access_token) || signIn.data.access_token;
    if (!token) return res.status(401).json({ error: 'Could not sign in: no session' });

    // Ensure the profile row exists and is flagged admin.
    const { data: user } = await sb.auth.getUser(token);
    const profileResp = await admin.from('profiles').select('*').eq('auth_user_id', user.id).maybeSingle();
    let profile = profileResp.data;
    if (!profile) {
      const username = String(expected.email.split('@')[0]).slice(0, 60);
      const ins = await admin.from('profiles').insert({
        auth_user_id: user.id, username, display_name: username, email: emailAddr, role: 'admin', is_admin: true,
      }).select('*').single();
      profile = ins.data;
    } else {
      // Promote to admin explicitly (server-side).
      await admin.from('profiles').update({ role: 'admin', is_admin: true, email: emailAddr }).eq('id', profile.id);
    }

    return res.status(200).json({
      ok: true,
      access_token: token,
      email: emailAddr,
      adminUsername: (profile && profile.username) || emailAddr.split('@')[0],
      profile,
    });
  } catch (err) {
    return httpError(res, err);
  }
};