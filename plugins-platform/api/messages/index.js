'use strict';
// GET  /api/messages?plugin_id=..&submission_id=.. — thread for a submission
// POST /api/messages — send a message (admin<->developer, scoped to submission)
const { requireProfile, httpError, loadSupabase } = require('../../lib/shared');

module.exports = async function handler(req, res) {
  try {
    const { profile, isAdmin } = await requireProfile(req);
    const sb = loadSupabase();

    if (req.method === 'GET') {
      const { submission_id, plugin_id } = req.query;
      let q = sb.from('messages').select('*, sender:profiles!sender_id(username,display_name), recipient:profiles!recipient_id(username,display_name)');
      if (submission_id) q = q.eq('submission_id', submission_id);
      if (plugin_id) q = q.eq('plugin_id', plugin_id);
      q = q.order('created_at', { ascending: true });
      const { data, error } = await q;
      if (error) return res.status(400).json({ error: error.message });
      // only participants / admin
      const allowed = (data || []).filter((m) =>
        isAdmin || m.sender_id === profile.id || m.recipient_id === profile.id);
      // mark incoming as read
      const toMark = allowed.filter((m) => m.recipient_id === profile.id && !m.read);
      if (toMark.length) {
        await sb.from('messages').update({ read: true }).eq('recipient_id', profile.id).in('id', toMark.map((m) => m.id)).catch(()=>{});
      }
      return res.json(allowed);
    }

    if (req.method === 'POST') {
      const body = await new Promise((r2, rj) => { let d=''; req.on('data',c=>d+=c); req.on('end',()=>{try{r2(JSON.parse(d||'{}'))}catch(e){rj(e)}}); req.on('error',rj); });
      const { submission_id, plugin_id, recipient_id, body: text } = body;
      if (!submission_id || !plugin_id || !recipient_id || !text) {
        return res.status(400).json({ error: 'submission_id, plugin_id, recipient_id and body are required.' });
      }
      const { data, error } = await sb.from('messages').insert({
        submission_id, plugin_id, sender_id: profile.id, recipient_id, body: String(text).slice(0, 2000),
      }).select('*').single();
      if (error) return res.status(400).json({ error: error.message });
      // notify recipient
      await sb.from('notifications').insert({
        user_id: recipient_id, type: 'message', title: 'New message about your plugin',
        body: String(text).slice(0, 120), plugin_id,
      }).catch(() => {});
      return res.status(201).json(data);
    }
    res.setHeader('Allow', 'GET, POST');
    return res.status(405).json({ error: 'Method not allowed' });
  } catch (err) {
    return httpError(res, err);
  }
};