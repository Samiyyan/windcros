'use strict';
/* Windcros Plugin Platform — LOCAL ADMIN RUNNER.
 *
 * NOT FOR PRODUCTION. Serves the private admin panel and the SAME API routes
 * as the Vercel deployment, using Node's built-in `http`, so the platform
 * owner can review plugins locally and run the GitHub publishing workflow
 * without deploying. Meant for one owner on their own machine.
 *
 *   - Reads ADMIN_USERNAME, SUPABASE_*, GITHUB_* from the environment or a
 *     local .env (parsed simply, no dependency).
 *   - Maps /api/<route> to the matching handler file under api/** by walking
 *     the directory (mimics Vercel's file-system routing incl. [id] params).
 *   - Serves admin/admin.html + admin/admin.js + public/** statically.
 *   - Default port 3001 (override with PORT).
 *
 * Run:  node admin.js   (or  npm run admin)
 */
const http = require('http');
const fs = require('fs');
const path = require('path');
const { fileURLToPath } = require('url');

const ROOT = __dirname; // plugins-platform/

// ---------------------------------------------------------------------------
// Simple .env parser (deps-free). Later assignments win; supports quotes.
// ---------------------------------------------------------------------------
function loadEnv() {
  const file = path.join(ROOT, '.env');
  if (!fs.existsSync(file)) return;
  const lines = fs.readFileSync(file, 'utf8').split(/\r?\n/);
  for (const raw of lines) {
    const line = raw.trim();
    if (!line || line.startsWith('#') || !line.includes('=')) continue;
    const idx = line.indexOf('=');
    const key = line.slice(0, idx).trim();
    let value = line.slice(idx + 1).trim();
    if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) {
      value = value.slice(1, -1);
    }
    if (key && process.env[key] === undefined) process.env[key] = value;
  }
}
loadEnv();

const PORT = parseInt(process.env.PORT || '3001', 10);

// ---------------------------------------------------------------------------
// Build the /api route table by walking api/** (mirrors Vercel routing).
// ---------------------------------------------------------------------------
function buildRoutes() {
  const apiDir = path.join(ROOT, 'api');
  const routes = [];
  const walk = (dir, relSegs) => {
    const entries = fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name));
    for (const e of entries) {
      const abs = path.join(dir, e.name);
      if (e.isDirectory()) walk(abs, relSegs.concat(e.name));
      else if (e.name === 'index.js') {
        routes.push({ segs: normalizeSegs(relSegs), file: abs });
      } else if (e.name.endsWith('.js')) {
        routes.push({ segs: normalizeSegs(relSegs.concat(path.basename(e.name, '.js'))), file: abs });
      }
    }
  };
  walk(apiDir, []);
  return routes;
}

// Turn file segments into route segments, mapping "index" away.
function normalizeSegs(segs) {
  const out = segs.slice();
  if (out[out.length - 1] === 'index') out.pop();
  return out;
}

// Match /api/... pathname segments against a route pattern. Returns params.
function matchSegs(pathSegs, routeSegs) {
  // The first path segment is "api"; the route already includes it implicitly.
  if (pathSegs.length !== routeSegs.length) return null;
  const params = {};
  for (let i = 0; i < pathSegs.length; i++) {
    const r = routeSegs[i];
    const p = pathSegs[i];
    if (r.startsWith('[') && r.endsWith(']')) {
      params[r.slice(1, -1)] = decodeURIComponent(p);
    } else if (r !== p) {
      return null;
    }
  }
  return params;
}

const ROUTES = buildRoutes();

// ---------------------------------------------------------------------------
// Express-style response shim on top of http.ServerResponse.
// ---------------------------------------------------------------------------
function makeRes(nodeRes) {
  const res = {
    statusCode: 200,
    status(n) { this.statusCode = n; return this; },
    setHeader(k, v) { nodeRes.setHeader(k, v); return this; },
    get headersSent() { return nodeRes.headersSent; },
    // writeHead is used by routes that redirect (OAuth). Node sets the status
    // and sends headers in one call; here we stage status + header and end.
    writeHead(code, headers) {
      nodeRes.statusCode = code;
      if (headers) { for (const [k, v] of Object.entries(headers)) nodeRes.setHeader(k, v); }
      this.statusCode = code;
      return nodeRes;
    },
    json(obj) {
      nodeRes.statusCode = this.statusCode;
      nodeRes.setHeader('Content-Type', 'application/json; charset=utf-8');
      nodeRes.end(JSON.stringify(obj));
    },
    end(body) { nodeRes.statusCode = this.statusCode; nodeRes.end(body); },
  };
  return res;
}

