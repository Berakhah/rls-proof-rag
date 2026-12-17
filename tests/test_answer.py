import io
import json

import psycopg
import pytest

from app import answer
from app.retrieve import Source

SRC = [Source(1, 101, 7, "Dock", "Doors open at 06:00."), Source(2, 102, 7, "Dock", "Vests on the dock.")]


def test_markers_for_unreturned_chunks_are_removed():
    text, cited = answer.keep_valid_citations("Doors open at 06:00 [1]. Also [9].", SRC)
    assert "[9]" not in text and "[1]" in text
    assert cited == [101]


def test_no_valid_citation_means_not_found(monkeypatch):
    monkeypatch.setattr(answer, "retrieve", lambda conn, claims, q: SRC)
    monkeypatch.setattr(answer, "_extractive", lambda q, s: "Something uncited [5].")
    r = answer.ask(None, {"sub": "x"}, "When do doors open?")
    assert r["answer"] == answer.NOT_FOUND and r["citations"] == []
    assert [s["section_id"] for s in r["sources"]] == [101, 102]


def test_llm_answer_is_filtered_too(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(answer, "retrieve", lambda conn, claims, q: SRC)
    monkeypatch.setattr(answer, "_llm", lambda q, s: "Doors open at 06:00 [1][2][3].")
    r = answer.ask(None, {"sub": "x"}, "When do doors open?")
    assert r["citations"] == [101, 102] and "[3]" not in r["answer"]


def test_nothing_retrieved_means_not_found(monkeypatch):
    monkeypatch.setattr(answer, "retrieve", lambda conn, claims, q: [])
    assert answer.ask(None, None, "x") == {"answer": answer.NOT_FOUND, "citations": [], "sources": []}


def test_context_is_exactly_what_the_llm_receives(monkeypatch):
    sources = [Source(1, 10, 1, "Title one", "Body one."), Source(2, 11, 1, "Title two", "Body two.")]
    seen = {}

    def fake_urlopen(req, timeout):
        seen["body"] = json.loads(req.data)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "ok [1]"}}]}).encode())

    monkeypatch.setenv("LLM_BASE_URL", "http://llm.invalid")
    monkeypatch.setattr(answer.urllib.request, "urlopen", fake_urlopen)
    answer._llm("q?", sources)
    user = seen["body"]["messages"][1]["content"]
    assert user == f"Sources:\n{answer.context(sources)}\n\nQuestion: q?"
    assert answer.context(sources) == "[1] Title one\nBody one.\n\n[2] Title two\nBody two."


def _refused(*args, **kwargs):
    raise psycopg.errors.InsufficientPrivilege("permission denied for function match_sections")


def test_ask_answers_not_found_when_anon_is_refused(monkeypatch):
    monkeypatch.setattr(answer, "retrieve", _refused)
    assert answer.ask(None, None, "q") == {"answer": answer.NOT_FOUND, "citations": [], "sources": []}


def test_ask_surfaces_a_signed_in_refusal(monkeypatch):
    monkeypatch.setattr(answer, "retrieve", _refused)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        answer.ask(None, {"sub": "x"}, "q")
