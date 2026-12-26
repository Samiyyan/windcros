'use strict';
// GET /api/plugins/[id] — a single workspaces (by plugin_id) + its PR mirror.
// Only the owning developer (or the repo owner) may read it.
const { requireSession } = require('../../../lib/session');
const { getAdminClient, httpError, env } = require('../../../lib/shared');

module.exports = async function handler(req, res) {
  try {
    const session = requireSession(req);
    const admin = getAdminClient();
    const pluginId = String(req.query.id || '').trim();

    const ghId = String(session.user.id);
    const { data: profile } = await admin.from('profiles').select('*').eq('github_id', ghId).maybeSingle();
    if (!profile) return res.status(401).json({ error: 'Not authenticated.' });

    const { data: workspace } = await admin.from('plugin_workspaces').select('*').eq('plugin_id', pluginId).maybeSingle();
    if (!workspace) return res.status(404).json({ error: 'Workspace not found.' });

    const owner = workspace.developer_id === profile.id;
    const isOwner = env('GITHUB_OWNER', 'Samiyyan') === (profile.github_username || '');
    if (!owner && !isOwner) return res.status(403).json({ error: 'Forbidden.' });

    const { data: pr } = await admin.from('plugin_prs').select('*').eq('plugin_id', pluginId).maybeSingle();
    return res.status(200).json({ ...workspace, pr: pr || null });
  } catch (err) {
    return httpError(res, err);
  }
};