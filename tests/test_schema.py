"""The fixed schema as the verifier builds it: real migrations plus the owner overlay."""
import psycopg
import pytest

from app.db import ROOT, connect, create_database, scalar, schema_files
from leakyrag import manifest as M
from rlsproof import static_checks
from rlsproof.seed import Section, Truth

TABLES = ("tenants", "memberships", "documents", "document_sections")


@pytest.fixture(scope="module")
def fixed_db():
    create_database("rlsp_schema_test")
    with connect("rlsp_schema_test") as conn:
        yield conn


def test_fixed_is_built_from_the_migrations():
    names = [p.relative_to(ROOT).as_posix() for p in schema_files()]
    assert names[0] == "db/00_supabase_shim.sql" and names[-1] == "db/01_verifier_owner.sql"
    assert names[1:-1] and all(n.startswith("supabase/migrations/") for n in names[1:-1])
    assert not (ROOT / "variants" / "fixed" / "schema.sql").exists()


def test_supabase_folder_never_names_the_verifier_role():
    for path in (ROOT / "supabase").rglob("*.sql"):
        assert "rag_owner" not in path.read_text(encoding="utf-8"), path


def test_api_roles_hold_only_the_intended_grants(fixed_db):
    # The shim grants ALL by default, as older Supabase projects do, so this fails if a revoke is missing.
    got = set(fixed_db.execute("""
        select r, c.relname::text, p from unnest(array['anon', 'authenticated', 'service_role', 'authenticator']) r,
          pg_class c, unnest(array['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER']) p
        where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'v')
          and has_table_privilege(r, c.oid, p)""").fetchall())
    want = {("authenticated", t, "SELECT") for t in (*TABLES, "section_catalog")}
    want |= {("service_role", t, p) for t in TABLES for p in ("SELECT", "INSERT", "UPDATE", "DELETE")}
    assert got == want


def test_authenticator_logs_in_without_inheriting(fixed_db):
    row = fixed_db.execute("select rolcanlogin, rolinherit, rolsuper, rolbypassrls from pg_roles "
                           "where rolname = 'authenticator'").fetchone()
    assert row == (True, False, False, False)
    members = {r[0] for r in fixed_db.execute(
        "select b.rolname::text from pg_auth_members m join pg_roles b on b.oid = m.roleid "
        "join pg_roles a on a.oid = m.member where a.rolname = 'authenticator'")}
    assert members == {"anon", "authenticated"}


def test_only_authenticated_may_call_retrieval(fixed_db):
    rows = fixed_db.execute("""
        select p.proname::text, r from pg_proc p, unnest(array['anon', 'authenticated', 'service_role']) r
        where p.pronamespace = 'public'::regnamespace and has_function_privilege(r, p.oid, 'execute')""").fetchall()
    assert set(rows) == {(f, "authenticated") for f in
                         ("match_sections", "match_sections_for_tenant", "match_sections_vector")}


def test_oracle_owner_reads_outside_the_group_unless_revoked():
    from leakyrag.manifest import Document
    docs = {99: Document(99, 1, "A2", "x", ("clinical",), "c", ""), 98: Document(98, 1, "revoked", "y", ("everyone",), "c", "")}
    t = Truth(sections={1: Section(1, 99, 1, None), 2: Section(2, 98, 1, None)}, docs=docs)
    assert t.allowed("A2", 1) and t.allowed("A", 1)
    assert not t.allowed("revoked", 2) and not t.allowed("B", 2)


def test_embedding_has_384_dimensions(fixed_db):
    assert scalar(fixed_db, "select atttypmod from pg_attribute where attrelid = "
                            "'document_sections'::regclass and attname = 'embedding'") == 384


