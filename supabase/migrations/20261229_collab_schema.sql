-- LaTeX Studio Collaboration Schema, Storage Buckets, and Private Realtime RLS
-- Safe for idempotent execution in Supabase PostgreSQL 17.

create extension if not exists pgcrypto;

create table if not exists public.collab_profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  username text unique not null check (username ~ '^[a-z0-9_.-]{3,32}$'),
  created_at timestamptz not null default now()
);

create table if not exists public.collab_projects (
  id uuid primary key default gen_random_uuid(),
  slug text not null,
  title text not null,
  owner_id uuid not null references public.collab_profiles(id) on delete cascade,
  doc_class text not null default 'article',
  cloud_revision bigint not null default 1,
  updated_at timestamptz not null default now()
);

create table if not exists public.collab_members (
  project_id uuid not null references public.collab_projects(id) on delete cascade,
  user_id uuid not null references public.collab_profiles(id) on delete cascade,
  role text not null check (role in ('owner', 'editor', 'viewer')),
  added_by uuid references public.collab_profiles(id) on delete set null,
  created_at timestamptz not null default now(),
  primary key (project_id, user_id)
);

create table if not exists public.collab_files (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.collab_projects(id) on delete cascade,
  path text not null,
  kind text not null check (kind in ('text', 'binary')),
  content_text text,
  yjs_state_b64 text,
  storage_path text,
  sha256 text not null,
  size_bytes integer not null default 0,
  updated_by uuid references public.collab_profiles(id) on delete set null,
  updated_at timestamptz not null default now(),
  unique (project_id, path)
);

create table if not exists public.collab_compile_cache (
  source_hash text primary key,
  storage_pdf_path text not null,
  synctex_gz_b64 text,
  page_count integer not null default 0,
  compile_time_s numeric(6, 2) not null default 0,
  created_at timestamptz not null default now()
);

create index if not exists idx_collab_projects_owner_id on public.collab_projects (owner_id);
create index if not exists idx_collab_members_user_id on public.collab_members (user_id);
create index if not exists idx_collab_files_project_id on public.collab_files (project_id);
create index if not exists idx_collab_compile_cache_created_at on public.collab_compile_cache (created_at);

create or replace function public.is_project_member(
  p_project_id uuid,
  p_user_id uuid,
  p_roles text[]
)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.collab_members m
    where m.project_id = p_project_id
      and m.user_id = p_user_id
      and m.role = any (p_roles)
  );
$$;

alter table public.collab_profiles enable row level security;
alter table public.collab_projects enable row level security;
alter table public.collab_members enable row level security;
alter table public.collab_files enable row level security;
alter table public.collab_compile_cache enable row level security;

-- Read-only authenticated policies (all writes route through collab-api service_role + RBAC)
drop policy if exists "collab_profiles_select_own" on public.collab_profiles;
create policy "collab_profiles_select_own"
  on public.collab_profiles for select to authenticated
  using (
    id = (select auth.uid())
    or exists (
      select 1
      from public.collab_members m_self
      join public.collab_members m_other on m_other.project_id = m_self.project_id
      where m_self.user_id = (select auth.uid())
        and m_other.user_id = collab_profiles.id
    )
  );

drop policy if exists "collab_projects_select_member" on public.collab_projects;
create policy "collab_projects_select_member"
  on public.collab_projects for select to authenticated
  using (public.is_project_member(id, (select auth.uid()), array['owner', 'editor', 'viewer']));

drop policy if exists "collab_members_select_member" on public.collab_members;
create policy "collab_members_select_member"
  on public.collab_members for select to authenticated
  using (public.is_project_member(project_id, (select auth.uid()), array['owner', 'editor', 'viewer']));

drop policy if exists "collab_files_select_member" on public.collab_files;
create policy "collab_files_select_member"
  on public.collab_files for select to authenticated
  using (public.is_project_member(project_id, (select auth.uid()), array['owner', 'editor', 'viewer']));

drop policy if exists "collab_compile_cache_deny_direct" on public.collab_compile_cache;
create policy "collab_compile_cache_deny_direct"
  on public.collab_compile_cache for select to authenticated
  using (false);

-- Private Storage buckets (accessed via signed/Edge Function RBAC only)
insert into storage.buckets (id, name, public, file_size_limit)
values
  ('latex-assets', 'latex-assets', false, 26214400),
  ('latex-compile-cache', 'latex-compile-cache', false, 52428800)
on conflict (id) do nothing;

-- Private Supabase Realtime channel RLS (topic format: collab:proj:<project_uuid>)
drop policy if exists "collab_realtime_select" on "realtime"."messages";
create policy "collab_realtime_select"
  on "realtime"."messages"
  for select
  to authenticated
  using (
    realtime.messages.extension in ('broadcast', 'presence')
    and (select realtime.topic()) like 'collab:proj:%'
    and exists (
      select 1
      from public.collab_members m
      where m.project_id::text = split_part((select realtime.topic()), ':', 3)
        and m.user_id = (select auth.uid())
        and m.role in ('owner', 'editor', 'viewer')
    )
  );

drop policy if exists "collab_realtime_insert" on "realtime"."messages";
create policy "collab_realtime_insert"
  on "realtime"."messages"
  for insert
  to authenticated
  with check (
    (select realtime.topic()) like 'collab:proj:%'
    and (
      (
        realtime.messages.extension = 'broadcast'
        and exists (
          select 1
          from public.collab_members m
          where m.project_id::text = split_part((select realtime.topic()), ':', 3)
            and m.user_id = (select auth.uid())
            and m.role in ('owner', 'editor')
        )
      )
      or (
        realtime.messages.extension = 'presence'
        and exists (
          select 1
          from public.collab_members m
          where m.project_id::text = split_part((select realtime.topic()), ':', 3)
            and m.user_id = (select auth.uid())
            and m.role in ('owner', 'editor', 'viewer')
        )
      )
    )
  );
