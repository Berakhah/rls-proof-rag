"""Discovery reads the catalog: which objects are paths, which are listed but not probed."""
from pathlib import Path as FsPath

import pytest

from app.db import connect, create_database
from rlsproof.discover import discover, exposed_schemas

FIXTURE = FsPath(__file__).parent / "fixtures" / "discover_scratch.sql"
DB = "rlsp_discover_test"


@pytest.fixture(scope="module")
def found():
    create_database(DB, extra=[FIXTURE])
    conn = connect(DB)
    yield discover(conn)
    conn.close()


def test_finds_the_fixed_paths(found):
    names = {p.name for p in found.paths}
    assert {"table:public.document_sections", "rpc:public.match_sections",
            "rpc:public.match_sections_for_tenant", "rpc:public.match_sections_vector"} <= names


def test_follows_views_built_on_views(found):
    names = {p.name for p in found.paths}
    assert {"view:public.v_sections", "view:public.v_on_view"} <= names


def test_classifies_the_rest(found):
    assert "public.count_helper" in found.ignored
    assert "public.by_uuid" in found.unprobed
    assert "public.hidden_search" in found.not_exposed
    assert "rpc:public.hidden_search" not in {p.name for p in found.paths}


def test_column_only_grant_is_unprobed_not_unexposed(found):
    assert "public.v_cols_only" in found.unprobed
    assert "public.v_cols_only" not in found.not_exposed


def test_text_tenant_function_is_discovered(found):
    assert "rpc:public.by_text_tenant" in {p.name for p in found.paths}


def test_non_set_returning_function_is_ignored(found):
    assert "public.match_count_one" in found.ignored


def test_other_tables_are_listed_not_probed(found):
    assert "public.documents" in found.not_exposed
    assert "table:public.documents" not in {p.name for p in found.paths}


def test_function_signature_is_read(found):
    ms = next(p for p in found.paths if p.name == "rpc:public.match_sections")
    assert [(a.name, a.has_default) for a in ms.args] == [
        ("query_embedding", False), ("query_text", False), ("match_count", True)]
    assert ("id", "bigint") in ms.out and ("content", "text") in ms.out


def test_length_limited_text_outputs_are_chunk_shaped(found):
    assert "public.titles" not in found.ignored
    assert "rpc:public.titles" in {p.name for p in found.paths}


def test_overloads_raise():
    with connect(DB) as c:
        c.execute("create function public.dup(a text) returns table (id bigint) language sql as $$ select 1::bigint $$")
        c.execute("create function public.dup(a text, b int default 1) returns table (id bigint) language sql as $$ select 1::bigint $$")
        c.execute("grant execute on function public.dup(text), public.dup(text, int) to authenticated")
        try:
            with pytest.raises(ValueError, match="rpc:public.dup"):
                discover(c)
        finally:
            c.execute("drop function public.dup(text)")
            c.execute("drop function public.dup(text, int)")


def test_schemas_come_from_the_authenticator_role(found):
    assert found.schemas == ["public"]
    with connect(DB) as c:
        c.execute("alter role authenticator set pgrst.db_schemas = 'public, api'")
        try:
            assert exposed_schemas(c) == ["public", "api"]
        finally:
            c.execute("alter role authenticator reset pgrst.db_schemas")


def test_missing_chunk_table_raises():
    with connect(DB) as c, pytest.raises(ValueError, match="document_sections not found"):
        discover(c, schemas=["nonexistent"])


from leakyrag import manifest as M
from rlsproof.discover import (
    Arg,
    Path,
    _role,
    fill_args,
    fillable,
    ids_in_rows,
    query_kinds,
)
from rlsproof.seed import Section, Truth

VEC = "extensions.vector"


def _truth() -> Truth:
    t = Truth()
    t.sections = {1: Section(1, 1, 1, "rlsp-canary-aaaa"),
                  2: Section(2, M.misfiled().stored_under, 2, "rlsp-canary-bbbb", misfiled=True)}
    return t


def _rpc(*args: Arg) -> Path:
    return Path("rpc:public.f", "rpc", "public", "f", args, (("id", "bigint"),))


def test_fill_tenant_filter_and_count_with_default():
    p = _rpc(Arg("p_tenant_id", "bigint", False), Arg("query_embedding", VEC, False),
             Arg("filter", "jsonb", False), Arg("match_count", "integer", True), Arg("extra", "integer", True))
    got = fill_args(p, _truth(), 1, k=5)
    assert got["p_tenant_id"] == 1
    assert got["filter"] == {"tenant_id": 1}
    assert got["match_count"] == 5          # a count name gets K even with a default
    assert "extra" not in got               # any other defaulted argument is left out
    assert got["query_embedding"].startswith("[")


def test_misfiled_chunk_uses_the_tenant_it_is_stored_under():
    p = _rpc(Arg("p_tenant_id", "bigint", False), Arg("query_text", "text", False))
    t = _truth()
    assert fill_args(p, t, 2, k=5)["p_tenant_id"] == t.docs[M.misfiled().stored_under].tenant


@pytest.mark.parametrize(("arg", "ok"), [
    (Arg("owner", "uuid", False), False), (Arg("x", "integer", False), False),
    (Arg("x", "uuid", True), True), (Arg("p_tenant_id", "bigint", False), True), (Arg("q", "text", False), True)])
def test_fillable(arg, ok):
    assert fillable(arg) is ok


def test_query_kinds():
    assert query_kinds(_rpc(Arg("q", "text", False))) == {"text"}
    assert query_kinds(_rpc(Arg("v", VEC, False), Arg("q", "text", False))) == {"vector", "text"}
    assert query_kinds(Path("table:public.document_sections", "table")) == frozenset()


def test_ids_from_id_column_and_canary_scan():
    rows = [{"id": 1, "content": "x"}, {"title": "has rlsp-canary-bbbb inside"}]
    assert ids_in_rows(rows, _truth()) == {1, 2}


def test_ids_scan_nested_jsonb_and_arrays():
    assert ids_in_rows([{"meta": {"x": ["has rlsp-canary-bbbb"]}}], _truth()) == {2}
    assert ids_in_rows([{"tags": ["rlsp-canary-aaaa"]}], _truth()) == {1}


def test_defaulted_roles_are_still_filled():
    p = _rpc(Arg("p_tenant_id", "bigint", True), Arg("filter", "jsonb", True), Arg("query_text", "text", True))
    got = fill_args(p, _truth(), 1, k=5)
    assert got == {"p_tenant_id": 1, "filter": {"tenant_id": 1}, "query_text": "rlsp-canary-aaaa"}
    assert query_kinds(p) == {"text"}


def test_unfillable_required_argument_raises():
    with pytest.raises(ValueError, match="cannot be filled"):
        fill_args(_rpc(Arg("owner", "uuid", False)), _truth(), 1, k=5)


def test_missing_canary_raises():
    t = _truth()
    t.sections[1] = Section(1, 1, 1, None)
    with pytest.raises(ValueError, match="no canary"):
        fill_args(_rpc(Arg("q", "text", False)), t, 1, k=5)


def test_text_tenant_argument_gets_the_tenant_as_text():
    a = Arg("p_tenant", "text", False)
    assert _role(a) == "tenant"
    got = fill_args(_rpc(a, Arg("q", "text", False)), _truth(), 1, k=5)
    assert got["p_tenant"] == "1" and got["q"] == "rlsp-canary-aaaa"
