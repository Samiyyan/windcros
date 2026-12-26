'use strict';
// Server-side GitHub publishing integration.
// The GITHUB_TOKEN lives ONLY in this module (env var), never in the browser.
// It validates + sanitizes the plugin, writes approved files to
// src/plugins/<plugin-name>/, updates the catalog, and records the commit.
const crypto = require('crypto');
const {
  env, sanitizePluginId, sanitizeRelPath, sanitizeFiles,
  sanitizeManifestFields, sanitizePermissions,
} = require('./shared');

async function ghRequest(path, { method = 'GET', token, body = null } = {}) {
  const headers = { Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28' };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body) headers['Content-Type'] = 'application/json';
  const res = await fetch(`https://api.github.com${path}`, {
    method, headers, body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) {
    const e = new Error(`GitHub ${method} ${path} -> ${res.status}: ${data.message || text}`);
    e.status = res.status; e.github = data;
    throw e;
  }
  return data;
}

// ---------------------------------------------------------------------------
// Build a fully validated manifest from plain metadata + files.
// Throws on any invalid input.
// ---------------------------------------------------------------------------
function validatePlugin({ plugin_id, name, version, manifest = {}, files, permissions }) {
  const cleanId = sanitizePluginId(plugin_id);
  if (!name || typeof name !== 'string' || !name.trim()) throw new Error('A plugin name is required.');
  const safeFiles = sanitizeFiles(files);
  const safePermissions = sanitizePermissions(Array.isArray(permissions) ? permissions : manifest.permissions);
  const cleanManifest = {
    id: cleanId,
    name: String(name).trim().slice(0, 80),
    version: String(version || manifest.version || '0.1.0').trim().slice(0, 24),
    short_description: String(manifest.short_description || '').trim().slice(0, 160),
    apis: safePermissions,
    entry: 'plugin.py',
  };
  // The entry plugin.py must exist and be a python file.
  const entry = cleanManifest.entry;
  const entryPath = sanitizeRelPath(entry);
  const hasEntry = safeFiles.some((f) => f.path === entryPath);
  if (!hasEntry) throw new Error(`Entry file "${entry}" is missing from the plugin files.`);
  if (!safeFiles.every((f) => f.path.endsWith('.py') || f.path === 'manifest.json' || /\.(md|json|png|svg|jpg|jpeg|webp|txt)$/i.test(f.path))) {
    throw new Error('Plugin files may only be Python, or .md/.json/.txt/.png/.svg/.jpg/.jpeg/.webp.');
  }
  // Ensure manifest.json is present and valid.
  const manifestFile = safeFiles.find((f) => f.path === 'manifest.json');
  let manifestJson = { id: cleanId, name: cleanManifest.name, version: cleanManifest.version, apis: safePermissions, entry: 'plugin.py' };
  if (manifestFile) {
    try {
      const parsed = JSON.parse(manifestFile.content);
      manifestJson = { ...manifestJson, ...parsed, id: cleanId, apis: safePermissions, entry: 'plugin.py' };
    } catch { throw new Error('manifest.json is not valid JSON.'); }
  } else {
    safeFiles.unshift({ path: 'manifest.json', content: JSON.stringify(manifestJson, null, 2), size_bytes: Buffer.byteLength(JSON.stringify(manifestJson), 'utf8') });
  }
  return { cleanId, safeFiles, manifest: manifestJson, cleanManifest };
}

// ---------------------------------------------------------------------------
// Publish: write files to GitHub and update the catalog via the JSON catalog
// served from the repo. Returns commit info.
// ---------------------------------------------------------------------------
async function publishToGitHub({
  plugin_id, name, version, manifest, files, developerUsername, token, repo = env('GITHUB_REPO', 'Samiyyan/windcros'),
}) {
  if (!token) {
    throw new Error('GITHUB_TOKEN is not configured on the server.');
  }
  const validated = validatePlugin({ plugin_id, name, version, manifest, files, permissions: manifest.apis });
  const { cleanId, safeFiles } = validated;
  const basePath = `src/plugins/${cleanId}`;

  // Read current catalog (public raw file on the default branch).
  let catalog = [];
  try {
    const raw = await (await fetch(`https://raw.githubusercontent.com/${repo}/main/src/plugins/catalog.json`)).text();
    catalog = JSON.parse(raw);
  } catch { catalog = []; }

  // Duplicate identifier guard.
  if (catalog.some((entry) => entry.id === cleanId)) {
    throw new Error(`A plugin with the identifier "${cleanId}" is already published.`);
  }

  // Build tree of plugin files (create/update).
  const branch = 'main';
  const { object: { sha: baseSha } } = await ghRequest(`/repos/${repo}/git/ref/heads/${branch}`, { token });
  const treeEntries = safeFiles.map((f) => ({ path: `${basePath}/${f.path}`, mode: '100644', type: 'blob', content: f.content }));
  // Add/update catalog.json.
  const catalogEntry = {
    id: cleanId,
    name: validated.manifest.name,
    developer: manifest.developer || developerUsername,
    short_description: validated.manifest.short_description,
    version: validated.manifest.version,
    apis: validated.manifest.apis,
    entry: validated.manifest.entry,
    logo: `https://raw.githubusercontent.com/${repo}/main/${basePath}/assets/logo.png` || '',
  };
  catalog.push(catalogEntry);
  treeEntries.push({ path: 'src/plugins/catalog.json', mode: '100644', type: 'blob', content: JSON.stringify(catalog, null, 2) });

  const { tree: { sha: newTree } } = await ghRequest(`/repos/${repo}/git/trees`, {
    method: 'POST', token, body: { base_tree: baseSha, tree: treeEntries },
  });

  const commitMsg = `Publish plugin "${name}" (${cleanId}) v${version}\n\nReviewed and approved via the Windcros Plugin Developer Platform.\nDeveloper: ${developerUsername || 'windcros'}\nCo-Authored-By: Windcros <noreply@samiyyan.github.io>`;
  const { sha: commitSha } = await ghRequest(`/repos/${repo}/git/commits`, {
    method: 'POST', token, body: { message: commitMsg, tree: newTree, parents: [baseSha] },
  });
  await ghRequest(`/repos/${repo}/git/refs/heads/${branch}`, {
    method: 'PATCH', token, body: { sha: commitSha, force: false },
  });

  return { commitSha, commitUrl: `https://github.com/${repo}/commit/${commitSha}`, catalogEntry, basePath };
}

module.exports = { validatePlugin, publishToGitHub, ghRequest };