function dispatchApi(req, res) {
  const u = new URL(req.url, `http://${req.headers.host || 'localhost'}`);
  const pathSegs = u.pathname.split('/').filter(Boolean); // starts with "api", ...
  if (!pathSegs.length || pathSegs[0] !== 'api') return false;
  const routeSegs = pathSegs.slice(1);

  for (const route of ROUTES) {
    const params = matchSegs(routeSegs, route.segs);
    if (params === null) continue;
    // Attach parsed query/params; the handler reads body from the raw stream.
    req.query = Object.fromEntries(u.searchParams.entries());
    req.params = params;
    for (const [k, v] of Object.entries(params)) req.query[k] = v;
    let handler;
    try { handler = require(route.file); }
    catch (err) {
      res.status(500).json({ error: 'Failed to load route handler: ' + err.message });
      return true;
    }
    Promise.resolve(handler(req, makeRes(res))).catch((err) => {
      if (!res.headersSent) res.status(500).json({ error: err.message || 'Internal server error' });
      else console.error('[api] uncaught:', err);
    });
    return true;
  }
  res.status(404).json({ error: 'No route matches ' + u.pathname });
  return true;
}

// ---------------------------------------------------------------------------
// Static serving with safe path resolution (no traversal outside roots).
// ---------------------------------------------------------------------------
const SAFE_SEG = /^[A-Za-z0-9_.@-]+$/;
function safeResolve(root, urlPath) {
  const segs = urlPath.split('/').filter(Boolean);
  if (!segs.length) return null;
  if (segs.some((s) => !SAFE_SEG.test(s) || s === '..' || s === '.')) return null;
  const abs = path.join(root, ...segs);
  if (!abs.startsWith(root + path.sep)) return null;
  if (!fs.existsSync(abs) || fs.statSync(abs).isDirectory()) return null;
  return abs;
}

function serveFile(res, abs, contentType) {
  fs.readFile(abs, (err, buf) => {
    if (err) { res.status(404).json({ error: 'Not found' }); return; }
    res.setHeader('Content-Type', contentType);
    // No caching: the admin/developer UIs are actively developed and the
    // runner has no build cache-busting — stale JS/HTML must never linger.
    res.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate');
    res.setHeader('Pragma', 'no-cache');
    res.status(200).end(buf);
  });
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
  '.md': 'text/markdown; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
};

// Inject only public-safe config into admin.html as data-* attributes.
function renderAdminHtml() {
  const abs = path.join(ROOT, 'admin', 'admin.html');
  if (!fs.existsSync(abs)) { const e = new Error('admin/admin.html not found'); e.status = 404; throw e; }
  let html = fs.readFileSync(abs, 'utf8');
  const url = process.env.SUPABASE_URL || '';
  const anon = process.env.SUPABASE_ANON_KEY || '';
  const adminUsername = process.env.ADMIN_USERNAME || '';
  const inject = `data-supabase-url="${String(url).replace(/"/g, '&quot;')}" ` +
                 `data-supabase-anon-key="${String(anon).replace(/"/g, '&quot;')}" ` +
                 `data-admin-username="${String(adminUsername).replace(/"/g, '&quot;')}"`;
  // Attach the attrs onto the <html ...> opening tag.
  html = html.replace(/<html([^>]*)>/, (m, attrs) => {
    // keep existing view/nav/class attrs, add ours (dedupe not needed here)
    return `<html${attrs} ${inject}>`;
  });
  return html;
}

// Inject the same public-safe config into the developer portal (so the portal
// can talk to Supabase + the API on the same origin during local testing).
function renderDeveloperHtml() {
  const abs = path.join(ROOT, 'public', 'developer.html');
  if (!fs.existsSync(abs)) { const e = new Error('public/developer.html not found'); e.status = 404; throw e; }
  let html = fs.readFileSync(abs, 'utf8');
  const url = process.env.SUPABASE_URL || '';
  const anon = process.env.SUPABASE_ANON_KEY || '';
  const adminUsername = process.env.ADMIN_USERNAME || '';
  const inject = `data-supabase-url="${String(url).replace(/"/g, '&quot;')}" ` +
                 `data-supabase-anon-key="${String(anon).replace(/"/g, '&quot;')}" ` +
                 `data-admin-username="${String(adminUsername).replace(/"/g, '&quot;')}"`;
  html = html.replace(/<html([^>]*)>/, (m, attrs) => `<html${attrs} ${inject}>`);
  return html;
}

