'use strict';
// GET /api/config — public config for the frontend.
// Returns ONLY what is safe for the browser: Supabase URL + anon key + the
// configured admin username. NEVER the service-role key or GitHub token.
const { env, adminUsername } = require('../../lib/shared');

module.exports = async function handler(_req, res) {
  res.setHeader('Cache-Control', 'no-store');
  res.status(200).json({
    supabaseUrl: env('SUPABASE_URL', ''),
    supabaseAnonKey: env('SUPABASE_ANON_KEY', ''),
    adminUsername: adminUsername(),
    githubConfigured: Boolean(env('GITHUB_TOKEN')),
  });
};