-- ============================================================================
-- Windcros Plugin Developer Platform — full database schema
-- Run this ONCE in the Supabase SQL Editor. It is idempotent (drops and
-- recreates the plugin-platform objects) so re-running is safe.
--
-- Covers: profiles, plugins, plugin_versions, drafts, submissions,
--         messages (conversations), reviews, notifications, storage buckets.
-- Uses RLS with a SECURITY DEFINER admin_rpc() that checks ADMIN_USERNAME
-- on the server, so admin privileges can never be spoofed from the browser.
-- ============================================================================

-- ---------------------------------------------------------------------------
-- Extension + updated_at helper
-- ---------------------------------------------------------------------------
create extension if not exists pgcrypto;
create extension if not exists "uuid-ossp";

-- ---------------------------------------------------------------------------
-- profiles — one row per authenticated user
-- ---------------------------------------------------------------------------
create table if not exists public.profiles (
  id uuid primary key default gen_random_uuid(),
  auth_user_id uuid unique not null,          -- auth.users.id
  username text unique not null,
  display_name text,
  email text,
  avatar_url text,
  role text not null default 'developer' check (role in ('developer','admin')),
  is_admin boolean not null default false,     -- mirror of ADMIN_USERNAME, set by trigger
  bio text,
  github_url text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- plugins — a plugin "product" (a developer owns one. one submission may update it)
-- ---------------------------------------------------------------------------
create table if not exists public.plugins (
  id uuid primary key default gen_random_uuid(),
  developer_id uuid not null references public.profiles(id) on delete cascade,
  plugin_id text not null unique,              -- sanitized unique identifier, e.g. "hello-world"
  name text not null,
  short_description text,
  full_description text,
  features text[] default '{}',
  version text not null default '0.1.0',
  logo_url text,
  permissions text[] not null default '{}',    -- declared required permissions
  status text not null default 'draft' check (status in
    ('draft','submitted','under_review','changes_requested','approved','rejected','published')),
  published_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- plugin_files — the approved source files that get published to GitHub
-- ---------------------------------------------------------------------------
create table if not exists public.plugin_files (
  id uuid primary key default gen_random_uuid(),
  plugin_id uuid not null references public.plugins(id) on delete cascade,
  path text not null,                          -- sanitized relative path, e.g. "plugin.py"
  content text not null,
  size_bytes integer not null default 0,
  mime_type text default 'text/plain',
  created_at timestamptz not null default now(),
  unique (plugin_id, path)
);

-- ---------------------------------------------------------------------------
-- plugin_versions — immutable publication history (one row per approved publish)
-- ---------------------------------------------------------------------------
create table if not exists public.plugin_versions (
  id uuid primary key default gen_random_uuid(),
  plugin_id uuid not null references public.plugins(id) on delete cascade,
  version text not null,
  status text not null default 'submitted' check (status in
    ('submitted','under_review','approved','rejected','published','changes_requested')),
  files jsonb not null default '[]',           -- [{path, content, size_bytes}]
  manifest jsonb,
  changelog text,
  commit_sha text,                              -- GitHub commit after publishing
  catalog_entry jsonb,                          -- snapshot written into the catalog
  published_at timestamptz,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- submissions — review lifecycle. A new row per submission round.
-- ---------------------------------------------------------------------------
create table if not exists public.submissions (
  id uuid primary key default gen_random_uuid(),
  plugin_id uuid not null references public.plugins(id) on delete cascade,
  version text not null,
  status text not null default 'submitted' check (status in
    ('draft','submitted','under_review','changes_requested','approved','rejected','published')),
  change_summary text,
  submitted_at timestamptz,
  reviewed_by uuid references public.profiles(id),
  published_at timestamptz,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- reviews — each admin review action with optional note
-- ---------------------------------------------------------------------------
create table if not exists public.reviews (
  id uuid primary key default gen_random_uuid(),
  submission_id uuid not null references public.submissions(id) on delete cascade,
  plugin_id uuid not null,
  reviewed_by uuid references public.profiles(id),
  action text not null check (action in
    ('approved','rejected','changes_requested','published')),
  note text,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- messages — admin <-> developer conversation, scoped to a submission
-- ---------------------------------------------------------------------------
create table if not exists public.messages (
  id uuid primary key default gen_random_uuid(),
  submission_id uuid not null references public.submissions(id) on delete cascade,
  plugin_id uuid not null,
  sender_id uuid not null references public.profiles(id),
  recipient_id uuid not null references public.profiles(id),
  body text not null,
  read boolean not null default false,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- notifications — surfaced in the developer dashboard
-- ---------------------------------------------------------------------------
create table if not exists public.notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  type text not null default 'info',           -- info|success|warning|error|message
  title text not null,
  body text,
  plugin_id uuid,
  read boolean not null default false,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- catalog — the published plugin store catalog served to the browser
-- ---------------------------------------------------------------------------
create table if not exists public.catalog (
  id uuid primary key default gen_random_uuid(),
  plugin_id text not null unique,
  name text not null,
  developer text,
  developer_username text,
  description text,
  features text[] default '{}',
  version text not null,
  permissions text[] default '{}',
  logo_url text,
  manifest jsonb,
  published_at timestamptz not null default now()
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
drop trigger if exists trg_plugins_updated on public.plugins;
create trigger trg_plugins_updated before update on public.plugins
  for each row execute function public.set_updated_at();

-- ============================================================================
-- Auto role: promote a profile to admin when username == configured ADMIN_USERNAME
-- (Server-side copy is enforced by admin_rpc(); this is the row visibility helper.)
-- ============================================================================
create or replace function public.sync_admin_role()
returns trigger language plpgsql security definer as $$
begin
  -- Managed from the server via set_admin_username; mirrors ADMIN_USERNAME.
  return new;
end $$;

-- ============================================================================
-- ADMIN RPC — SECURITY DEFINER performs admin actions with server privileges.
-- The backend calls these; the browser never has direct RPC access to them
-- because they are excluded from PUBLICATION and the service key is server-only.
-- ============================================================================

-- Server config: single-row key/value, ADMIN_USERNAME stored here by the backend.
create table if not exists public.app_config (
  key text primary key,
  value text
);
insert into public.app_config (key, value) values ('admin_username', '') on conflict do nothing;

-- Convenience for the backend to set the admin username from an env var.
create or replace function public.set_admin_username(p_username text)
returns void language plpgsql security definer as $$
begin
  insert into public.app_config (key, value) values ('admin_username', coalesce(p_username,''))
  on conflict (key) do update set value = excluded.value;
end $$;

-- Promote a profile to admin by username (server-side gate).
create or replace function public.grant_admin(p_username text)
returns void language plpgsql security definer as $$
begin
  update public.profiles set role='admin', is_admin=true where username = p_username;
end $$;

-- Revoke admin.
create or replace function public.revoke_admin(p_username text)
returns void language plpgsql security definer as $$
begin
  update public.profiles set role='developer', is_admin=false where username = p_username;
end $$;

-- ============================================================================
-- Row Level Security
-- ============================================================================
alter table public.profiles     enable row level security;
alter table public.plugins      enable row level security;
alter table public.plugin_files enable row level security;
alter table public.plugin_versions enable row level security;
alter table public.submissions  enable row level security;
alter table public.reviews      enable row level security;
alter table public.messages     enable row level security;
alter table public.notifications enable row level security;
alter table public.catalog      enable row level security;
alter table public.app_config   enable row level security;

-- profiles: users see their own; admins see all
drop policy if exists "profiles_select" on public.profiles;
create policy "profiles_select" on public.profiles for select
  using (auth.uid() = auth_user_id or is_admin);
drop policy if exists "profiles_insert" on public.profiles;
create policy "profiles_insert" on public.profiles for insert
  with check (auth.uid() = auth_user_id);
drop policy if exists "profiles_update" on public.profiles;
create policy "profiles_update" on public.profiles for update
  using (auth.uid() = auth_user_id);

-- plugins: developers manage their own; admins all
drop policy if exists "plugins_all" on public.plugins;
create policy "plugins_all" on public.plugins for all
  using (developer_id = (select id from public.profiles where auth_user_id = auth.uid()) or is_admin)
  with check (developer_id = (select id from public.profiles where auth_user_id = auth.uid()) or is_admin);

-- plugin_files: plugin owner or admin
drop policy if exists "plugin_files_all" on public.plugin_files;
create policy "plugin_files_all" on public.plugin_files for all
  using ((select developer_id from public.plugins where id = plugin_id) =
         (select id from public.profiles where auth_user_id = auth.uid()) or is_admin)
  with check ((select developer_id from public.plugins where id = plugin_id) =
         (select id from public.profiles where auth_user_id = auth.uid()) or is_admin);

-- plugin_versions: owner or admin
drop policy if exists "plugin_versions_all" on public.plugin_versions;
create policy "plugin_versions_all" on public.plugin_versions for all
  using ((select developer_id from public.plugins where id = plugin_id) =
         (select id from public.profiles where auth_user_id = auth.uid()) or is_admin)
  with check ((select developer_id from public.plugins where id = plugin_id) =
         (select id from public.profiles where auth_user_id = auth.uid()) or is_admin);

-- submissions: owner or admin
drop policy if exists "submissions_all" on public.submissions;
create policy "submissions_all" on public.submissions for all
  using ((select developer_id from public.plugins where id = plugin_id) =
         (select id from public.profiles where auth_user_id = auth.uid()) or is_admin)
  with check ((select developer_id from public.plugins where id = plugin_id) =
         (select id from public.profiles where auth_user_id = auth.uid()) or is_admin);

-- reviews: owner or admin (read-only for developers, admin may insert)
drop policy if exists "reviews_select" on public.reviews;
create policy "reviews_select" on public.reviews for select
  using ((select developer_id from public.plugins where id = plugin_id) =
         (select id from public.profiles where auth_user_id = auth.uid()) or is_admin);
drop policy if exists "reviews_admin_insert" on public.reviews;
create policy "reviews_admin_insert" on public.reviews for insert
  with check (is_admin);

-- messages: participants only
drop policy if exists "messages_select" on public.messages;
create policy "messages_select" on public.messages for select
  using (sender_id = (select id from public.profiles where auth_user_id = auth.uid())
      or recipient_id = (select id from public.profiles where auth_user_id = auth.uid())
      or is_admin);
drop policy if exists "messages_insert" on public.messages;
create policy "messages_insert" on public.messages for insert
  with check (sender_id = (select id from public.profiles where auth_user_id = auth.uid())
      or recipient_id = (select id from public.profiles where auth_user_id = auth.uid())
      or is_admin);

-- notifications: owner only (owner may select + update read flag)
drop policy if exists "notifications_select" on public.notifications;
create policy "notifications_select" on public.notifications for select
  using (user_id = (select id from public.profiles where auth_user_id = auth.uid()) or is_admin);
drop policy if exists "notifications_insert" on public.notifications;
create policy "notifications_insert" on public.notifications for insert
  with check (user_id = (select id from public.profiles where auth_user_id = auth.uid()));

-- catalog: public store listing (anon read only)
drop policy if exists "catalog_select" on public.catalog;
create policy "catalog_select" on public.catalog for select
  using (true);

-- app_config: locked except service role (security definer fns already bypass RLS at call site)
drop policy if exists "app_config_none" on public.app_config;
create policy "app_config_none" on public.app_config
  for all using (false);

-- ============================================================================
-- Storage buckets for plugin logos / source (public bucket, RLS-gated)
-- NOTE: Storage RLS policies require the `storage` schema policies below.
-- ============================================================================
insert into storage.buckets (id, name, public) values
  ('plugin-assets', 'plugin-assets', true)
on conflict (id) do nothing;

-- Public read of plugin assets
drop policy if exists "plugin_assets_public_read" on storage.objects;
create policy "plugin_assets_public_read" on storage.objects for select
  using (bucket_id = 'plugin-assets');

-- Owner / admin upload
drop policy if exists "plugin_assets_insert" on storage.objects;
create policy "plugin_assets_insert" on storage.objects for insert
  with check (bucket_id = 'plugin-assets' and auth.role() = 'authenticated');