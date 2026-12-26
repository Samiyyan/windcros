'use strict';
// GET /api/auth/github/me — report the current GitHub-authenticated session.
// Returns { authenticated:true, isOwner, github, profile } or { authenticated:false }.
const { getSession } = require('../../../lib/session');
const { getAdminClient, env } = require('../../../lib/shared');

module.exports = async function handler(req, res) {
  try {
    const session = getSession(req.headers.cookie);
    if (!session) return res.status(200).json({ authenticated: false });

    const admin = getAdminClient();
    const ghId = String(session.user.id);
    const { data: profile } = await admin.from('profiles').select('*').eq('github_id', ghId).maybeSingle();
    const owner = env('GITHUB_OWNER', 'Samiyyan');

    return res.status(200).json({
      authenticated: true,
      isOwner: (profile && profile.github_username) === owner,
      github: session.user && { login: session.user.login, name: session.user.name, avatar_url: session.user.avatar_url },
      profile: profile || null,
    });
  } catch (err) {
    return res.status(200).json({ authenticated: false });
  }
};