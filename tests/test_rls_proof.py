"""The harness must report nothing on the fixed variant (leakyrag/selftest.py covers the planted flaws).
Needs a Postgres with pgvector; point RAG_DSN at it (see README)."""

import pytest

from rlsproof.run import run


@pytest.fixture(scope="module")
def fixed(tmp_path_factory):
    return run("fixed", leak_probes=3000, recall=False, out_dir=tmp_path_factory.mktemp("r"))


def test_fixed_has_no_findings(fixed):
    assert fixed["findings"] == [] and fixed["static_findings"] == [] and fixed["invalid"] == 0


def test_fixed_leak_bound(fixed):
    b = fixed["leak_bound"]
    assert b["probes"] == 3000 and b["leaks"] == 0 and b["invalid"] == 0
    for c in b["per_path"].values():
        assert c["n"] == c["clean"]                       # denied, invalid and gone stay out of N
        assert c["n"] > 0
        assert c["upper_95"] == pytest.approx(1 - 0.05 ** (1 / c["n"]))
    assert sum(c["denied"] for c in b["per_path"].values()) > 0   # anon and server probes, reported apart
