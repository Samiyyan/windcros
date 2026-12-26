'use strict';
// GET /api/admin/overview — maintainer dashboard stats (GitHub-first).
// Only the GitHub repo owner may access this. There is no client-set admin
// flag: authorization is decided server-side by matching the signed-in GitHub
// username to GITHUB_OWNER.
const { requireSession } = require('../../lib/session');
const { getAdminClient, env, httpError } = require('../../lib/shared');
const { getInstallationToken, repoPath, baseBranch } = require('../../lib/gh-core');

module.exports = async function handler(req, res) {
  try {
    const session = requireSession(req);
    const admin = getAdminClient();
    const owner = env('GITHUB_OWNER', 'Samiyyan');
    const login = (session.user && session.user.login) || '';
    if (login !== owner) return res.status(403).json({ error: 'Forbidden: maintainer only.' });

    const [workspaces, prs] = await Promise.all([
      admin.from('plugin_workspaces').select('*'),
      admin.from('plugin_prs').select('*'),
    ]);
    const ws = workspaces.data || [];
    const ptrim = prs.data || [];

    // Real open-PR count (from our mirror; GitHub is authoritative but this is
    // a cheap read index). If GitHub is reachable, override with live count.
    const openMirror = ptrim.filter((p) => p.state === 'open').length;
    const mergedMirror = ptrim.filter((p) => p.state === 'merged').length;

    let openLive = null;
    try {
      const ghToken = await getInstallationToken();
      const open = await fetch(`https://api.github.com/repos/${repoPath()}/pulls?state=open&per_page=100`, {
        headers: { Authorization: `Bearer ${ghToken}`, 'X-GitHub-Api-Version': '2022-11-28' },
      });
      const arr = (await open.json()) || [];
      openLive = Array.isArray(arr) ? arr.length : null;
    } catch { /* keep mirror */ }

    return res.status(200).json({
      maintainer: { username: login },
      counts: {
        workspaces: ws.length,
        openPRs: openLive ?? openMirror,
        merged: mergedMirror,
        published: ws.filter((w) => w.status === 'published').length,
        drafts: ws.filter((w) => w.status === 'draft').length,
        failedValidation: 0, // validation failures are reported at submit-time; no queue
      },
      prsUrl: `https://github.com/${repoPath()}/pulls?q=is%3Apr+label%3Aplugin`,
      baseBranch: baseBranch(),
    });
  } catch (err) {
    return httpError(res, err);
  }
};