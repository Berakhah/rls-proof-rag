"""The harness must catch every planted flaw in LeakyRAG and report nothing on the fixed variant.
Needs a Postgres with pgvector; point RAG_DSN at it (see README)."""

import pytest

from rlsproof.run import run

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
    assert fixed["findings"] == [] and fixed["static_findings"] == [] and fixed["invalid"] == 0


def test_fixed_leak_bound(fixed):
    b = fixed["leak_bound"]
    assert b["probes"] == 3000 and b["leaks"] == 0 and b["invalid"] == 0
    for c in b["per_path"].values():
        assert c["n"] == c["clean"]                       # denied, invalid and gone stay out of N
        if c["n"]:
            assert c["upper_95"] == pytest.approx(1 - 0.05 ** (1 / c["n"]))
    assert sum(c["denied"] for c in b["per_path"].values()) > 0   # anon and server probes, reported apart
