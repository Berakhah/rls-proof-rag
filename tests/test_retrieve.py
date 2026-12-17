from contextlib import contextmanager

import psycopg
import pytest

from app import retrieve as R


class _Denied:
    def execute(self, *args, **kwargs):
        raise psycopg.errors.InsufficientPrivilege("permission denied for function match_sections")


@pytest.fixture
def denied(monkeypatch):
    @contextmanager
    def fake_as_caller(conn, claims, role="authenticated"):
        yield _Denied()

    monkeypatch.setattr(R, "as_caller", fake_as_caller)
    monkeypatch.setattr(R, "embed", lambda q: [0.0] * 384)


def test_authenticated_privilege_error_propagates(denied):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        R.retrieve(None, {"sub": "x"}, "q")


def test_anon_privilege_error_propagates(denied):   # spec E6: the refusal reaches the caller; ask() answers NOT_FOUND
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        R.retrieve(None, None, "q")


def test_a_given_vector_is_used_and_fastembed_is_not_called(monkeypatch):
    sent = {}

    class _Rows:
        def execute(self, sql, params):
            sent["params"] = params
            return self

        def fetchall(self):
            return [(7, 1, "t", "c")]

    @contextmanager
    def fake_as_caller(conn, claims, role="authenticated"):
        yield _Rows()

    def no_embed(q):
        raise AssertionError("fastembed must not run when a vector is given")

    monkeypatch.setattr(R, "as_caller", fake_as_caller)
    monkeypatch.setattr(R, "embed", no_embed)
    out = R.retrieve(None, {"sub": "x"}, "q", k=5, vector="[0.5]")
    assert sent["params"] == ("[0.5]", "q", 5)
    assert [(s.n, s.section_id) for s in out] == [(1, 7)]
