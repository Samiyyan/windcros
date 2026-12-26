# Windcros Plugin Developer Platform — Setup & Run Guide

This is the complete guide for standing up the Windcros Plugin Developer
Platform: the Supabase database, the Vercel-hosted developer portal, the
private admin panel, GitHub publishing, and the in-browser Plugin Store built
into Windcros itself.

**What you get**
- `developer.html` — public developer portal (Vercel).
- `admin/admin.html` — private admin dashboard (local only, gitignored).
- `supabase.sql` — full database (run once).
- `api/**` — serverless API routes.
- Vercel + GitHub + Electron Plugin Store integration.

---

## 1. Run the SQL

1. Create a free Supabase project at <https://supabase.com>.
2. Open **SQL Editor** → **New query**.
3. Paste the *entire* contents of `plugins-platform/supabase.sql` and run it.
   (It is idempotent — drops and recreates plugin-platform objects, so you
   only ever run this one script. Do not run multiple migrations.)

This creates: `profiles`, `plugins`, `plugin_files`, `plugin_versions`,
`submissions`, `reviews`, `messages`, `notifications`, `catalog`,
`app_config`, row-level security policies, updated-at triggers, admin RPC
helpers, and the `plugin-assets` storage bucket.

### Storage bucket note
The SQL inserts the `plugin-assets` bucket and RLS policies. If your Supabase
project keeps storage under the `storage` schema, the policies apply as
written. If you use the new Storage API, confirm the bucket appears under
**Storage → Buckets**.

---

## 2. Configure Supabase

From **Project Settings → API**:

| Env var | Where to get it |
| --- | --- |
| `SUPABASE_URL` | Project URL, e.g. `https://abcdefgh.supabase.co` |
| `SUPABASE_ANON_KEY` | The `anon` public key |
| `SUPABASE_SERVICE_ROLE_KEY` | The `service_role` key (**server only**) |

Also enable **Authentication → Providers → Email** (passwordless OTP) for the
developer login flow. Set the allowed origin to your Vercel URL.

> **Security:** the `service_role` key bypasses RLS. It must **only** ever be
> set in server-side env vars — never in the browser. The platform.js client
> uses only the anon key + the user's own JWT.

### Admin login (email + password)
The admin signs in with two server-side env vars — no email OTP needed:

- `ADMIN_EMAIL` — the allowed admin account email (e.g. `spaceairagency@gmail.com`).
- `ADMIN_USERNAME` — used as the **admin password** for that account.

When the admin enters the email + password in the panel, `/api/auth/admin-login`
checks them in constant time on the server (never shipped to the browser),
then signs into Supabase with those same credentials to obtain a real session.
Admin authorization for `/api/*` is then checked server-side against
`ADMIN_EMAIL` — you can't add a username field in the UI to become admin.

The admin password in Supabase Auth must match `ADMIN_USERNAME` so the server
can obtain a session on login. Keep them in sync. If the account doesn't exist
in Supabase yet, `admin-login` will create it.

---

## 3. Configure Vercel

1. Push the `plugins-platform/` folder to a new repo (or add it to the
   existing one).
2. Import it in Vercel as a **Node.js** project. Vercel reads `vercel.json`
   and deploys `public/` statically plus `api/**` as functions.
3. In **Project → Settings → Environment Variables**, add (all from the
   platform `.env.example`):
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `SUPABASE_SERVICE_ROLE_KEY`
   - `ADMIN_USERNAME`
   - `GITHUB_TOKEN`
   - `GITHUB_REPO=Samiyyan/windcros`
4. If you changed the store catalog source, set `PLUGIN_CATALOG_URL`.

`vercel.json` maps `/developer` → `developer.html`, serves `public/` assets,
and leaves `/api/*` to the serverless functions.

> **The admin panel is NOT deployed to Vercel.** It lives at
> `plugins-platform/admin/admin.html`, outside `public/`, so Vercel never
> serves it. Use it locally only.

---

## 4. Configure GitHub credentials

1. Create a **fine-grained Personal Access Token** at
   <https://github.com/settings/personal-access-tokens> with **Contents:
   Write** on your repo (`Samiyyan/windcros`).
2. Put it in `GITHUB_TOKEN` (server env only). It is **never** present in
   frontend JS.
3. `GITHUB_REPO` defaults to `Samiyyan/windcros`.

When you **Approve & Publish** a plugin, the server:
- validates files + manifest (path-traversal safe, size-capped),
- sanitizes the plugin identifier,
- writes the approved files to `src/plugins/<plugin-id>/`,
- pushes an updated `src/plugins/catalog.json`,
- records the commit SHA + catalog entry in Supabase.

Duplicate identifiers and unsafe paths are rejected before any write.

---

## 5. Run the private admin panel locally

The admin panel and the **developer portal** both run off the same serverless
routes; the local runner `plugins-platform/admin.js` maps `/api/*` to the same
handler functions and serves both UIs on one origin.

