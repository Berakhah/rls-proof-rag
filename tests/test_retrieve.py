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


def test_anon_privilege_error_means_no_rows(denied):
    assert R.retrieve(None, None, "q") == []
