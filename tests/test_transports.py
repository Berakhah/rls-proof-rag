"""Only a privilege refusal becomes Denied; every other error propagates (spec D5)."""
import psycopg
import pytest

from app.db import connect, connect_app, create_database
from rlsproof.discover import Path
from rlsproof.identities import IDENTITIES
from rlsproof.seed import seed
from rlsproof.transports import Denied, SqlTransport

DB = "rlsp_transport_test"


@pytest.fixture(scope="module")
def sql():
    create_database(DB)
    conn, server = connect(DB), connect_app(DB)
    truth = seed(conn)
    t = SqlTransport("sql", conn, server)
    t.truth = truth  # type: ignore[attr-defined]
    yield t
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
    sid = next(i for i in sorted(sql.truth.sections) if sql.truth.allowed("A", i))
    t = Path("table:public.document_sections", "table", "public", "document_sections")
    rows = sql.call(IDENTITIES["A"], t, {"id": sid})
    assert rows and all(isinstance(r, dict) and r["id"] == sid for r in rows)


def test_role_switch_refusal_is_not_denied(sql):
    sql.conn.execute("do $$ begin if not exists (select 1 from pg_roles where rolname = 'rlsp_not_granted') "
                     "then create role rlsp_not_granted nologin; end if; end $$")
    t = Path("table:public.document_sections", "table", "public", "document_sections")
    bad = SqlTransport("sql", sql.server_conn, None, server_role="rlsp_not_granted")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        bad.call(IDENTITIES["server"], t, {"id": 1})
