'use strict';
// Mock-based automated tests for the GitHub-first platform.
// These run WITHOUT live GitHub / Supabase credentials by pointing ghRequest at
// a tiny in-process mock GitHub server and stubbing Supabase. They verify the
// pure logic: validation, sessions, webhook signing, and the branch/commit/PR
// sequence against a mock. Real integration (OAuth redirect, App token minting,
// live PR creation, webhook delivery) is NOT covered here — see docs-source/SETUP.md.
const assert = require('assert');
const crypto = require('crypto');

process.env.SESSION_SECRET = 'test-secret';
process.env.NODE_ENV = 'test';
process.env.APP_URL = 'http://localhost:3001';

let failures = 0;
function check(name, fn) {
  try { fn(); console.log('  ok', name); }
  catch (e) { failures++; console.error('  FAIL', name, '->', e.message); }
}

// ---------------------------------------------------------------
// 1. Webhook signature verification
// ---------------------------------------------------------------
const { verifyWebhookSignature } = require('../lib/gh-core');
function testWebhookSig() {
  const secret = 'whsec';
  const body = JSON.stringify({ action: 'closed', pull_request: { merged: true } });
  const sig = 'sha256=' + crypto.createHmac('sha256', secret).update(body).digest('hex');
  check('valid signature passes', () => assert(verifyWebhookSignature(body, sig, secret)));
  check('bad signature fails', () => assert(!verifyWebhookSignature(body, 'sha256=deadbeef', secret)));
  check('missing header fails', () => assert(!verifyWebhookSignature(body, '', secret)));
  check('missing secret throws 500', () => {
    let threw = false;
    try { verifyWebhookSignature(body, sig, ''); } catch (e) { threw = e.status === 500; }
    assert(threw);
  });
}
console.log('# webhook signature'); testWebhookSig();

// ---------------------------------------------------------------
// 2. Plugin / manifest / path validation
// ---------------------------------------------------------------
const { validatePluginId, validateRelPath, validateManifest } = require('../lib/gh-core');
function testValidation() {
  check('valid plugin id', () => assert(validatePluginId('hello-world')));
  check('reject id with uppercase', () => assert(!validatePluginId('HelloWorld')));
  check('reject id too short', () => assert(!validatePluginId('ab')));
  check('reject id with bad char', () => assert(!validatePluginId('a b')));
  check('valid rel path', () => assert(validateRelPath('src/plugin/main.py')));
  check('reject traversal ..', () => assert(!validateRelPath('../etc/passwd')));
  check('reject abs path', () => assert(!validateRelPath('/etc/passwd')));
  check('reject empty segment', () => assert(!validateRelPath('a//b')));
  check('valid manifest', () => assert(validateManifest({ id: 'demo', name: 'X', entry: 'main.py', apis: ['tabs'] }).ok));
  check('manifest bad permission', () => assert(!validateManifest({ id: 'demo', name: 'X', entry: 'main.py', apis: ['evil'] }).ok));
  check('manifest missing name', () => assert(!validateManifest({ id: 'demo', entry: 'main.py' }).ok));
}
console.log('# validation'); testValidation();

// ---------------------------------------------------------------
// 3. Sessions (create/get/destroy, expiry, signature tamper)
// ---------------------------------------------------------------
const { createSession, getSession, destroySession, sessionCookieHeader } = require('../lib/session');
function testSessions() {
  const cookie = createSession('gh-token', { id: 123, login: 'dev' });
  check('session cookie is opaque (no token)', () => assert(!cookie.includes('gh-token')));
  check('getSession returns user + token', () => {
    const s = getSession(`${sessionCookieHeader(cookie).split(';')[0]}`);
    assert(s && s.user.login === 'dev' && s.githubToken === 'gh-token');
  });
  check('forged cookie rejected', () => {
    const [id, sig] = cookie.split('.');
    const bad = `${id}.deadbeef`;
    assert(getSession(`wc_session=${bad}`) === null);
  });
  check('destroy works', () => {
    const s = getSession(`${sessionCookieHeader(cookie).split(';')[0]}`);
    destroySession(`wc_session=${cookie}`);
    assert(getSession(`wc_session=${cookie}`) === null);
  });
  check('cookie header sets HttpOnly', () => {
    const h = sessionCookieHeader(cookie);
    assert(/HttpOnly/.test(h) && /SameSite=Lax/.test(h));
  });
}
console.log('# sessions'); testSessions();

