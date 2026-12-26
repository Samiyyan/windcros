'use strict';
// GET /api/admin/overview — admin dashboard stats.
const { requireProfile, httpError, loadSupabase, env } = require('../../lib/shared');

module.exports = async function handler(req, res) {
  try {
    const { profile, isAdmin } = await requireProfile(req, { admin: true });
    const sb = loadSupabase();
    const count = async (table, col, val) => {
      const { error, count } = await sb.from(table).select('*', { count: 'exact', head: true }).eq(col, val);
      return error ? 0 : count;
    };
    const all = await sb.from('plugins').select('*');
    const plugins = all.data || [];
    const byStatus = plugins.reduce((acc, p) => { acc[p.status] = (acc[p.status] || 0) + 1; return acc; }, {});
    const messages = await sb.from('messages').select('*');
    const unreadAdmin = (messages.data || []).filter((m) => m.recipient_id === profile.id && !m.read).length;
    const publishers = await sb.from('profiles').select('*').eq('role', 'developer');
    const devCount = (publishers.data || []).length;

    return res.json({
      admin: { username: profile.username },
      counts: {
        total: plugins.length,
        byStatus,
        developers: devCount,
        pending: plugins.filter((p) => p.status === 'submitted' || p.status === 'under_review').length,
        published: plugins.filter((p) => p.status === 'published').length,
        unreadMessages: unreadAdmin,
      },
      config: {
        supabase: Boolean(env('SUPABASE_URL')),
        github: Boolean(env('GITHUB_TOKEN')),
        adminUsername: env('ADMIN_USERNAME', ''),
      },
    });
  } catch (err) {
    return httpError(res, err);
  }
};