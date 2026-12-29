-- Move security-definer membership helper out of exposed public schema and add missing FK indexes.
create schema if not exists private;
grant usage on schema private to authenticated, service_role;

create or replace function private.is_project_member(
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

revoke all on function private.is_project_member(uuid, uuid, text[]) from public, anon;
grant execute on function private.is_project_member(uuid, uuid, text[]) to authenticated, service_role;

drop policy if exists "collab_projects_select_member" on public.collab_projects;
create policy "collab_projects_select_member"
  on public.collab_projects for select to authenticated
  using (private.is_project_member(id, (select auth.uid()), array['owner', 'editor', 'viewer']));

drop policy if exists "collab_members_select_member" on public.collab_members;
create policy "collab_members_select_member"
  on public.collab_members for select to authenticated
  using (private.is_project_member(project_id, (select auth.uid()), array['owner', 'editor', 'viewer']));

drop policy if exists "collab_files_select_member" on public.collab_files;
create policy "collab_files_select_member"
  on public.collab_files for select to authenticated
  using (private.is_project_member(project_id, (select auth.uid()), array['owner', 'editor', 'viewer']));

drop function if exists public.is_project_member(uuid, uuid, text[]);

create index if not exists idx_collab_files_updated_by on public.collab_files (updated_by);
create index if not exists idx_collab_members_added_by on public.collab_members (added_by);