const server = http.createServer((req, nodeRes) => {
  const res = makeRes(nodeRes); // express-style wrapper, used throughout
  const u = new URL(req.url, `http://${req.headers.host || 'localhost'}`);
  const pathname = u.pathname;

  // ---- API ----
  if (pathname === '/api' || pathname.startsWith('/api/')) { dispatchApi(req, res); return; }

  // ---- admin frontend ----
  if (pathname === '/' || pathname === '/admin.html' || pathname === '/admin') {
    try {
      const html = renderAdminHtml();
      res.setHeader('Content-Type', 'text/html; charset=utf-8');
      res.status(200).end(html);
    } catch (err) {
      res.status(err.status || 500).json({ error: err.message });
    }
    return;
  }
  if (pathname === '/admin.js') { serveFile(res, path.join(ROOT, 'admin', 'admin.js'), MIME['.js']); return; }

  // ---- developer portal (safe to serve locally via the runner) ----
  if (pathname === '/developer' || pathname === '/developer.html') {
    try {
      res.setHeader('Content-Type', 'text/html; charset=utf-8');
      res.status(200).end(renderDeveloperHtml());
    } catch (err) {
      res.status(err.status || 404).json({ error: err.message });
    }
    return;
  }
  if (pathname === '/developer.js') { serveFile(res, path.join(ROOT, 'public', 'js', 'developer.js'), MIME['.js']); return; }

  // ---- online workspace (GitHub-first editor) ----
  if (pathname === '/workspace' || pathname === '/workspace.html') {
    const ws = path.join(ROOT, 'public', 'workspace.html');
    if (!fs.existsSync(ws)) { res.status(404).json({ error: 'workspace.html missing' }); return; }
    serveFile(res, ws, 'text/html; charset=utf-8');
    return;
  }
  if (pathname === '/workspace.js') { serveFile(res, path.join(ROOT, 'public', 'js', 'workspace.js'), MIME['.js']); return; }

  // ---- favicon (serve the brand icon; avoids a 404 for browsers that probe it) ----
  if (pathname === '/favicon.ico' || pathname === '/favicon.png') {
    const icon = path.join(ROOT, 'public', 'assets', 'icon-64.png');
    if (fs.existsSync(icon)) { serveFile(res, icon, 'image/png'); return; }
  }

  // ---- /public/* static ----
  if (pathname === '/public' || pathname.startsWith('/public/')) {
    const rel = pathname.replace(/^\/public\/?/, '');
    const abs = safeResolve(path.join(ROOT, 'public'), rel);
    if (!abs) { res.status(404).json({ error: 'Not found' }); return; }
    const ext = path.extname(abs).toLowerCase();
    serveFile(res, abs, MIME[ext] || 'application/octet-stream');
    return;
  }

  // ---- redirect bare /css /js /assets to /public equivalents ----
  if (['css', 'js', 'assets', 'vendor'].includes(pathname.split('/')[1]) && pathname.split('/').length > 1) {
    const rel = pathname.replace(/^\/(css|js|assets|vendor)\//, '');
    const abs = safeResolve(path.join(ROOT, 'public'), pathname.split('/')[1] + '/' + rel);
    if (abs) { const ext = path.extname(abs).toLowerCase(); serveFile(res, abs, MIME[ext] || 'application/octet-stream'); return; }
  }

  res.status(404).json({ error: 'Not found: ' + pathname });
});

server.listen(PORT, () => {
  const apiCount = ROUTES.length;
  console.log('');
  console.log('  Windcros Admin (LOCAL — not for production)');
  console.log('  ────────────────────────────────────────────');
  console.log(`  Developer portal : http://localhost:${PORT}/developer`);
  console.log(`  Admin panel : http://localhost:${PORT}/admin.html`);
  console.log(`  API routes  : /api/*   (${apiCount} route${apiCount === 1 ? '' : 's'} wired from api/**)`);
  console.log(`  Supabase    : ${process.env.SUPABASE_URL ? 'configured' : 'MISSING (set in .env)'}`);
  console.log(`  GitHub      : ${process.env.GITHUB_TOKEN ? 'token present' : 'no GITHUB_TOKEN — Approve & Publish will not push'}`);
  console.log(`  Admin user  : ${process.env.ADMIN_USERNAME || '(not set)'}`);
  console.log('');
});