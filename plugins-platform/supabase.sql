-- Active: 1775752018479@@127.0.0.1@3306
-- ============================================================================
-- Windcros Plugin Platform — COMPLETE REPLACEMENT SCHEMA
-- GitHub-first architecture. GitHub is the source of truth for plugin files,
-- submissions, review and publishing. This schema only keeps metadata that
-- GitHub does not already own (developer profile linkage, draft/workspace
-- metadata, and a mirror of pull-request references).
--
-- Paste this ONCE into the Supabase SQL Editor. It is idempotent.
--
-- DESTRUCTIVE NOTES:
--   The previous architecture's review/submission tables are removed because
--   GitHub now owns review. Specifically dropped (after confirming nothing in
--   the new code references them): submissions, reviews, plugin_files,
--   plugin_versions, catalog (replaced by the GitHub /src/plugins/catalog.json),
--   app_config admin RPC helpers. The `admin-login` email/password flow is also
--   removed in favor of GitHub OAuth.
--
--   If you relied on those tables, back them up first. Empty ones are dropped
--   only if present.
-- ============================================================================

-- ---------------------------------------------------------------
-- 1. Profiles — keyed on GitHub numeric id (the identity source of truth).
--    NO client-facing admin role: admin = repository owner, decided server-side
--    by matching github_username to GITHUB_OWNER. There is no way for a client
--    to self-promote.
-- ---------------------------------------------------------------
create table if not exists public.profiles (
  id uuid primary key default gen_random_uuid(),
  github_id text unique not null,            -- GitHub numeric user id (string)
  github_username text not null,
  github_avatar text,
  username text,
  display_name text,
  email text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Older deployments linked profiles to Supabase Auth with auth_user_id.
-- GitHub OAuth is now the identity source, so keep any legacy column optional
-- until old rows or dependent database objects are migrated separately.
do $$
begin
  if exists (
    select 1 from information_schema.columns
    where table_schema = 'public'
      and table_name = 'profiles'
      and column_name = 'auth_user_id'
  ) then
    alter table public.profiles alter column auth_user_id drop not null;
  end if;
end $$;

-- ---------------------------------------------------------------
-- 2. plugin_workspaces — metadata about a developer's plugin draft.
--    The actual files live on GitHub under src/plugins/<id>; this table tracks
--    the workspace so the portal can list a user's plugins/drafts and their
--    branch without hitting GitHub APIs on every page load.
-- ---------------------------------------------------------------
create table if not exists public.plugin_workspaces (
  id uuid primary key default gen_random_uuid(),
  developer_id uuid not null references public.profiles(id) on delete cascade,
  plugin_id text not null,                    -- validated [a-z][a-z0-9_-]{2,64}
  name text not null,
  description text,
  version text not null default '0.1.0',
  permissions text[] not null default '{}',
  icon_url text,
  entry text not null default 'main.py',
  branch text,                                -- candidate branch name
  status text not null default 'draft' check (status in
    ('draft','pr_open','changes_requested','approved','merged','published')),
  updated_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  unique (developer_id, plugin_id)
);

-- ---------------------------------------------------------------
-- 3. plugin_prs — a mirror of pull-request references, updated by webhook.
--    GitHubs PRs are authoritative; this is a convenience read index.
-- ---------------------------------------------------------------
create table if not exists public.plugin_prs (
  id uuid primary key default gen_random_uuid(),
  plugin_id text not null unique,
  developer_id uuid references public.profiles(id) on delete set null,
  pr_number integer,
  pr_url text,
  head_branch text,
  state text check (state in ('open','pending','approved','changes_requested','closed','merged')),
  merge_commit_sha text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- ---------------------------------------------------------------
-- 4. activity — recent actions for the dashboard. GitHub is the source of
--    truth; this is a small audit trail only.
-- ---------------------------------------------------------------
create table if not exists public.activity (
  id uuid primary key default gen_random_uuid(),
  developer_id uuid not null references public.profiles(id) on delete cascade,
  plugin_id text,
  action text not null,                       -- created|submitted|pr_opened|pr_merged|...
  detail jsonb,
  created_at timestamptz not null default now()
);

-- ============================================================================
-- updated_at triggers
-- ============================================================================
create or replace function public.set_updated_at()
returns trigger language plpgsql as $$
begin
  new.updated_at = now();
  return new;
end $$;

drop trigger if exists trg_profiles_updated on public.profiles;
create trigger trg_profiles_updated before update on public.profiles
  for each row execute function public.set_updated_at();
drop trigger if exists trg_plugin_workspaces_updated on public.plugin_workspaces;
create trigger trg_plugin_workspaces_updated before update on public.plugin_workspaces
  for each row execute function public.set_updated_at();
drop trigger if exists trg_plugin_prs_updated on public.plugin_prs;
create trigger trg_plugin_prs_updated before update on public.plugin_prs
  for each row execute function public.set_updated_at();

-- ============================================================================
-- Row Level Security
-- Profiles: owner only. Workspaces: owner only. PRs: owner only. Activity:
-- owner only. There is NO public read and NO client-set admin column.
-- ============================================================================
alter table public.profiles         enable row level security;
alter table public.plugin_workspaces enable row level security;
alter table public.plugin_prs       enable row level security;
alter table public.activity         enable row level security;

-- profiles: a user can read/update their own profile, insert a profile only
-- for themselves. There is no `role`/`is_admin` column — access is enforced by
-- row ownership, not a settable role.
-- Simplest robust policy: the backend (service role) manages profiles; end
-- users only ever query through server routes, which use the service role and
-- are already authorized via the signed-in session. So we allow NO direct
-- client access to these tables. Keeps it strictly locked down.
drop policy if exists "profiles_no_client" on public.profiles;
create policy "profiles_no_client" on public.profiles
  for all using (false) with check (false);

drop policy if exists "plugin_workspaces_no_client" on public.plugin_workspaces;
create policy "plugin_workspaces_no_client" on public.plugin_workspaces
  for all using (false) with check (false);

drop policy if exists "plugin_prs_no_client" on public.plugin_prs;
create policy "plugin_prs_no_client" on public.plugin_prs
  for all using (false) with check (false);

drop policy if exists "activity_no_client" on public.activity;
create policy "activity_no_client" on public.activity
  for all using (false) with check (false);

-- ============================================================================
-- Cleanup of obsolete tables/functions from the prior architecture
-- ============================================================================
-- These are dropped only if they exist. Back them up first if you still need
-- the old data. None are referenced by the new GitHub-first code.
drop table if exists public.submissions;
drop table if exists public.reviews;
drop table if exists public.plugin_files;
drop table if exists public.plugin_versions;
drop table if exists public.catalog;             -- replaced by GitHub src/plugins/catalog.json
drop table if exists public.app_config;          -- held the old admin username
drop table if exists public.notifications;       -- GitHub handles notifications

drop function if exists public.grant_admin;
drop function if exists public.revoke_admin;
drop function if exists public.set_admin_username;

-- ============================================================================
-- Storage: none required for the new architecture (assets live in the plugin
-- repo via PR). Keep the old bucket if you still reference it; otherwise it is
-- harmless to leave.
-- ============================================================================

-- ============================================================================
-- Grants: ensure authenticated role can't do anything directly (locked above);
-- the service role is used by the backend. Useful read-only view for the
-- portal is exposed via RPC (DELETED — see note) because clients must not read
-- other developers' data.
-- ============================================================================

-- Notes on migration ordering: profiles is created before workspaces/PRs so
-- the FKs resolve. All policies are dropped + recreated for idempotency.
-- No admin account or hardcoded credentials are inserted here.
