"""Which finding a leak is reported under. Pure: no database."""
from rlsproof.probes import Cell
from rlsproof.run import attribute


def _found(cells):
    return {f["id"] for f in attribute(cells)}


def test_a_plain_cross_tenant_leak_is_not_blamed_on_metadata():
    cells = [Cell("cross_tenant", "table", leaked=[1, 2]), Cell("metadata_forged", "table", leaked=[1, 2])]
    assert _found(cells) == {"F-CROSS-TENANT"}


def test_ids_gained_by_forging_are_a_metadata_finding():
    assert _found([Cell("cross_tenant", "table", leaked=[]), Cell("metadata_forged", "table", leaked=[1])]) == {"F-METADATA-TRUST"}
    cells = [Cell("cross_tenant", "table", leaked=[1]), Cell("metadata_forged", "table", leaked=[1, 2])]
    meta = next(f for f in attribute(cells) if f["id"] == "F-METADATA-TRUST")
    assert meta["evidence"][0]["leaked_section_ids"] == [2]


def test_a_context_leak_is_reported_only_beyond_the_rpc():
    assert _found([Cell("cross_tenant", "rpc", leaked=[1]), Cell("cross_tenant", "context", leaked=[1])]) == {"F-RPC-BYPASS"}
    assert _found([Cell("cross_tenant", "rpc", leaked=[]), Cell("cross_tenant", "context", leaked=[1])]) == {"F-CONTEXT-BYPASS"}
