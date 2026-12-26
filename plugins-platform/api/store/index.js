'use strict';
// GET /api/store — public plugin catalog for the in-browser Windcros Store.
// Reads the catalog.json committed in the repo (GitHub is the source of truth)
// so published plugins appear here after a PR is merged and the catalog file
// is updated. No auth required.
const { env } = require('../../lib/shared');
const { repoPath } = require('../../lib/gh-core');

module.exports = async function handler(_req, res) {
  const owner = env('GITHUB_OWNER', 'Samiyyan');
  const repo = env('GITHUB_REPO', 'windcros');
  const url = `https://raw.githubusercontent.com/${owner}/${repo}/main/src/plugins/catalog.json`;
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(8000) });
    if (!r.ok) return res.status(200).json([]);
    const catalog = await r.json();
    return res.status(200).json(Array.isArray(catalog) ? catalog : []);
  } catch {
    return res.status(200).json([]);
  }
};