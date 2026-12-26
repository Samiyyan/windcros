'use strict';
// GET /api/auth/github/callback — GitHub OAuth callback.
//  * Verifies `state` (login CSRF protection)
//  * Exchanges the `code` for an access token
//  * Fetches the GitHub user identity
//  * Creates/links a developer profile in Supabase (keyed on GitHub id)
//  * Sets an HTTP-only session cookie
//  * Redirects back to the portal (?oauth=ok)
const { env, getAdminClient } = require('../../../lib/shared');
const { exchangeOAuthCode, getAuthenticatedUser } = require('../../../lib/gh-core');
const { createSession, sessionCookieHeader } = require('../../../lib/session');
const { consumeState, clearStateCookie } = require('../../../lib/oauth-state');

module.exports = async function handler(req, res) {
  const url = new URL(req.url, 'http://localhost');
  const state = url.searchParams.get('state');
  const code = url.searchParams.get('code');
  const errorParam = url.searchParams.get('error');
  // The developer portal is served at /developer. APP_URL is the public
  // origin, so always send OAuth results back to that page rather than `/`.
  const configuredOrigin = env('APP_URL');
  const requestOrigin = `${req.headers['x-forwarded-proto'] || 'https'}://${req.headers['x-forwarded-host'] || req.headers.host}`;
  const portalUrl = `${(configuredOrigin || requestOrigin).replace(/\/+$/, '')}/developer`;
  res.setHeader('Set-Cookie', clearStateCookie());

  if (errorParam || !code) {
    res.writeHead(302, { Location: `${portalUrl}?oauth=error` });
    res.end();
    return;
  }

  try {
    // 1) Verify OAuth state (login CSRF). Must be one we issued recently.
    const issued = consumeState(state, req.headers.cookie);
    if (!issued) {
      res.writeHead(302, { Location: `${portalUrl}?oauth=error` });
      res.end();
      return;
    }

    // 2) Exchange code for token.
    const redirectUri = env('GITHUB_OAUTH_CALLBACK_URL');
    const tok = await exchangeOAuthCode(code, { redirectUri });
    const githubToken = tok.access_token;
    if (!githubToken) {
      res.writeHead(302, { Location: `${portalUrl}?oauth=error` });
      res.end();
      return;
    }

    // 3) Get the GitHub user identity.
    const ghUser = await getAuthenticatedUser(githubToken);

    // 4) Upsert profile keyed on GitHub numeric id.
    const admin = getAdminClient();
    const ghId = String(ghUser.id);
    const { data: existing } = await admin.from('profiles').select('*').eq('github_id', ghId).maybeSingle();
    if (existing) {
      await admin.from('profiles').update({
        github_username: ghUser.login,
        github_avatar: ghUser.avatar_url,
        email: ghUser.email || existing.email,
      }).eq('id', existing.id);
    } else {
      const { error: cerr } = await admin.from('profiles').insert({
        github_id: ghId,
        github_username: ghUser.login,
        github_avatar: ghUser.avatar_url,
        username: ghUser.login,
        display_name: ghUser.name || ghUser.login,
        email: ghUser.email || '',
      }).select('*').single();
      if (cerr) throw cerr;
    }

    // 5) Set HttpOnly session cookie.
    const cookie = createSession(githubToken, ghUser);
    res.setHeader('Set-Cookie', [clearStateCookie(), sessionCookieHeader(cookie)]);
    res.writeHead(302, { Location: `${portalUrl}?oauth=ok` });
    res.end();
  } catch (err) {
    console.error('[oauth-callback]', err && err.message);
    res.writeHead(302, { Location: `${portalUrl}?oauth=error` });
    res.end();
  }
};
