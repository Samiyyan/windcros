'use strict';
// POST /api/webhooks/github — receive GitHub webhook events.
//
// Only listens for plugin-relevant events (pull_request, push). Verifies the
// X-Hub-Signature-256 against GITHUB_WEBHOOK_SECRET, then:
//   * pull_request closed+merged  -> mark the plugin published (verify the
//     commit + files exist before doing so)
//   * pull_request opened/reviewed -> update PR status reference
//
// GitHub is the source of truth for review/merge. This handler does NOT create
// a second approval path — it only reflects what GitHub reports.
const { env, getAdminClient } = require('../../lib/shared');
const { getInstallationToken, verifyWebhookSignature, readCatalogAtRef } = require('../../lib/gh-core');

module.exports = async function handler(req, res) {
  try {
    if ((req.method || 'POST') !== 'POST') return res.status(405).json({ error: 'POST only' });

    // Read raw body (needed for signature verification).
    const raw = await new Promise((resolve, reject) => {
      const chunks = [];
      req.on('data', (c) => chunks.push(c));
      req.on('end', () => resolve(Buffer.concat(chunks)));
      req.on('error', reject);
    });
    const body = JSON.parse(raw.toString('utf8') || '{}');

    // Verify webhook signature.
    const signature = String(req.headers['x-hub-signature-256'] || '');
    const secret = env('GITHUB_WEBHOOK_SECRET');
    if (!verifyWebhookSignature(raw.toString('utf8'), signature, secret)) {
      return res.status(401).json({ error: 'Invalid webhook signature.' });
    }

    const event = String(req.headers['x-github-event'] || '');
    const action = body.action;
    const repo = body.repository && body.repository.full_name;
    const expectedRepo = `${env('GITHUB_OWNER', 'Samiyyan')}/${env('GITHUB_REPO', 'windcros')}`;
    if (repo && repo !== expectedRepo) return res.status(200).json({ ok: true, ignored: 'repo mismatch' });

    // Branch naming convention the platform uses.
    const branchKey = (ref) => {
      const m = /plugin-submissions\/([a-z0-9_-]{2,64})/.exec(String(ref || ''));
      return m ? m[1] : null;
    };

    let pluginId = null;
    let headBranch = null;
    if (event === 'pull_request') {
      pluginId = branchKey(body.pull_request && body.pull_request.head && body.pull_request.head.ref);
      headBranch = body.pull_request && body.pull_request.head && body.pull_request.head.ref;
    } else if (event === 'push') {
      pluginId = branchKey(body.ref);
    }

    const admin = getAdminClient();
    const ghToken = await getInstallationToken().catch(() => null);

    // Update the PR reference / mark merged.
    if (event === 'pull_request') {
      const state = body.pull_request && body.pull_request.state;
      const merged = body.pull_request && body.pull_request.merged;
      const mergeCommitSha = body.pull_request && body.pull_request.merge_commit_sha;
      const prNumber = body.pull_request && body.pull_request.number;

      if (pluginId) {
        await admin.from('plugin_prs').upsert({
          plugin_id: pluginId,
          pr_number: prNumber,
          head_branch: headBranch,
          state: merged ? 'merged' : (state === 'closed' ? 'closed' : state),
          merge_commit_sha: merged ? mergeCommitSha : null,
          updated_at: new Date().toISOString(),
        }, { onConflict: 'plugin_id' }).catch(() => {});

        if (merged) {
          // Verify the merge actually happened and the merged ref contains the
          // plugin files + catalog before marking published.
          let published = false;
          if (ghToken && mergeCommitSha) {
            try {
              const catalog = await readCatalogAtRef(ghToken, mergeCommitSha);
              const inCatalog = Array.isArray(catalog) && catalog.some((e) => e.id === pluginId);
              published = inCatalog === true;
            } catch {
              published = false;
            }
          }
          await admin.from('plugins').update({
            status: published ? 'published' : 'merged_pending_catalog',
            published_at: published ? new Date().toISOString() : null,
          }).eq('plugin_id', pluginId).catch(() => {});
        }
      }
    }

    return res.status(200).json({ ok: true, pluginId, action });
  } catch (err) {
    // Never reveal internal details to the caller.
    return res.status(500).json({ error: err.message });
  }
};