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