```bash
cd plugins-platform
cp .env.example .env        # then fill in your real values
npm install
npm run admin
# Admin panel     -> http://localhost:3001/admin.html
# Developer portal-> http://localhost:3001/developer
```

> **Important:** open the developer portal (and admin) through this runner
> (`/developer`), **not** a plain static server or Live Server. The portal
> needs `/api/config` (and Supabase auth) on the same origin, which the runner
> serves — opening `developer.html` directly causes `Cannot GET /api/config`.

Sign in with your admin email and confirm `ADMIN_USERNAME` matches. Approving
with "Publish" writes to GitHub (requires `GITHUB_TOKEN`).

---

## 6. How developers create and publish plugins

1. Visit the deployed `/developer` portal. Sign in with their email (OTP).
2. **Create Plugin** → enter name; the portal suggests a unique `plugin_id`.
3. The **Workspace** opens with the starter project (plugin.py, manifest.json,
   README.md, assets/). They edit code, metadata, permissions, upload a logo.
4. Files autosave (and a manual Save exists). **Submit for review**.
5. Status moves `draft → submitted`.
6. The admin reviews in the admin panel, can message the developer (portal
   shows it), and either **Requests changes**, **Approves**, or
   **Approve & Publish**.
7. On publish: status → `published`, the plugin lands in
   `src/plugins/<id>/` and `src/plugins/catalog.json`, and the browser's
   Plugin Store lists it.

---

## 7. In-browser Plugin Store

Windcros itself reads the catalog and lets users:
- see published plugins (`GET /api/store`),
- install (with a permission-consent dialog) into the plugin directory,
- enable / disable / uninstall,
- check for (but never auto-apply) updates.

Installed plugins run in an **isolated Python subprocess** (`python3 -I`
wrapped by `electron/python_runtime.py`). They only reach browser features
through the whitelisted `windcros` API and only for permissions they declared.
Clever untrusted plugins cannot access the profile, cookies, passwords, or
arbitrary files.

> **Python requirement:** running a Python plugin needs Python 3 on `PATH`
> in the Windcros host. If missing, the store shows a clear error instead of
> failing silently.

---

## Security model (audited)

Verified behaviors (all were exercised directly against the code/runtime):

- **Sign-out is fixed**: the token is captured *before* it is cleared, so the
  Supabase revoke call carries the real session.
- **Permission gate is enforced in two layers**:
  1. The **Python sandbox** only exposes `windcros.*` methods whose permission
     the plugin declared in `manifest.json`. A plugin with only
     `["notifications"]` has no `windcros.tabs_list`, and
     `windcros.permissions.tabs` is `False`.
  2. The **main-process host bridge** (`requestHostCapability`) rejects any
     method whose permission the plugin did not declare, even if called
     directly. Unknown methods are refused.
- **No passwords/cookies/files**: the sandbox excludes `open` (NameError),
  and `os`/`sys`/`socket`/`subprocess`/`ctypes`/`urllib` (ImportError). The
  plugin runs as a `python3 -I` subprocess with `cwd` = its own folder and a
  **sanitized environment** (no host tokens/keys). It never receives the
  Chromium profile, cookies, or password store.
- **Install safety**: duplicate installs rejected; path traversal
  (`../evil`) and unsafe plugin ids rejected; package types restricted to
  `.py/.md/.json/.txt/.png/.svg/.jpg/.jpeg/.webp` (no `.sh`/`.html`/`.exe`);
  per-file 512 KB cap, 100-file cap.
- **Publishing is atomic-ish + rollback-safe**: `GITHUB_TOKEN` must exist
  server-side or publish refuses. The DB is only advanced to `published`
  **after** the GitHub commit succeeds (was previously set before, which
  could leave a false "published" state on a failed push). On publish
  failure the plugin stays at `approved` with a clear error and a
  notification, and can be retried.
- **Rollback**: publish-failure no longer marks a plugin published; the
  status stays `approved`. `uninstall` fully removes the plugin dir + state.
- **Tested install/update/disable/enable/uninstall** directly against the
  plugin manager: all pass, and update detection flags newer catalog versions
  while ignoring equal/same versions.

## Testing notes / what needs real config
- Authentication, draft creation/editing, submissions, admin review,
  messaging, and RLS are implemented and testable **once** `SUPABASE_URL`,
  `SUPABASE_ANON_KEY`, and `SUPABASE_SERVICE_ROLE_KEY` are configured and the
  SQL has been run.
- GitHub publishing and a true live Vercel deploy require `GITHUB_TOKEN` +
  a connected Vercel project + a live Supabase project. The local runner
  (`node admin.js`) exercises the **same handler files** Vercel deploys, so
  route behavior is validated; the live push/pull is gated on real
  credentials.
- The Python runtime + bridge run outside the browser too, so the sandbox
  and permission model can be tested in isolation without launching Electron.