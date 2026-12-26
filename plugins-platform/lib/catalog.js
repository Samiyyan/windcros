'use strict';
// Loads the published plugin catalog. Prefers the raw GitHub copy; falls back
// to a locally committed catalog at src/plugins/catalog.json when offline or
// in the packaged app.
const fs = require('fs');
const path = require('path');
const { env } = require('./shared');

let cached = null;

function catalogFromDisk() {
  const p = path.join(__dirname, '..', '..', 'src', 'plugins', 'catalog.json');
  try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch { return []; }
}

async function fetchRemoteCatalog() {
  const repo = env('GITHUB_REPO', 'Samiyyan/windcros');
  const branches = ['main'];
  for (const branch of branches) {
    try {
      const res = await fetch(`https://raw.githubusercontent.com/${repo}/${branch}/src/plugins/catalog.json`, {
        signal: AbortSignal.timeout(8000),
      });
      if (res.ok) return await res.json();
    } catch { /* fall through */ }
  }
  return catalogFromDisk();
}

async function getCatalog({ force = false } = {}) {
  if (cached && !force) return cached;
  cached = await fetchRemoteCatalog();
  return cached;
}

// The store UI list — filter to published entries with the fields the UI needs.
async function getStoreList({ force = false } = {}) {
  const catalog = await getCatalog({ force });
  return (Array.isArray(catalog) ? catalog : []).map((p) => ({
    id: p.id,
    name: p.name,
    developer: p.developer || 'Windcros',
    short_description: p.short_description || '',
    version: p.version,
    apis: p.apis || [],
    entry: p.entry || 'plugin.py',
    logo: p.logo || '',
  }));
}

module.exports = { getCatalog, getStoreList, catalogFromDisk };