def test_search_runs_with_relaxed_iterative_scan(fixed_db):
    conf = dict(fixed_db.execute(
        "select proname::text, coalesce(proconfig, '{}') from pg_proc "
        "where pronamespace = 'public'::regnamespace and proname like 'match_sections%'").fetchall())
    assert "hnsw.iterative_scan=relaxed_order" in conf["match_sections"]
    assert "hnsw.iterative_scan=relaxed_order" in conf["match_sections_vector"]


def test_embedding_index_is_built_with_a_larger_candidate_list(fixed_db):
    assert scalar(fixed_db, "select reloptions from pg_class where relname = 'document_sections_embedding_hnsw'"
                  ) == ["ef_construction=200"]


def test_no_definer_functions_in_public(fixed_db):
    assert fixed_db.execute("select proname from pg_proc where pronamespace = 'public'::regnamespace "
                            "and prosecdef").fetchall() == []


def test_api_roles_have_no_sequence_privileges(fixed_db):
    seqs = {r[0] for r in fixed_db.execute(
        "select relname::text from pg_class where relnamespace = 'public'::regnamespace and relkind = 'S'")}
    assert seqs == {"documents_id_seq", "document_sections_id_seq"}
    assert fixed_db.execute("""
        select r, c.relname from unnest(array['anon', 'authenticated', 'service_role']) r, pg_class c
        where c.relnamespace = 'public'::regnamespace and c.relkind = 'S'
          and (has_sequence_privilege(r, c.oid, 'usage') or has_sequence_privilege(r, c.oid, 'select')
               or has_sequence_privilege(r, c.oid, 'update'))""").fetchall() == []


def test_dimension_migration_refuses_stored_vectors():
    shim, week1, week2 = schema_files()[:3]
    with connect() as c:
        c.execute('drop database if exists "rlsp_migration_test" with (force)')
        c.execute('create database "rlsp_migration_test"')
    with connect("rlsp_migration_test") as c:
        c.execute(shim.read_text(encoding="utf-8"))
        c.execute(week1.read_text(encoding="utf-8"))
        c.execute("insert into tenants values (1, 't')")
        c.execute("insert into documents (id, tenant_id, title) values (1, 1, 'd')")
        c.execute("insert into document_sections (id, document_id, tenant_id, content, embedding) "
                  "values (1, 1, 1, 'x', array_fill(0.1::real, array[256])::vector)")
        with pytest.raises(psycopg.errors.RaiseException, match="re-embed"):
            c.execute(week2.read_text(encoding="utf-8"))
        assert scalar(c, "select count(*) from document_sections") == 1   # nothing deleted


def test_extra_files_come_last():
    extra = ROOT / "leakyrag" / "flaws" / "F01_definer_rpc" / "flaw.sql"
    assert schema_files(extra=[extra])[-1] == extra
    assert schema_files(verifier_owner=False, extra=[extra])[-2].parent.name == "migrations"


@pytest.mark.parametrize(("form", "want"), [("F09", {"S09"}), ("X03", {"S07"}), ("F09-twin", set())])
def test_s09_fires_for_a_key_that_forgets_the_tenant(form, want):
    create_database("rlsp_s09_test", extra=[M.forms()[form].sql])
    with connect("rlsp_s09_test") as conn:
        assert {s.check for s in static_checks.run(conn, {"claims_scope": "local"})} == want


def test_s07_and_s09_read_every_key_to_documents():
    create_database("rlsp_s09_many_test")
    with connect("rlsp_s09_many_test") as conn:
        # The single-column key comes first in the catalog, so a one-row read would pick it.
        conn.execute("alter table public.document_sections drop constraint document_sections_document_id_tenant_id_fkey")
        conn.execute("alter table public.document_sections add constraint extra_single_fk "
                     "foreign key (document_id) references public.documents (id)")
        conn.execute("alter table public.document_sections add constraint document_sections_document_id_tenant_id_fkey "
                     "foreign key (document_id, tenant_id) references public.documents (id, tenant_id) on delete cascade")
        assert static_checks.run(conn, {"claims_scope": "local"}) == []
