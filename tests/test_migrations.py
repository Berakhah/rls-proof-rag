"""--migrations DIR: the caller's own migrations, checked against the CLAUDE.md §6 contract (spec §1)."""
import shutil
from pathlib import Path

import pytest

from app.db import connect, create_database
from rlsproof import contract, run

FIXED = Path(__file__).resolve().parent.parent / "supabase" / "migrations"
F01 = Path(__file__).resolve().parent.parent / "leakyrag" / "flaws" / "F01_definer_rpc" / "flaw.sql"


def _copy_fixed(dst: Path) -> Path:
    dst.mkdir()
    for f in FIXED.glob("*.sql"):
        shutil.copy(f, dst / f.name)
    return dst


def test_contract_names_every_missing_object(tmp_path):
    mig = tmp_path / "m"
    mig.mkdir()
    (mig / "001_tenants.sql").write_text("create table public.tenants (id bigint primary key, name text);\n")
    create_database("rlsp_contract_test", verifier_owner=False, migrations=mig)
    with connect("rlsp_contract_test") as c:
        missing = contract.check(c)
    assert "public.documents.acl_groups" in missing
    assert "public.document_sections.embedding" in missing
    assert "function public.match_sections(vector, text, integer)" in missing
    assert not any(m.startswith("public.tenants.") for m in missing)


_OFF_CONTRACT = """
create extension if not exists vector with schema extensions;
create table public.tenants (id bigint primary key, name text);
create table public.memberships (user_id uuid, tenant_id bigint, group_ids text[]);
create table public.documents (id bigint primary key, tenant_id bigint, owner_id uuid, title text, acl_groups text[]);
create table public.document_sections (id bigint primary key, document_id bigint, tenant_id bigint,
  content text, embedding extensions.vector(1536), fts tsvector);
create function public.match_sections(q extensions.vector, t text) returns setof public.document_sections
  language sql stable as $$ select * from public.document_sections $$;
"""


def test_contract_rejects_wrong_dimension_and_signature(tmp_path):
    mig = tmp_path / "m"
    mig.mkdir()
    (mig / "001_schema.sql").write_text(_OFF_CONTRACT)
    create_database("rlsp_contract_test", verifier_owner=False, migrations=mig)
    with connect("rlsp_contract_test") as c:
        missing = contract.check(c)
    assert missing == ["public.document_sections.embedding as vector(384) (found vector(1536))",
                       "function public.match_sections(vector, text, integer)"]


def test_contract_passes_on_the_fixed_migrations():
    create_database("rlsp_contract_test", verifier_owner=False, migrations=FIXED)
    with connect("rlsp_contract_test") as c:
        assert contract.check(c) == []


@pytest.mark.parametrize("argv", [[], ["--variant", "fixed", "--migrations", "x"]])
def test_neither_or_both_targets_exit_4(argv):
    with pytest.raises(SystemExit) as e:
        run.main([*argv, "--probes-per-path", "0", "--out", "unused"])
    assert e.value.code == 4


def test_a_failing_migration_is_named(tmp_path, capsys):
    mig = tmp_path / "m"
    mig.mkdir()
    (mig / "001_bad.sql").write_text("select * from no_such_table;\n")
    with pytest.raises(SystemExit) as e:
        run.main(["--migrations", str(mig), "--probes-per-path", "0", "--out", str(tmp_path / "out")])
    assert e.value.code == 4 and "001_bad.sql" in capsys.readouterr().err


def test_a_schema_off_contract_exits_4_and_lists_it(tmp_path, capsys):
    mig = tmp_path / "m"
    mig.mkdir()
    (mig / "001_tenants.sql").write_text("create table public.tenants (id bigint primary key, name text);\n")
    with pytest.raises(SystemExit) as e:
        run.main(["--migrations", str(mig), "--probes-per-path", "0", "--out", str(tmp_path / "out")])
    err = capsys.readouterr().err
    assert e.value.code == 4 and "public.memberships.group_ids" in err and "match_sections" in err


def test_fixed_migrations_are_clean(tmp_path):
    r = run.run("migrations", 0, False, tmp_path / "out", migrations=FIXED)
    assert r["variant"] == "migrations" and r["findings"] == [] and run.exit_code(r) == 0


def test_f01_added_as_a_migration_leaks(tmp_path):
    mig = _copy_fixed(tmp_path / "m")
    shutil.copy(F01, mig / "99999999999999_f01.sql")   # copied at test time: no flaw SQL is committed here (D6)
    r = run.run("migrations", 0, False, tmp_path / "out", migrations=mig)
    assert "F-RPC-BYPASS" in {f["id"] for f in r["findings"]} and run.exit_code(r) == 1


def test_a_hidden_retrieval_rpc_exits_4(tmp_path, capsys):
    mig = _copy_fixed(tmp_path / "m")
    (mig / "99999999999999_hide.sql").write_text(
        "revoke execute on function public.match_sections(extensions.vector, text, int) "
        "from anon, authenticated, public;\n")
    with pytest.raises(SystemExit) as e:
        run.main(["--migrations", str(mig), "--probes-per-path", "0", "--out", str(tmp_path / "out")])
    assert e.value.code == 4 and "rpc:public.match_sections" in capsys.readouterr().err


RENAMES = {"memberships_own": "m_own_x", "tenants_member": "t_member_x",
           "documents_read": "d_read_x", "sections_read": "s_read_x"}


def _renamed(dst: Path) -> Path:
    mig = _copy_fixed(dst)
    for f in mig.glob("*.sql"):
        text = f.read_text(encoding="utf-8")
        for old, new in RENAMES.items():
            text = text.replace(old, new)
        f.write_text(text, encoding="utf-8")
    return mig


def test_overlay_adds_rag_owner_to_renamed_policies(tmp_path):
    run.build_from_migrations("rlsp_overlay_test", _renamed(tmp_path / "m"))
    with connect("rlsp_overlay_test") as c:
        rows = c.execute("select policyname, roles::text[] from pg_policies where schemaname = 'public' "
                         "and tablename in ('tenants', 'memberships', 'documents', 'document_sections')").fetchall()
    assert {p for p, _ in rows} == set(RENAMES.values())
    assert all("rag_owner" in roles for _, roles in rows)


def test_renamed_policies_are_clean(tmp_path):
    r = run.run("migrations", 0, False, tmp_path / "out", migrations=_renamed(tmp_path / "m"))
    assert r["findings"] == [] and run.exit_code(r) == 0
