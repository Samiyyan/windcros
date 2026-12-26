'use strict';
// GET /api/plugins/[id]  — fetch one plugin with its files + submissions
// PATCH /api/plugins/[id] — update a draft's metadata
const { requireProfile, httpError, loadSupabase, sanitizeManifestFields } = require('../../../lib/shared');

module.exports = async function handler(req, res) {
  try {
    const { profile, isAdmin } = await requireProfile(req);
    const sb = loadSupabase();
    const id = req.query.id;

    const { data: plugin, error: perr } = await sb.from('plugins').select('*').eq('id', id).single();
    if (perr || !plugin) return res.status(404).json({ error: 'Plugin not found.' });
    const owner = plugin.developer_id === profile.id;
    if (!owner && !isAdmin) return res.status(403).json({ error: 'Forbidden.' });

    if (req.method === 'GET') {
      const files = await sb.from('plugin_files').select('*').eq('plugin_id', id);
      const submissions = await sb.from('submissions').select('*').eq('plugin_id', id).order('created_at', { ascending: false });
      const reviews = await sb.from('reviews').select('*, profiles(username)').eq('plugin_id', id).order('created_at', { ascending: false });
      const versions = await sb.from('plugin_versions').select('*').eq('plugin_id', id).order('created_at', { ascending: false });
      return res.json({ ...plugin, files: files.data || [], submissions: submissions.data || [], reviews: reviews.data || [], versions: versions.data || [] });
    }

    if (req.method === 'PATCH') {
      if (!owner && !isAdmin) return res.status(403).json({ error: 'Forbidden.' });
      const body = await new Promise((res2, rej) => { let d=''; req.on('data',c=>d+=c); req.on('end',()=>{try{res2(JSON.parse(d||'{}'))}catch(e){rej(e)}}); req.on('error',rej); });
      const clean = sanitizeManifestFields(body);
      // Only update metadata fields; never allow status/plugin_id via this route.
      const { error } = await sb.from('plugins').update({
        name: clean.name || plugin.name,
        short_description: clean.short_description ?? plugin.short_description,
        full_description: clean.full_description ?? plugin.full_description,
        features: clean.features.length ? clean.features : plugin.features,
        version: clean.version || plugin.version,
        logo_url: clean.logo_url ?? plugin.logo_url,
        permissions: clean.permissions.length ? clean.permissions : plugin.permissions,
      }).eq('id', id);
      if (error) return res.status(400).json({ error: error.message });
      const { data } = await sb.from('plugins').select('*').eq('id', id).single();
      return res.json(data);
    }
    res.setHeader('Allow', 'GET, PATCH');
    return res.status(405).json({ error: 'Method not allowed' });
  } catch (err) {
    return httpError(res, err);
  }
};