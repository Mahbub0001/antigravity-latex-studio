-- Hardening migration:
-- 1. Atomic revision bump RPC (eliminates concurrent SELECT/UPDATE lost updates)
-- 2. Strict Realtime RLS topic match (blocks extra-segment spoofing & uses PK index)

create or replace function private.bump_project_revision(p_project_id uuid)
returns bigint
language sql
security definer
set search_path = ''
as $$
  update public.collab_projects
  set cloud_revision = cloud_revision + 1,
      updated_at = now()
  where id = p_project_id
  returning cloud_revision;
$$;

revoke all on function private.bump_project_revision(uuid) from public, anon, authenticated;
grant execute on function private.bump_project_revision(uuid) to service_role;

-- Public wrapper callable only by service_role (Edge Function RPC endpoint)
create or replace function public.bump_project_revision(p_project_id uuid)
returns bigint
language sql
security definer
set search_path = ''
as $$
  select private.bump_project_revision(p_project_id);
$$;

revoke all on function public.bump_project_revision(uuid) from public, anon, authenticated;
grant execute on function public.bump_project_revision(uuid) to service_role;

drop policy if exists "collab_realtime_select" on "realtime"."messages";
create policy "collab_realtime_select"
  on "realtime"."messages"
  for select
  to authenticated
  using (
    realtime.messages.extension in ('broadcast', 'presence')
    and (select realtime.topic()) ~ '^collab:proj:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    and exists (
      select 1
      from public.collab_members m
      where m.project_id = split_part((select realtime.topic()), ':', 3)::uuid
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
    (select realtime.topic()) ~ '^collab:proj:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    and (
      (
        realtime.messages.extension = 'broadcast'
        and exists (
          select 1
          from public.collab_members m
          where m.project_id = split_part((select realtime.topic()), ':', 3)::uuid
            and m.user_id = (select auth.uid())
            and m.role in ('owner', 'editor')
        )
      )
      or (
        realtime.messages.extension = 'presence'
        and exists (
          select 1
          from public.collab_members m
          where m.project_id = split_part((select realtime.topic()), ':', 3)::uuid
            and m.user_id = (select auth.uid())
            and m.role in ('owner', 'editor', 'viewer')
        )
      )
    )
  );
