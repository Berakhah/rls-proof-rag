"""The harness must catch every planted flaw in LeakyRAG and report nothing on the fixed variant.
Needs a Postgres with pgvector; point RAG_DSN at it (see README)."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rlsproof.run import run
from rlsproof.seed import Truth, Section

# Planted flaw -> the finding the harness must raise (see docs/flaws.md for the LR-xx history).
# F01–F12 are the headline set; X01–X04 are the extended set kept from v0.1.
PLANTED = {
    "F01": "F-RPC-BYPASS", "F02": "F-VIEW-BYPASS", "F03": "F-OWNER-BYPASS",
    "F05": "F-CLAIMS-BLEED", "F06": "F-METADATA-TRUST", "F07": "F-TENANT-PARAM",
    "X01": "F-REVOCATION", "X02": "F-DOC-ACL", "X03": "F-DELETION", "X04": "F-ANON",
}
STATIC = {"S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08"}


@pytest.fixture(scope="module")
def leaky(tmp_path_factory):
    return run("leaky", leak_probes=300, recall=False, out_dir=tmp_path_factory.mktemp("r"))


@pytest.fixture(scope="module")
def fixed(tmp_path_factory):
    return run("fixed", leak_probes=3000, recall=False, out_dir=tmp_path_factory.mktemp("r"))


def test_every_planted_flaw_is_caught(leaky):
    found = {f["id"] for f in leaky["findings"]}
    missing = {lr: fid for lr, fid in PLANTED.items() if fid not in found}
    assert not missing, f"planted flaws not caught: {missing}"


def test_no_unexpected_findings_on_leaky(leaky):
    assert {f["id"] for f in leaky["findings"]} <= set(PLANTED.values())


def test_every_static_check_fires_on_leaky(leaky):
    assert {s["check"] for s in leaky["static_findings"]} == STATIC


def test_fixed_has_no_findings(fixed):
    assert fixed["findings"] == []
    assert fixed["static_findings"] == []


def test_fixed_leak_bound(fixed):
    b = fixed["leak_bound"]
    assert b["leaks"] == 0 and b["probes"] == 3000
    assert b["upper_95"] == pytest.approx(0.001)


def test_oracle_rules():
    t = Truth(sections={1: Section(1, 2, 1, None), 2: Section(2, 4, 1, None), 3: Section(3, 8, 2, None)})
    assert t.allowed("alice", 1)          # clinical group doc, alice is clinical
    assert not t.allowed("amir", 1)       # amir is billing
    assert t.allowed("alice", 2) and not t.allowed("amir", 2)   # alice's private doc
    assert not t.allowed("rita", 1)       # revoked
    assert t.allowed("bob", 3) and not t.allowed("alice", 3)    # other tenant
    assert not t.allowed(None, 1)


def test_app_does_not_answer_across_tenants():
    from app import app as A
    A.setup("fixed")
    c = TestClient(A.app)
    r = c.post("/ask", json={"question": "What is the contracted rate with Sealine Freight?"},
               headers={"X-Demo-User": "amir"}).json()
    assert "1,850" not in r["answer"]
    assert all(s["document_id"] in {1, 3, 5, 6} for s in r["sources"])
    r = c.post("/ask", json={"question": "What is the contracted rate with Sealine Freight?"},
               headers={"X-Demo-User": "bob"}).json()
    assert "1,850" in r["answer"] and "[" in r["answer"]