// ---------------------------------------------------------------
// 4. Mocked GitHub operations (branch/commit/PR sequence)
// ---------------------------------------------------------------
// We stub global.fetch with an in-memory GitHub-like API server.
function runMockedGithubTest() {
  let state = { refs: { 'refs/heads/main': 'sha-main' }, trees: {}, commits: {}, pulls: [], index: 0 };
  global.fetch = async (url, opts = {}) => {
    const method = (opts.method || 'GET').toUpperCase();
    const body = opts.body ? JSON.parse(opts.body) : null;
    const u = String(url).replace('https://api.github.com', '');
    // get base sha
    if (u === '/repos/o/r/git/ref/heads/main' && method === 'GET') {
      return json(200, { object: { sha: state.refs['refs/heads/main'] } });
    }
    // create branch
    if (u === '/repos/o/r/git/refs' && method === 'POST') {
      const ref = body.ref, sha = body.sha;
      state.refs[ref] = sha;
      return json(201, { ref, object: { sha } });
    }
    // get branch ref (after creation)
    if (/\/repos\/o\/r\/git\/ref\/heads\/plugin-submissions\//.test(u) && method === 'GET') {
      const sha = state.refs[u.replace('/repos/o/r/git/ref/heads/', '')] || 'sha-main';
      return json(200, { object: { sha } });
    }
    // create tree
    if (u === '/repos/o/r/git/trees' && method === 'POST') {
      const id = 'tree' + (++state.index);
      state.trees[id] = body;
      return json(201, { sha: id });
    }
    // create commit
    if (u === '/repos/o/r/git/commits' && method === 'POST') {
      const id = 'commit' + (++state.index);
      state.commits[id] = body;
      return json(201, { sha: id });
    }
    // update branch ref (PATCH)
    if (/\/repos\/o\/r\/git\/refs\/heads\//.test(u) && method === 'PATCH') {
      state.refs[u.replace('/repos/o/r/git/refs/heads/', '')] = body.sha;
      return json(200, { ref: u, object: { sha: body.sha } });
    }
    // list pulls
    if (u.includes('/repos/o/r/pulls?') && method === 'GET') {
      return json(200, (state.pulls || []).filter((p) => p.head.ref === (new URL('?' + u.split('?')[1]).searchParams.get('head') || '').split(':')[1] || true));
    }
    // create PR
    if (u === '/repos/o/r/pulls' && method === 'POST') {
      const pr = { number: ++state.index, state: 'open', html_url: 'https://github.com/o/r/pull/' + state.index, ...body };
      state.pulls.push(pr);
      return json(201, pr);
    }
    // app installation token (mocked)
    if (/\/app\/installations\/.*\/access_tokens/.test(u) && method === 'POST') {
      return json(201, { token: 'mock-app-token' });
    }
    return json(404, { message: `mock no route: ${method} ${u}` });
  };
  function json(code, data) {
    return { ok: code >= 200 && code < 300, status: code, headers: { get: () => null }, text: async () => JSON.stringify(data), json: async () => data };
  }

  // Set env for repo defs
  process.env.GITHUB_OWNER = 'o'; process.env.GITHUB_REPO = 'r'; process.env.GITHUB_BASE_BRANCH = 'main';
  return require('../lib/gh-core');
}

console.log('# mocked github (branch/commit/PR)');
// Run the branch/commit/PR sequence with the mock.
async function runSequence() {
  const gh = runMockedGithubTest();
  const sha = await gh.getBaseSha('mock-app-token');
  check('getBaseSha', () => assert(sha === 'sha-main'));
  const branch = await gh.createBranch('mock-app-token', 'plugin-submissions/demo', sha);
  check('createBranch', () => assert(branch.ref === 'refs/heads/plugin-submissions/demo'));
  const commit = await gh.createCommit('mock-app-token', 'plugin-submissions/demo', [{ path: 'src/plugins/demo/manifest.json', content: '{}' }], 'add');
  check('createCommit returns sha', () => assert(/^commit/.test(commit.sha)));
  const pr = await gh.createPR('mock-app-token', 'T', 'plugin-submissions/demo', 'body');
  check('createPR returns number+url', () => assert(pr.number >= 1 && /pull\//.test(pr.html_url)));
}
runSequence().then(() => {
  console.log('\n# final');
  console.log(failures === 0 ? 'ALL MOCKED TESTS PASSED' : failures + ' TEST(S) FAILED');
  process.exit(failures === 0 ? 0 : 1);
});