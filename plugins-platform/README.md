# Windcros Plugin Developer Platform

A full plugin ecosystem for the [Windcros](https://github.com/Samiyyan/windcros)
open-source browser: a **developer portal** (Vercel), a **database** (Supabase),
a **private admin panel** (local), a **GitHub publishing pipeline**, and the
**in-browser Plugin Store + isolated Python runtime** built into Windcros.

```
plugins-platform/
├─ public/          Vercel static root
│  ├─ developer.html     developer portal
│  ├─ css/platform.css   shared design system
│  ├─ js/platform.js     shared browser client (Supabase + API)
│  ├─ js/developer.js    portal logic
│  └─ assets/starter/    starter plugin (plugin.py, manifest.json, README.md)
├─ admin/           PRIVATE admin dashboard (gitignored, local only)
├─ admin.js         local admin runner (Node http, port 3001)
├─ api/             Vercel serverless routes
├─ lib/             server shared helpers, GitHub publisher, catalog loader
├─ supabase.sql     one-shot full database schema (run once)
├─ vercel.json      Vercel config
└─ docs-source/SETUP.md   complete setup & run guide
```

Also integrated into the Windcros app itself:
- `electron/plugin-manager.js` — install/enable/disable/uninstall/update + runtime
- `electron/python_runtime.py` — isolated Python sandbox + whitelisted API
- `electron/extract-zip.js` — dependency-free plugin package extraction
- `src/plugins/` — published plugins + `catalog.json` (the store source)

## Quick start
See `docs-source/SETUP.md` for the full guide. Short version:

1. Run `supabase.sql` once in the Supabase SQL Editor.
2. Configure env vars (see `.env.example`): `SUPABASE_URL`, `SUPABASE_ANON_KEY`,
   `SUPABASE_SERVICE_ROLE_KEY`, `ADMIN_USERNAME`, `GITHUB_TOKEN`, `GITHUB_REPO`.
3. Deploy `plugins-platform/` to Vercel (Node project).
4. Run the admin panel locally: `cd plugins-platform && npm install && npm run admin`.

## Security model
- The Supabase **service-role key** and the **GitHub token** exist only in
  server-side environment variables. The browser client uses only the anon key
  + the user's own JWT. Neither secret is ever in frontend code.
- Admin privileges are enforced **server-side** (`requireProfile(req,{admin:true})`
  checks `username === ADMIN_USERNAME`), never just by hiding UI.
- Submitted Python runs in an **isolated `python3 -I` subprocess** under a
  restricted sandbox; it can only call browser capabilities it declared
  (`manifest.json` → `apis`), and never touches the profile, cookies, passwords
  or arbitrary files.

## Files that must never be committed
- `plugins-platform/admin/` (private dashboard)
- `plugins-platform/.env` and any `.env` (credentials)
These are already covered by `.gitignore`.