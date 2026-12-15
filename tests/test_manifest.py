"""leakyrag/manifest.json: the seed data the oracle reads (CLAUDE.md §2.1)."""
from leakyrag import manifest as M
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
