'use strict';
// POST /api/admin/review — admin action on a submission:
//   { submission_id, action: 'approved'|'rejected'|'changes_requested', note }
// publish=true additionally runs the GitHub publish pipeline.
const { requireProfile, httpError, loadSupabase, getAdminClient, env } = require('../../lib/shared');
const { publishToGitHub } = require('../../lib/github');

module.exports = async function handler(req, res) {
  try {
    if (req.method !== 'POST') return res.status(405).json({ error: 'POST only' });
    const { profile, isAdmin } = await requireProfile(req, { admin: true });
    if (!isAdmin) return res.status(403).json({ error: 'Admin privileges required.' });
    const sb = loadSupabase();
    const admin = getAdminClient();

    const body = await new Promise((res2, rej) => { let d=''; req.on('data',c=>d+=c); req.on('end',()=>{try{res2(JSON.parse(d||'{}'))}catch(e){rej(e)}}); req.on('error',rej); });
    const { submission_id, action, note = '', publish = false } = body;

    const { data: sub } = await sb.from('submissions').select('*, plugins(*)').eq('id', submission_id).single();
    if (!sub) return res.status(404).json({ error: 'Submission not found.' });
    const plugin = sub.plugins;
    const validActions = ['approved', 'rejected', 'changes_requested'];
    if (!validActions.includes(action)) return res.status(400).json({ error: 'Invalid action.' });

    // map action -> target plugin status (before publish is attempted)
    const wantPublish = Boolean(action === 'approved' && publish);
    const baseStatus = action === 'approved' ? 'approved'
                     : action === 'rejected' ? 'rejected' : 'changes_requested';

    // Load the developer profile up-front so both the publish-failure and the
    // success paths can notify them.
    const { data: devProfile } = await sb.from('profiles').select('*').eq('id', plugin.developer_id).single();

    // If the admin asked to publish, do the GitHub write FIRST. The plugin only
    // reaches "published" (and the version snapshot is only recorded) after the
    // commit succeeds — so a failed publish never leaves a false "published"
    // state and can be retried without manual rollback.
    let publishResult = null;
    if (wantPublish) {
      const { data: files } = await sb.from('plugin_files').select('*').eq('plugin_id', plugin.id);
      const { data: owner } = await admin.from('profiles').select('*').eq('id', plugin.developer_id).single();
      const token = env('GITHUB_TOKEN');
      try {
        publishResult = await publishToGitHub({
          plugin_id: plugin.plugin_id,
          name: plugin.name,
          version: plugin.version,
          manifest: {
            short_description: plugin.short_description,
            apis: plugin.permissions,
            developer: owner?.username || 'windcros',
          },
          files: files.map((f) => ({ path: f.path, content: f.content })),
          developerUsername: owner?.username || 'windcros',
          token,
        });
      } catch (err) {
        // Publish failed: record an "approved" review + clear error notification,
        // but do NOT advance the plugin to published. Safe to retry.
        console.error('[publish] failed:', err.message);
        await sb.from('submissions').update({ status: 'approved' }).eq('id', submission_id);
        await sb.from('plugins').update({ status: 'approved' }).eq('id', plugin.id);
        await sb.from('reviews').insert({ submission_id, plugin_id: plugin.id, reviewed_by: profile.id, action: 'approved', note: note + (note ? ' ' : '') + `(publish failed: ${err.message})` });
        if (devProfile) {
          await sb.from('notifications').insert({
            user_id: devProfile.id, type: 'warning', title: `Plugin "${plugin.name}" approved but publish failed`,
            body: err.message, plugin_id: plugin.id,
          });
        }
        return res.status(502).json({ ok: false, status: 'approved', error: err.message, publishFailed: true });
      }

      // Successful publish: now set the real published state + snapshot.
      await sb.from('submissions').update({ status: 'published' }).eq('id', submission_id);
      await sb.from('plugins').update({ status: 'published', published_at: new Date().toISOString() }).eq('id', plugin.id);
      await sb.from('plugin_versions').insert({
        plugin_id: plugin.id, version: plugin.version, status: 'published',
        files: (files || []).map((f) => ({ path: f.path, size_bytes: f.size_bytes })),
        manifest: { short_description: plugin.short_description, apis: plugin.permissions },
        commit_sha: publishResult.commitSha, catalog_entry: publishResult.catalogEntry, published_at: new Date().toISOString(),
      });
      await admin.from('catalog').upsert(publishResult.catalogEntry, { onConflict: 'plugin_id' }).catch(() => {});
    } else {
      // Approve / reject / request-changes (no publish).
      await sb.from('submissions').update({ status: baseStatus }).eq('id', submission_id);
      await sb.from('plugins').update({ status: baseStatus }).eq('id', plugin.id);
    }

    await sb.from('reviews').insert({ submission_id, plugin_id: plugin.id, reviewed_by: profile.id, action: action === 'changes_requested' ? 'changes_requested' : action, note });

    // notify developer
    if (devProfile) {
      await sb.from('notifications').insert({
        user_id: devProfile.id, type: action === 'approved' ? 'success' : action === 'rejected' ? 'error' : 'warning',
        title: `Plugin "${plugin.name}" — ${action.replace('_', ' ')}`,
        body: note || 'See your dashboard for details.', plugin_id: plugin.id,
      });
    }

    return res.status(200).json({ ok: true, status: wantPublish && publishResult ? 'published' : baseStatus, publish: publishResult });
  } catch (err) {
    console.error('[admin/review]', err);
    return httpError(res, err);
  }
};