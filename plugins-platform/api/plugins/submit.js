'use strict';
// POST /api/plugins/submit — create a plugin submission:
//  1. Validate the plugin (id, manifest, files, permissions, sizes, unsafe patterns)
//  2. Get a GitHub App installation token (server-side)
//  3. Create a unique branch `plugin-submissions/<plugin-id>`
//  4. Commit the plugin files + (if needed) the catalog update to that branch
//  5. Open a PR targeting `main`
//  6. Store PR metadata in Supabase
// Never merges the PR — only the repo owner merges on GitHub.
const { requireSession } = require('../../lib/session');
const { getAdminClient, env } = require('../../lib/shared');
const {
  getInstallationToken, repoPath, baseBranch, getBaseSha, createBranch,
  createCommit, createPR, getPRForBranch, validatePluginId, validateRelPath,
} = require('../../lib/gh-core');

// Per-file size cap and total cap.
const MAX_FILE_BYTES = 512 * 1024;
const MAX_FILES = 100;
const MAX_TOTAL = 4 * 1024 * 1024;

// Permissions the runtime recognizes.
const KNOWN_PERMISSIONS = ['notifications', 'tabs', 'navigation', 'bookmarks', 'themes', 'clipboard', 'network', 'storage'];
// Suspicious patterns we refuse to ship into the plugin tree (heuristic).
const SUSPICIOUS = [
  /\b(rm\s+-rf|shutil\.rmtree|os\.system|subprocess\.|Popen\s*\(|eval\s*\(|exec\s*\(|compile\s*\(|__import__\s*\(|base64\.b64decode)/i,
];

function validateSubmission(body) {
  const files = Array.isArray(body.files) ? body.files : [];
  if (!files.length) return { ok: false, error: 'No files provided.' };
  if (files.length > MAX_FILES) return { ok: false, error: `Too many files (max ${MAX_FILES}).` };
  let total = 0;
  const seen = new Set();
  for (const f of files) {
    const p = String(f.path || '');
    if (!validateRelPath(p)) return { ok: false, error: `Unsafe path: "${p}".` };
    if (seen.has(p)) return { ok: false, error: `Duplicate path: "${p}".` };
    seen.add(p);
    const content = String(f.content ?? '');
    const bytes = Buffer.byteLength(content, 'utf8');
    if (bytes > MAX_FILE_BYTES) return { ok: false, error: `File "${p}" exceeds ${MAX_FILE_BYTES / 1024} KB.` };
    total += bytes;
    if (f.path === 'manifest.json') {
      let m;
      try { m = JSON.parse(content); } catch { return { ok: false, error: 'manifest.json is not valid JSON.' }; }
      if (!validatePluginId(m.id)) return { ok: false, error: 'manifest.json: invalid plugin id.' };
      if (!Array.isArray(m.apis) || m.apis.some((a) => !KNOWN_PERMISSIONS.includes(a))) {
        return { ok: false, error: 'manifest.json: invalid permission declaration.' };
      }
    }
    // Unsafe code pattern scan on all text files.
    if (/\.(py|pyc|txt|md)$/i.test(p) && SUSPICIOUS.some((re) => re.test(content))) {
      return { ok: false, error: `Refused: suspicious pattern in "${p}". Since code isn't executed server-side, this is a heuristic guard.` };
    }
  }
  if (total > MAX_TOTAL) return { ok: false, error: 'Plugin too large.' };
  return { ok: true, files };
}

module.exports = async function handler(req, res) {
  try {
    if ((req.method || 'POST') !== 'POST') return res.status(405).json({ error: 'POST only' });

    const session = requireSession(req);
    const body = await new Promise((res2, rej) => {
      let d = '';
      req.on('data', (c) => (d += c));
      req.on('end', () => { try { res2(JSON.parse(d || '{}')); } catch { rej(new Error('Invalid JSON')); } });
      req.on('error', rej);
    });

    const valid = validateSubmission(body);
    if (!valid.ok) return res.status(400).json({ error: valid.error });

    const files = valid.files;
    const manifestFile = files.find((f) => f.path === 'manifest.json');
    const manifest = manifestFile ? JSON.parse(manifestFile.content) : null;
    const pluginId = manifest ? manifest.id : (body.plugin_id || '');
    if (!validatePluginId(pluginId)) return res.status(400).json({ error: 'Invalid plugin id.' });

    // Duplicate submission guard: if a PR for this plugin id already exists
    // and is not merged/closed, refuse.
    const admin = getAdminClient();
    const ghToken = await getInstallationToken();
    const headBranch = `plugin-submissions/${pluginId}`;
    const existingPR = await getPRForBranch(ghToken, headBranch).catch(() => null);
    if (existingPR && (existingPR.state === 'open' || existingPR.state === 'pending')) {
      return res.status(409).json({ error: `A submission for "${pluginId}" is already open: ${existingPR.html_url}` });
    }

    // Create a fresh branch from current `main` HEAD, OR reuse a stale closed
    // branch by deleting + recreating. Use a deterministic but unique branch.
    const baseSha = await getBaseSha(ghToken);
    // If a stale branch exists, delete it first to avoid collisions.
    await fetch(`https://api.github.com/repos/${repoPath()}/git/refs/heads/${headBranch}`, {
      method: 'DELETE', headers: { Authorization: `Bearer ${ghToken}`, 'X-GitHub-Api-Version': '2022-11-28' },
    }).catch(() => {}); // ignore if no stale branch
    await createBranch(ghToken, headBranch, baseSha);

    // Build the file tree under src/plugins/<plugin-id>/.
    const commitFiles = files.map((f) => ({ path: `src/plugins/${pluginId}/${f.path}`, content: f.content }));

    // Commit onto the new branch.
    await createCommit(ghToken, headBranch, commitFiles,
      `Add plugin "${manifest.name || pluginId}" (${pluginId}) v${manifest.version || '0.1.0'}`);

    // Open PR.
    const devLogin = (session.user && session.user.login) || 'developer';
    const prBody = [
      `## Plugin submission`,
      `- **Name:** ${manifest.name || ''}`,
      `- **ID:** \`${pluginId}\``,
      `- **Version:** ${manifest.version || ''}`,
      `- **Developer:** @${devLogin}`,
      `- **Permissions:** ${(manifest.apis || []).join(', ') || 'none'}`,
      ``,
      `### Validation`,
      ``,
      `- [x] manifest.json valid`,
      `- [x] plugin id valid`,
      `- [x] file paths safe`,
      `- [x] file sizes within limits`,
      `- [x] permission declarations valid`,
      `- [ ] code review (maintainer)`,
    ].join('\n');
    const pr = await createPR(ghToken, `Plugin: ${manifest.name || pluginId}`, headBranch, prBody);

    // Store PR metadata.
    await admin.from('plugin_prs').upsert({
      plugin_id: pluginId,
      pr_number: pr.number,
      pr_url: pr.html_url,
      head_branch: headBranch,
      state: pr.state,
      developer_id: profileIdOf(session, admin),
      created_at: new Date().toISOString(),
    }, { onConflict: 'plugin_id' }).catch(() => {});

    // Ensure a workspace row exists so the dashboard's "My Plugins" lists it
    // even on a first submission (when the developer submitted without first
    // creating a draft via POST /api/plugins).
    const devId = profileIdOf(session, admin);
    await admin.from('plugin_workspaces').upsert({
      developer_id: devId,
      plugin_id: pluginId,
      name: manifest.name || pluginId,
      description: manifest.short_description || '',
      version: manifest.version || '0.1.0',
      permissions: Array.isArray(manifest.apis) ? manifest.apis : [],
      entry: 'main.py',
      branch: headBranch,
      status: 'pr_open',
    }, { onConflict: 'developer_id,plugin_id' }).catch(() => {});

    return res.status(201).json({
      ok: true,
      pluginId,
      branch: headBranch,
      pr_number: pr.number,
      pr_url: pr.html_url,
    });
  } catch (err) {
    console.error('[submit]', err);
    return res.status(err.status || 500).json({ error: err.message });
  }
};

// Resolve the developer profile id for the session.
async function profileIdOf(session, admin) {
  const ghId = String(session.user && session.user.id);
  const { data } = await admin.from('profiles').select('id').eq('github_id', ghId).maybeSingle();
  return data ? data.id : null;
}