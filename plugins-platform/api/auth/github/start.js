'use strict';
// GET /api/auth/github/start — begin GitHub OAuth sign-in.
// Generates a random `state`, stores it server-side (login CSRF protection),
// and redirects the browser to GitHub.
const crypto = require('crypto');
const { env } = require('../../../lib/shared');
const { createStateCookie } = require('../../../lib/oauth-state');

module.exports = async function handler(req, res) {
  const clientId = env('GITHUB_OAUTH_CLIENT_ID');
  if (!clientId) return res.status(500).json({ error: 'GitHub OAuth is not configured (set GITHUB_OAUTH_CLIENT_ID).' });

  const state = crypto.randomBytes(24).toString('hex');
  const scope = env('GITHUB_OAUTH_SCOPES', 'read:user');
  const redirectUri = env('GITHUB_OAUTH_CALLBACK_URL');
  if (!redirectUri) return res.status(500).json({ error: 'GITHUB_OAUTH_CALLBACK_URL is not configured.' });

  const params = new URLSearchParams({ client_id: clientId, state, scope });
  if (redirectUri) params.set('redirect_uri', redirectUri);
  res.setHeader('Set-Cookie', createStateCookie(state));
  res.writeHead(302, { Location: `https://github.com/login/oauth/authorize?${params}` });
  res.end();
};
