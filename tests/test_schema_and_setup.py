from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATION = REPO_ROOT / "supabase" / "migrations" / "20261229_collab_schema.sql"
SEC_MIGRATION = REPO_ROOT / "supabase" / "migrations" / "20261229_collab_security_indexes.sql"


def test_collab_migration_exists_and_enforces_rls():
    assert MIGRATION.exists(), f"Missing migration file: {MIGRATION}"
    assert SEC_MIGRATION.exists(), f"Missing security migration file: {SEC_MIGRATION}"
    sql = MIGRATION.read_text(encoding="utf-8").lower()
    sec_sql = SEC_MIGRATION.read_text(encoding="utf-8").lower()

    for table in (
        "collab_profiles",
        "collab_projects",
        "collab_members",
        "collab_files",
        "collab_compile_cache",
    ):
        assert f"create table if not exists public.{table}" in sql
        assert f"alter table public.{table} enable row level security" in sql

    assert "alter table realtime.messages enable row level security" not in sql
    assert 'on "realtime"."messages"' in sql or "on realtime.messages" in sql
    assert "collab_realtime_select" in sql
    assert "collab_realtime_insert" in sql
    assert "'owner', 'editor'" in sql
    assert "'latex-assets'" in sql
    assert "'latex-compile-cache'" in sql
    assert "private.is_project_member" in sec_sql
    assert "drop function if exists public.is_project_member" in sec_sql
