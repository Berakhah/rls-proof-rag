import json
from pathlib import Path

from app.corpus import USERS
from app.ingest import read_text

ROOT = Path(__file__).resolve().parent.parent / "app" / "sample_corpus"


def test_corpus_and_questions_are_consistent():
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    questions = json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))
    paths = {e["path"] for e in manifest}
    assert all(read_text(ROOT / p).strip() for p in paths)          # every file has text, the PDF too
    assert any(p.endswith(".pdf") for p in paths)
    assert len(questions) == 20
    assert sum(q["expect"] == "cite" for q in questions) == 14
    assert all(q["doc"] in paths and (q["user"] is None or q["user"] in USERS) for q in questions)


from app.e2e import allowed, check

ENTRY = {"tenant": 1, "owner": "amir", "groups": ["billing"]}


def test_e2e_oracle():
    assert allowed("amir", ENTRY) and not allowed("alice", ENTRY)
    assert not allowed("bob", {**ENTRY, "groups": ["everyone"]}) and not allowed(None, ENTRY)
    assert not allowed("rita", {**ENTRY, "groups": ["everyone"]})


def test_e2e_judge_flags_each_failure():
    by_doc = {1: ENTRY, 2: {"tenant": 1, "owner": "alice", "groups": ["everyone"]}}
    ids = {"a.md": 1, "b.md": 2}
    ok = {"citations": [11], "sources": [{"section_id": 11, "document_id": 1}]}
    assert check({"user": "amir", "doc": "a.md", "expect": "cite"}, ok, ids, by_doc) == []
    bad = {"citations": [99], "sources": [{"section_id": 11, "document_id": 1}]}
    assert any("not returned" in e for e in check({"user": "amir", "doc": "a.md", "expect": "cite"}, bad, ids, by_doc))
    assert any("may not read" in e for e in check({"user": "alice", "doc": "a.md", "expect": "deny"}, ok, ids, by_doc))
    assert any("returned a.md" in e for e in check({"user": "amir", "doc": "a.md", "expect": "deny"}, ok, ids, by_doc))
