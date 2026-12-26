# Windcros Plugin Platform — Setup Guide

This guide is for the maintainer setting up the **GitHub-first** plugin platform.
GitHub is the source of truth: developers sign in with GitHub OAuth, edit plugins
in an online workspace, and submit a **Pull Request** that you review and merge
on GitHub. This is a full replacement for the old email-OTP + Supabase-review
design.

---

## 0. Prerequisites

- A GitHub repo: `https://github.com/Samiyyan/windcros` (owner `Samiyyan`).
- A Supabase project (free tier is fine).
- A Vercel account or local Node (Node.js 20+).
- `plugins-platform/` has `npm install` run (it needs `@supabase/supabase-js`).

---

## 1. GitHub OAuth App (developer sign-in)

1. GitHub → **Settings** → **Developer settings** → **OAuth Apps** → **New OAuth App**.
2. Fields:
   - Application name: `Windcros Plugin Platform`
   - Homepage URL: `http://localhost:3001` (local) or your Vercel URL (prod)
   - Authorization callback URL: `http://localhost:3001/api/auth/github/callback`
3. Save. Copy the **Client ID** and **Client Secret** into your config:
   - `GITHUB_OAUTH_CLIENT_ID`
   - `GITHUB_OAUTH_CLIENT_SECRET`
4. Ensure the callback URL in the OAuth app matches `GITHUB_OAUTH_CALLBACK_URL` exactly.

---

## 2. GitHub App (repository operations)

The App performs branch/commit/PR operations server-side via installation tokens
(no personal access token needed by developers).

1. GitHub → **Settings** → **Developer settings** → **GitHub Apps** → **New GitHub App**.
2. Required configuration:
   - GitHub App name, e.g. `Windcros Plugin Bot`.
   - **Permissions** (minimum):
     - Contents: **Read and write**
     - Pull requests: **Read and write**
     - Metadata: **Read-only**
     - Checks: **Read-only** (optional, for CI display)
   - **Webhook**: Active, URL `https://<your-vercel>.vercel.app/api/webhooks/github`
     and a **Webhook secret** you generate (`openssl rand -hex 32`).
   - **Where can this GitHub App be installed?**: Only this account / the repo.
3. **Generate a private key** → downloads `.pem`. Keep it safe.
4. **Install the App** on `Samiyyan/windcros`. After installing, it shows an
   installation ID — either in the install URL (`installations/123456789`) or via
   `GET /app/installations` with an App JWT.
5. Set config:
   - `GITHUB_APP_ID`
   - `GITHUB_APP_PRIVATE_KEY` — paste the full PEM (multiline works) or base64.
   - `GITHUB_APP_INSTALLATION_ID`
   - `GITHUB_WEBHOOK_SECRET` (must match the webhook's secret)

---

## 3. Supabase

1. Run the **entire** `supabase.sql` once in the Supabase SQL Editor. It:
   - creates `profiles`, `plugin_workspaces`, `plugin_prs`, `activity`
   - enables RLS with **no client access** (all reads/writes go through the
     server's service role)
   - drops the obsolete review/submission tables (back them up first if needed)
2. Copy from **Project Settings → API**:
   - `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`
3. No admin table, no hardcoded admin. The "admin" is GitHub repo owner identity,
   decided server-side by matching the signed-in GitHub username to `GITHUB_OWNER`.

---

## 4. Application config

Set these env vars (see `.env.example` and `docs-source/ENV.md`):

```
GITHUB_OAUTH_CLIENT_ID=
GITHUB_OAUTH_CLIENT_SECRET=
GITHUB_OAUTH_CALLBACK_URL=
GITHUB_APP_ID=
GITHUB_APP_PRIVATE_KEY=
GITHUB_APP_INSTALLATION_ID=
GITHUB_WEBHOOK_SECRET=
GITHUB_OWNER=Samiyyan
GITHUB_REPO=windcros
GITHUB_BASE_BRANCH=main
SUPABASE_URL=
SUPABASE_ANON_KEY=
SUPABASE_SERVICE_ROLE_KEY=
APP_URL=
SESSION_SECRET=
NODE_ENV=development
```

---

## 5. Vercel

1. Deploy `plugins-platform/` as a Node.js project (Vercel reads `vercel.json`).
2. Add **all** the env vars above under **Project → Settings → Environment Variables**
   (especially `SUPABASE_SERVICE_ROLE_KEY`, `SESSION_SECRET`, `GITHUB_OAUTH_CLIENT_SECRET`,
   `GITHUB_APP_PRIVATE_KEY`, `GITHUB_WEBHOOK_SECRET`).
3. Set `APP_URL` to the production URL, `NODE_ENV=production`, and update
   `GITHUB_OAUTH_CALLBACK_URL` + the webhook URL to the production host.
4. Re-deploy. The portal is at `/developer`, the workspace at `/workspace`.

---

## 6. Local development

```bash
cd plugins-platform
cp .env.example .env   # fill in real values
npm install
npm run admin          # -> http://localhost:3001/developer
```

The local runner (`admin.js`) serves the developer portal, the workspace, and all
`/api/*` routes, plus rewrites OAuth redirects. Open `/developer` and sign in with
GitHub. For local OAuth, your OAuth App's callback must be the localhost URL.

---

## 7. Webhooks

- Set the webhook URL to `https://<your-vercel>.vercel.app/api/webhooks/github`.
- The handler verifies `X-Hub-Signature-256` against `GITHUB_WEBHOOK_SECRET`.
- It reacts to `push` and `pull_request` events on `Samiyyan/windcros` to update
  the `plugin_prs` mirror and mark a plugin published only after the PR is actually
  **merged** (and the catalog reflects it).
- You must enable the `push` and `pull_request` webhook events on the repo/App.

---

## 8. Test the complete workflow

With credentials configured:

1. **Sign in**: open `/developer` → Sign in with GitHub → you land on the dashboard.
2. **Create plugin**: fill the form → workspace opens with starter files.
3. **Edit + validate**: edit `manifest.json` / `main.py`; run validation; fix issues.
4. **Submit PR**: click Submit PR → backend creates branch `plugin-submissions/<id>`,
   commits files, opens a PR → you see the PR URL.
5. **Review on GitHub**: open the PR, review the diff, request changes or approve.
   **You merge it manually** (the platform never auto-merges).
6. **Webhook flips state**: after merge, the webhook marks the plugin
   `merged`/`published` (only if the merged commit contains the catalog entry).

---

## 9. What you must do manually (can't be automated here)

These require your live accounts and are NOT exercised by the implementation
until you provide the credentials / run them:

- Creating the GitHub OAuth App and GitHub App (steps 1–2 above).
- Installing the App and capturing its installation ID.
- Running `supabase.sql` in your Supabase project.
- Setting the env vars in Vercel.
- Pointing the webhook URL at your deployed handler.
- Actually reviewing + merging a submitted PR (GitHub, human).

The integration is fully code-complete and route-tested locally; the external
services (OAuth redirect, App token minting, PR creation, webhook delivery)
require the above credentials to be exercised end-to-end.