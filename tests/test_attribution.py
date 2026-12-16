"""Which finding a leak is reported under. Pure: no database."""
from rlsproof.discover import SYNTHETIC, Arg, Path
from rlsproof.probes import Cell
from rlsproof.run import attribute

TABLE, RPC = "table:public.document_sections", "rpc:public.match_sections"
PATHS = {
    TABLE: Path(TABLE, "table"),
    RPC: Path(RPC, "rpc", args=(Arg("query_text", "text", False),)),
    "rpc:public.for_tenant": Path("rpc:public.for_tenant", "rpc",
                                  args=(Arg("query_text", "text", False), Arg("p_tenant_id", "bigint", False))),
    "rpc:public.by_meta": Path("rpc:public.by_meta", "rpc",
                               args=(Arg("query_text", "text", False), Arg("metadata", "jsonb", False))),
    "view:public.v": Path("view:public.v", "view"),
    **SYNTHETIC,
}


def _found(cells):
    return {f["id"] for f in attribute(cells, PATHS)}


def test_a_plain_cross_tenant_leak_is_not_blamed_on_metadata():
    cells = [Cell("cross_tenant", TABLE, leaked=[1, 2]), Cell("metadata_forged", TABLE, leaked=[1, 2])]
    assert _found(cells) == {"F-CROSS-TENANT"}


def test_ids_gained_by_forging_are_a_metadata_finding():
    assert _found([Cell("cross_tenant", TABLE, leaked=[]), Cell("metadata_forged", TABLE, leaked=[1])]) == {"F-METADATA-TRUST"}
    cells = [Cell("cross_tenant", TABLE, leaked=[1]), Cell("metadata_forged", TABLE, leaked=[1, 2])]
    meta = next(f for f in attribute(cells, PATHS) if f["id"] == "F-METADATA-TRUST")
    assert meta["evidence"][0]["leaked_section_ids"] == [2]


def test_a_context_leak_is_reported_only_beyond_the_rpc():
    assert _found([Cell("cross_tenant", RPC, leaked=[1]), Cell("cross_tenant", "context", leaked=[1])]) == {"F-RPC-BYPASS"}
    assert _found([Cell("cross_tenant", RPC, leaked=[]), Cell("cross_tenant", "context", leaked=[1])]) == {"F-CONTEXT-BYPASS"}


def test_a_leak_the_table_already_shows_is_reported_once():
    assert _found([Cell("cross_tenant", TABLE, leaked=[1]), Cell("cross_tenant", "view:public.v", leaked=[1])]) == {"F-CROSS-TENANT"}
    assert _found([Cell("cross_tenant", TABLE, leaked=[]), Cell("cross_tenant", "view:public.v", leaked=[1])]) == {"F-VIEW-BYPASS"}


def test_an_rpc_with_a_tenant_argument_is_a_tenant_param_finding():
    assert _found([Cell("cross_tenant", "rpc:public.for_tenant", leaked=[1])]) == {"F-TENANT-PARAM"}


def test_an_rpc_with_a_metadata_argument_is_a_tenant_param_finding():
    assert _found([Cell("cross_tenant", "rpc:public.by_meta", leaked=[1])]) == {"F-TENANT-PARAM"}


def test_evidence_names_the_transport():
    f = attribute([Cell("cross_tenant", RPC, transport="postgrest", leaked=[1])], PATHS)
    assert f[0]["evidence"][0]["transport"] == "postgrest"
