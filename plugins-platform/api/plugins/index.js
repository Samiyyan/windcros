'use strict';
// Windcros Plugin Platform — developer plugin workspaces (GitHub-first).
//
// GET  /api/plugins  — list the caller's plugin workspaces + their PR mirrors.
// POST /api/plugins  — create a new draft workspace `{ plugin_id, name, description }`.
//
// Files and review live on GitHub; this endpoint only manages the workspace
// metadata + PR reference index for the signed-in developer.
const { requireSession } = require('../../lib/session');
const { getAdminClient, httpError } = require('../../lib/shared');
const { validatePluginId } = require('../../lib/gh-core');

module.exports = async function handler(req, res) {
  try {
    const session = requireSession(req);
    const admin = getAdminClient();
    const ghId = String(session.user.id);
    const { data: profile } = await admin.from('profiles').select('*').eq('github_id', ghId).maybeSingle();
    if (!profile) return res.status(401).json({ error: 'Profile not found. Please sign in again.' });

    if (req.method === 'GET') {
      // Only the caller's own rows (service role reads; we filter by developer).
      const [ws, prs] = await Promise.all([
        admin.from('plugin_workspaces').select('*').eq('developer_id', profile.id).order('updated_at', { ascending: false }),
        admin.from('plugin_prs').select('*').eq('developer_id', profile.id).order('updated_at', { ascending: false }),
      ]);
      // Attach each PR to its workspace (by plugin_id) for a merged view.
      const workspaceList = (ws.data || []).map((w) => {
        const pr = (prs.data || []).find((p) => p.plugin_id === w.plugin_id) || null;
        return { ...w, pr };
      });
      return res.status(200).json(workspaceList);
    }

    if (req.method === 'POST') {
      const body = await new Promise((res2, rej) => {
        let d = '';
        req.on('data', (c) => (d += c));
        req.on('end', () => { try { res2(JSON.parse(d || '{}')); } catch { rej(new Error('Invalid JSON')); } });
        req.on('error', rej);
      });
      const pluginId = String(body.plugin_id || '').trim();
      if (!validatePluginId(pluginId)) {
        return res.status(400).json({ error: 'plugin_id must be 3-64 chars: lowercase letters, digits, _ or -, starting with a letter.' });
      }
      const name = String(body.name || pluginId).trim().slice(0, 80);
      // Duplicate within this developer?
      const { data: dup } = await admin.from('plugin_workspaces').select('id').eq('developer_id', profile.id).eq('plugin_id', pluginId).maybeSingle();
      if (dup) return res.status(409).json({ error: 'You already have a workspace with that plugin id.' });

      const { data, error } = await admin.from('plugin_workspaces').insert({
        developer_id: profile.id,
        plugin_id: pluginId,
        name,
        description: String(body.description || '').slice(0, 400),
        status: 'draft',
      }).select('*').single();
      if (error) return res.status(400).json({ error: error.message });

      // Supabase query builders are thenable but do not expose Promise.catch().
      // The activity trail is best-effort, so await the result and ignore its
      // returned error object instead of chaining .catch().
      await admin.from('activity').insert({
        developer_id: profile.id, plugin_id: pluginId, action: 'created', detail: { name },
      });

      return res.status(201).json(data);
    }

    return res.status(405).json({ error: 'Method not allowed' });
  } catch (err) {
    return httpError(res, err);
  }
};
