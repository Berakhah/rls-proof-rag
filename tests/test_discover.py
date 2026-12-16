"""Discovery reads the catalog: which objects are paths, which are listed but not probed."""
from pathlib import Path as FsPath

import pytest

from app.db import connect, create_database
from rlsproof.discover import discover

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


def test_other_tables_are_listed_not_probed(found):
    assert "public.documents" in found.not_exposed
    assert "table:public.documents" not in {p.name for p in found.paths}


def test_function_signature_is_read(found):
    ms = next(p for p in found.paths if p.name == "rpc:public.match_sections")
    assert [(a.name, a.has_default) for a in ms.args] == [
        ("query_embedding", False), ("query_text", False), ("match_count", True)]
    assert ("id", "bigint") in ms.out and ("content", "text") in ms.out
