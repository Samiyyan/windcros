'use strict';
// POST /api/submit — developer submits a plugin (creates a submission row,
// saves files, moves plugin status -> submitted).
const { requireProfile, httpError, loadSupabase, sanitizeFiles, sanitizeManifestFields } = require('../lib/shared');

module.exports = async function handler(req, res) {
  try {
    if (req.method !== 'POST') { res.status(405).json({ error: 'POST only' }); return; }
    const { profile, isAdmin } = await requireProfile(req);
    const sb = loadSupabase();
    const body = await new Promise((res2, rej) => { let d=''; req.on('data',c=>d+=c); req.on('end',()=>{try{res2(JSON.parse(d||'{}'))}catch(e){rej(e)}}); req.on('error',rej); });

    const pluginId = body.plugin_id;
    const { data: plugin, error: pErr } = await sb.from('plugins').select('*').eq('id', pluginId).single();
    if (pErr || !plugin) return res.status(404).json({ error: 'Plugin not found.' });
    if (plugin.developer_id !== profile.id && !isAdmin) return res.status(403).json({ error: 'Forbidden.' });

    // Validate files
    let safeFiles;
    try { safeFiles = sanitizeFiles(body.files || []); }
    catch (e) { return res.status(400).json({ error: e.message }); }

    const clean = sanitizeManifestFields({
      ...plugin,
      ...body.metadata || {},
      permissions: body.permissions || plugin.permissions,
    });

    // update plugin metadata + status
    const { error: upErr } = await sb.from('plugins').update({
      ...clean, permissions: clean.permissions, status: 'submitted',
    }).eq('id', pluginId);
    if (upErr) return res.status(400).json({ error: upErr.message });

    // replace files
    await sb.from('plugin_files').delete().eq('plugin_id', pluginId);
    const { error: fErr } = await sb.from('plugin_files').insert(
      safeFiles.map((f) => ({ plugin_id: pluginId, path: f.path, content: f.content, size_bytes: f.size_bytes })),
    );
    if (fErr) return res.status(400).json({ error: fErr.message });

    // create submission
    const { data: sub, error: sErr } = await sb.from('submissions').insert({
      plugin_id: pluginId, version: clean.version || plugin.version, status: 'submitted',
      change_summary: body.change_summary || '', submitted_at: new Date().toISOString(),
    }).select('*').single();
    if (sErr) return res.status(400).json({ error: sErr.message });

    return res.status(201).json({ plugin, submission: sub });
  } catch (err) {
    return httpError(res, err);
  }
};