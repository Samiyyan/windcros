'use strict';
// GET  /api/plugins — admin: list all plugins with their latest submission.
// POST /api/plugins — create a new plugin (developer only).
const { requireProfile, httpError, loadSupabase, sanitizePluginId } = require('../../lib/shared');

module.exports = async function handler(req, res) {
  try {
    if (req.method === 'GET') {
      // Admin only: return every plugin, each with its most recent submission.
      const { isAdmin } = await requireProfile(req, { admin: true });
      if (!isAdmin) return res.status(403).json({ error: 'Admin privileges required.' });
      const sb = loadSupabase();
      const { data: plugins } = await sb.from('plugins').select('*').order('updated_at', { ascending: false });
      // Fetch submissions grouped by plugin so the admin list can show pending/versions.
      const { data: subs } = await sb.from('submissions').select('*').order('submitted_at', { ascending: false });
      const byPlugin = {};
      (subs || []).forEach((s) => { (byPlugin[s.plugin_id] = byPlugin[s.plugin_id] || []).push(s); });
      const list = (plugins || []).map((p) => ({ ...p, submissions: byPlugin[p.id] || [] }));
      return res.json(list);
    }

    if (req.method !== 'POST') {
      res.setHeader('Allow', 'GET, POST');
      return res.status(405).json({ error: 'Method not allowed' });
    }
    const body = await new Promise((resolve, reject) => {
      let d = '';
      req.on('data', (c) => (d += c));
      req.on('end', () => { try { resolve(JSON.parse(d || '{}')); } catch { reject(new Error('Invalid JSON')); } });
      req.on('error', reject);
    });
    const { profile } = await requireProfile(req);
    const plugin_id = sanitizePluginId(body.plugin_id || body.id);
    const sb = loadSupabase();
    // duplicate check
    const { data: dup } = await sb.from('plugins').select('id').eq('plugin_id', plugin_id).maybeSingle();
    if (dup) return res.status(409).json({ error: 'That plugin identifier is already taken.' });

    const { data, error } = await sb.from('plugins').insert({
      developer_id: profile.id,
      plugin_id,
      name: String(body.name || plugin_id).trim() || plugin_id,
      short_description: body.short_description || '',
      full_description: body.full_description || '',
      features: Array.isArray(body.features) ? body.features : [],
      version: body.version || '0.1.0',
      permissions: Array.isArray(body.permissions) ? body.permissions : [],
      status: 'draft',
    }).select('*').single();
    if (error) return res.status(400).json({ error: error.message });
    return res.status(201).json(data);
  } catch (err) {
    return httpError(res, err);
  }
};