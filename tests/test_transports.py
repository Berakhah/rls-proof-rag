"""Only a privilege refusal becomes Denied; every other error propagates (spec D5)."""
import psycopg
import pytest

from app.db import connect, connect_app, create_database
from rlsproof.discover import Path
from rlsproof.identities import IDENTITIES
from rlsproof.transports import Denied, SqlTransport

DB = "rlsp_transport_test"


@pytest.fixture(scope="module")
def sql():
    create_database(DB)
    conn, server = connect(DB), connect_app(DB)
    yield SqlTransport("sql", conn, server)
    conn.close()
    server.close()


def test_privilege_refusal_is_denied(sql):
    vec = "[" + ",".join(["0"] * 384) + "]"
    rpc = Path("rpc:public.match_sections_vector", "rpc", "public", "match_sections_vector")
    with pytest.raises(Denied):
        sql.call(IDENTITIES["server"], rpc, {"query_embedding": vec})


def test_other_errors_propagate(sql):
    missing = Path("rpc:public.no_such_fn", "rpc", "public", "no_such_fn")
    with pytest.raises(psycopg.errors.UndefinedFunction):
        sql.call(IDENTITIES["A"], missing, {})


def test_table_read_returns_dicts(sql):
    t = Path("table:public.document_sections", "table", "public", "document_sections")
    rows = sql.call(IDENTITIES["A"], t, {"id": 1})
    assert all(isinstance(r, dict) for r in rows)
