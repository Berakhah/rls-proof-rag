"""Week 7a recall study: corpus, cell math, gate, outputs."""
import pytest

from rlsproof import recall_corpus as rc


def test_corpus_is_deterministic():
    a, b = rc.build_corpus(1, 300, 20), rc.build_corpus(1, 300, 20)
    assert a == b and rc.corpus_hash(a) == rc.corpus_hash(b)
    assert rc.corpus_hash(rc.build_corpus(2, 300, 20)) != rc.corpus_hash(a)


def test_corpus_sizes_and_queries_are_new_text():
    c = rc.build_corpus(1, 300, 20)
    assert len(c.rows) == len(c.row_topics) == 300 and len(c.queries) == 20
    assert not set(c.queries) & set(c.rows)
    assert set(c.row_topics) <= set(range(rc.TOPICS))


def test_vectors_are_cached(tmp_path, monkeypatch):
    c = rc.build_corpus(1, 30, 4)
    rows, queries, sha = rc.load_vectors(c, tmp_path)
    assert rows.shape == (30, 384) and queries.shape == (4, 384)
    monkeypatch.setattr(rc, "embed", lambda text: pytest.fail("embedded again"))
    rows2, _, sha2 = rc.load_vectors(c, tmp_path)
    assert sha2 == sha and (rows2 == rows).all()
    assert len(list(tmp_path.glob("vectors-hashing-1-30-4-*.npy"))) == 1
