"""The fixed schema as the verifier builds it: real migrations plus the owner overlay."""
import pytest

from app.db import ROOT, connect, create_database, schema_files
from rlsproof import seed as seed_module
from rlsproof.seed import Section, Truth

TABLES = ("tenants", "memberships", "documents", "document_sections")


@pytest.fixture(scope="module")
def fixed_db():
    create_database("fixed", "rlsp_schema_test")
    with connect("rlsp_schema_test") as conn:
        yield conn


def test_fixed_is_built_from_the_migrations():
    names = [p.relative_to(ROOT).as_posix() for p in schema_files("fixed")]
    assert names[0] == "db/00_supabase_shim.sql" and names[-1] == "db/01_verifier_owner.sql"
    assert names[1:-1] and all(n.startswith("supabase/migrations/") for n in names[1:-1])
    assert not (ROOT / "variants" / "fixed" / "schema.sql").exists()


def test_supabase_folder_never_names_the_verifier_role():
    for path in (ROOT / "supabase").rglob("*.sql"):
        assert "rag_owner" not in path.read_text(encoding="utf-8"), path


def test_api_roles_hold_only_the_intended_grants(fixed_db):
    # The shim grants ALL by default, as older Supabase projects do, so this fails if a revoke is missing.
    got = set(fixed_db.execute("""
        select r, c.relname::text, p from unnest(array['anon', 'authenticated', 'service_role']) r,
          pg_class c, unnest(array['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER']) p
        where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'v')
          and has_table_privilege(r, c.oid, p)""").fetchall())
    want = {("authenticated", t, "SELECT") for t in (*TABLES, "section_catalog")}
    want |= {("service_role", t, p) for t in TABLES for p in ("SELECT", "INSERT", "UPDATE", "DELETE")}
    assert got == want


def test_only_authenticated_may_call_retrieval(fixed_db):
    rows = fixed_db.execute("""
        select p.proname::text, r from pg_proc p, unnest(array['anon', 'authenticated', 'service_role']) r
        where p.pronamespace = 'public'::regnamespace and has_function_privilege(r, p.oid, 'execute')""").fetchall()
    assert set(rows) == {(f, "authenticated") for f in
                         ("match_sections", "match_sections_for_tenant", "match_sections_vector")}


def test_oracle_owner_reads_outside_the_group_unless_revoked(monkeypatch):
    docs = [(99, 1, "amir", "x", ["clinical"], ""), (98, 1, "rita", "y", ["everyone"], "")]
    monkeypatch.setattr(seed_module, "DOCUMENTS", docs)
    t = Truth(sections={1: Section(1, 99, 1, None), 2: Section(2, 98, 1, None)})
    assert t.allowed("amir", 1) and t.allowed("alice", 1)
    assert not t.allowed("rita", 2) and not t.allowed("bob", 2)
