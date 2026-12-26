# Environment Variables Reference

Complete reference for every environment variable in the Windcros Plugin Platform.
Placeholders live in `.env.example`. Real values go in your local `.env` and in
Vercel (Project → Settings → Environment Variables).

Legend:
- **Req** — Required: `Y` = you must set it for that environment to work.
- **Secret** — `S` = never ship to the browser; server-process env only.
- **Env** — **L**ocal or **P**roduction context where it matters.

## GitHub OAuth (developer sign-in)

| Variable | What it does | Req | Where to get it | Where to set | Secret | Env |
| --- | --- | --- | --- | --- | --- | --- |
| `GITHUB_OAUTH_CLIENT_ID` | Public client id for GitHub OAuth sign-in | Y | GitHub → Settings → Developer settings → OAuth Apps | `.env` / Vercel | N (public) | L, P |
| `GITHUB_OAUTH_CLIENT_SECRET` | Verifies OAuth exchange; matches a callback | Y | Same OAuth App page | `.env` / Vercel | **S** | L, P |
| `GITHUB_OAUTH_CALLBACK_URL` | Where GitHub sends the OAuth code | Y | You construct it | `.env` / Vercel | N | L, P |

Local callback: `http://localhost:3001/api/auth/github/callback`
Production callback: `https://<your-app>.vercel.app/api/auth/github/callback`

## GitHub App (repository ops: branches, commits, PRs)

| Variable | What it does | Req | Where to get it | Where to set | Secret | Env |
| --- | --- | --- | --- | --- | --- | --- |
| `GITHUB_APP_ID` | Identifies the App to GitHub | Y | GitHub → Developer settings → GitHub Apps | `.env` / Vercel | N | L, P |
| `GITHUB_APP_PRIVATE_KEY` | Signs App JWTs to mint installation tokens | Y | "Generate a private key" in the App | `.env` / Vercel | **S** | L, P |
| `GITHUB_APP_INSTALLATION_ID` | Which install (i.e. which repo's install) to act on | Y | Install the App on the repo, read the URL | `.env` / Vercel | N | L, P |
| `GITHUB_WEBHOOK_SECRET` | Validates `X-Hub-Signature-256` on webhook calls | Y | You generate it | `.env` / Vercel | **S** | L, P |

## Repository

| Variable | What it does | Req | Where to get it | Where to set | Secret | Env |
| --- | --- | --- | --- | --- | --- | --- |
| `GITHUB_OWNER` | Repo owner login (admin identity) | Y | Your GitHub username | `.env` / Vercel | N | L, P |
| `GITHUB_REPO` | Repo name | Y | Your repo name | `.env` / Vercel | N | L, P |
| `GITHUB_BASE_BRANCH` | Target branch for PRs | N (default `main`) | — | — | N | L, P |

## Supabase

| Variable | What it does | Req | Where to get it | Where to set | Secret | Env |
| --- | --- | --- | --- | --- | --- | --- |
| `SUPABASE_URL` | Supabase project URL | Y | Project Settings → API | `.env` / Vercel | N | L, P |
| `SUPABASE_ANON_KEY` | Public key for the project | Y | Project Settings → API | `.env` / Vercel | N | L, P |
| `SUPABASE_SERVICE_ROLE_KEY` | Bypasses RLS for server ops | Y | Project Settings → API (service_role) | `.env` / Vercel | **S** | L, P |

## Application

| Variable | What it does | Req | Where to get it | Where to set | Secret | Env |
| --- | --- | --- | --- | --- | --- | --- |
| `APP_URL` | Public origin (used for OAuth redirect + links) | Y | Your domain / Vercel URL | `.env` / Vercel | N | L, P |
| `SESSION_SECRET` | Signs the session cookie | Y | `openssl rand -hex 32` | `.env` / Vercel | **S** | L, P |
| `NODE_ENV` | `development`/`production` (Secure cookie) | Y | — | `.env` / Vercel | N | L, P |

## Optional tuning

| Variable | What it does | Req | Where to set | Secret | Env |
| --- | --- | --- | --- | --- | --- |
| `SESSION_TTL_SECONDS` | Session lifetime (default 7 days) | N | `.env` / Vercel | N | L, P |
| `GITHUB_OAUTH_SCOPES` | GitHub OAuth scopes (`read:user` default) | N | `.env` / Vercel | N | L |
| `PORT` | Local runner port (default 3001) | N | `.env` (local only) | N | L |

## Rules
- Never put real secrets in `.env.example` (it ships to the repo).
- `SUPABASE_SERVICE_ROLE_KEY`, `SESSION_SECRET`, `GITHUB_OAUTH_CLIENT_SECRET`,
  `GITHUB_APP_PRIVATE_KEY`, `GITHUB_WEBHOOK_SECRET` are server-only.
- The browser never reads any of these; the frontend loads config from
  `/api/auth/github/me` (identity) and `/api/store` (catalog), both server-rendered.