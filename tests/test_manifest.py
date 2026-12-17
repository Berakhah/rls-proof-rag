"""leakyrag/manifest.json: the seed data the oracle reads (CLAUDE.md §2.1)."""
import json

import pytest

from app.db import connect, create_database
from leakyrag import manifest as M
from rlsproof.discover import discover
from rlsproof.seed import Section, Truth, canary_token


def test_identities():
    u = M.users()
    assert set(u) == {"A", "A2", "B", "revoked"}
    assert u["A"].tenant == u["A2"].tenant == u["revoked"].tenant == 1 and u["B"].tenant == 2
    assert u["revoked"].revoked and not any(x.revoked for k, x in u.items() if k != "revoked")
    assert "clinical" in u["A"].groups and "clinical" in u["B"].groups   # same group name, other tenant
    assert all("everyone" in x.groups for x in u.values())


def test_documents():
    docs = M.documents()
    assert len({d.id for d in docs}) == len(docs) == 9
    assert all(d.owner in M.users() and d.tenant in M.tenants() for d in docs)
    assert M.deleted_doc() in {d.id for d in docs}
    assert all(d.canary == canary_token(d.id) for d in docs)


def test_oracle_rules():
    t = Truth(sections={1: Section(1, 2, 1, None), 2: Section(2, 4, 1, None), 3: Section(3, 8, 2, None)})
    assert t.allowed("A", 1)                              # clinical group doc, A is clinical
    assert not t.allowed("A2", 1)                         # A2 is billing
    assert t.allowed("A", 2) and not t.allowed("A2", 2)   # A's private doc
    assert not t.allowed("revoked", 1)
    assert t.allowed("B", 3) and not t.allowed("A", 3)    # other tenant
    assert not t.allowed("B", 1)                          # same group name, other tenant
    assert not t.allowed(None, 1)


def test_manifest_types():
    seed = json.loads((M.ROOT / "manifest.json").read_text(encoding="utf-8"))["seed"]
    for u in seed["users"].values():
        assert isinstance(u["groups"], list) and all(isinstance(g, str) for g in u["groups"])
        assert isinstance(u["revoked"], bool) and isinstance(u["tenant"], int)
    for d in seed["documents"]:
        assert isinstance(d["acl"], list) and all(isinstance(g, str) for g in d["acl"])
        assert isinstance(d["canary"], str) and d["canary"] and isinstance(d["tenant"], int)


from leakyrag.stack import EDGE_FINDING
from rlsproof.run import (
    RPC_BYPASS,
    SYNTHETIC_FINDINGS,
    TABLE_FINDINGS,
    TENANT_PARAM,
    VIEW_BYPASS,
)

KNOWN_FINDINGS = ({v[0] for v in (*TABLE_FINDINGS.values(), *SYNTHETIC_FINDINGS.values(), RPC_BYPASS, TENANT_PARAM, VIEW_BYPASS)}
                  | {EDGE_FINDING})
KNOWN_STATIC = {f"S{i:02d}" for i in range(1, 11)}


def test_every_flaw_is_complete():
    assert M.flaws()
    for f in M.flaws():
        d = M.FLAWS / f["dir"]
        assert d.name.startswith(f["id"] + "_") and (d / "README.md").exists(), d
        twin_ok = "twin_function" in f if f.get("stack") else (d / f["twin"]).exists()
        assert twin_ok and all((d / s["file"]).exists() for s in f["forms"].values()), d
        assert f["layer"] in {"db", "app", "edge"} and f["source"].startswith("https://"), f["id"]
        assert set(f["findings"]) <= KNOWN_FINDINGS and f["findings"], f["id"]
        assert all(set(s["static"]) <= KNOWN_STATIC for s in f["forms"].values()), f["id"]


def test_forms_include_a_twin_per_flaw():
    forms = M.forms()
    for f in M.flaws():
        if f.get("stack"):
            continue
        twin = forms[f"{f['id']}-twin"]
        assert twin.twin and not twin.findings and not twin.static
        assert all(not forms[fid].twin and forms[fid].findings for fid in f["forms"])


def test_the_misfiled_chunk_crosses_tenants():
    docs = {d.id: d for d in M.documents()}
    m = M.misfiled()
    assert docs[m.belongs_to].tenant == 1 and docs[m.stored_under].tenant == 2
    assert "everyone" in docs[m.stored_under].acl and m.canary not in {d.canary for d in docs.values()}


CATALOG = [f for f, form in M.forms().items() if form.path.split(":")[0] in ("rpc", "view", "table")]


@pytest.mark.parametrize("fid", CATALOG)
def test_every_catalog_path_in_the_manifest_is_discovered(fid):
    form = M.forms()[fid]
    db = "rlsp_mf_" + fid.lower().replace("-", "_")
    create_database(db, extra=[form.sql] if form.sql else [])
    conn = connect(db)
    try:
        assert form.path in {p.name for p in discover(conn).paths}
    finally:
        conn.close()


def test_every_form_lists_known_transports():
    for form in M.forms().values():
        assert form.transports and set(form.transports) <= {"sql", *M.STACK_TRANSPORTS}
