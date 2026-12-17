"""Only a privilege refusal becomes Denied; every other error propagates (spec D5)."""
import httpx
import psycopg
import pytest

from app.db import connect, connect_app, create_database
from rlsproof.discover import EDGE, Path
from rlsproof.identities import B_FORGED, IDENTITIES
from rlsproof.seed import seed
from rlsproof.transports import Denied, EdgeTransport, PostgrestTransport, SqlTransport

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

RPC = Path("rpc:public.match_sections", "rpc", "public", "match_sections")


def _pg(handler):
    t = PostgrestTransport("http://api.test", "anon-key", {"A": "tok"}, db=None, password="x")
    t.http = httpx.Client(transport=httpx.MockTransport(handler))
    return t


def test_403_with_42501_is_denied():
    t = _pg(lambda r: httpx.Response(403, json={"code": "42501", "message": "permission denied"}))
    with pytest.raises(Denied):
        t.call(IDENTITIES["A"], RPC, {})


@pytest.mark.parametrize("status", [404, 500])
def test_other_statuses_raise(status):
    t = _pg(lambda r: httpx.Response(status, json={"code": "PGRST202", "message": "not found"}))
    with pytest.raises(RuntimeError, match=str(status)):
        t.call(IDENTITIES["A"], RPC, {})


def test_body_must_be_a_json_array():
    t = _pg(lambda r: httpx.Response(200, json={"id": 1}))
    with pytest.raises(RuntimeError, match="not a JSON array"):
        t.call(IDENTITIES["A"], RPC, {})


def test_rows_come_back_unchanged_with_int_ids():
    t = _pg(lambda r: httpx.Response(200, json=[{"id": 7, "content": "x"}]))
    rows = t.call(IDENTITIES["A"], RPC, {})
    assert rows == [{"id": 7, "content": "x"}] and isinstance(rows[0]["id"], int)


def test_schema_profile_header():
    seen: dict[str, str] = {}

    def h(r):
        seen.update(r.headers)
        return httpx.Response(200, json=[])

    _pg(h).call(IDENTITIES["A"], Path("rpc:api.f", "rpc", "api", "f"), {})
    assert seen["content-profile"] == "api"


def test_anon_sends_the_anon_key_as_bearer():
    seen: dict[str, str] = {}

    def h(r):
        seen.update(r.headers)
        return httpx.Response(200, json=[])

    _pg(h).call(IDENTITIES["anon"], RPC, {})
    assert seen["authorization"] == "Bearer anon-key"


class _StubDb:
    """Stands in for the auth.users reads and the restore write."""

    def __init__(self, meta: object = None, autocommit: bool = True) -> None:
        self.meta: object = {} if meta is None else meta
        self.autocommit = autocommit
        self.updates: list[object] = []

    def execute(self, q, params):
        if q.startswith("update"):
            self.updates.append(params[0])
            self.meta = getattr(params[0], "obj", params[0])
        return self

    def fetchone(self):
        return (self.meta,)


def test_postgrest_forge_block_sets_and_clears_active_forge(monkeypatch):
    calls: list[str] = []

    def h(r):
        calls.append(f"{r.method} {r.url.path}")
        return httpx.Response(200, json={})

    monkeypatch.setattr("rlsproof.transports.sign_in", lambda *a: "new-tok")
    t = PostgrestTransport("http://api.test", "anon-key", {"B": "tok"}, db=_StubDb(), password="x")
    t.http = httpx.Client(transport=httpx.MockTransport(h))
    assert t.active_forge is None
    with t.forged(B_FORGED):
        assert t.active_forge == "B_forged" and t.tokens["B"] == "new-tok"
    assert t.active_forge is None
    assert calls == ["PUT /auth/v1/user"]
    with t.forged(IDENTITIES["B"]):
        assert t.active_forge is None


def test_postgrest_forge_block_clears_active_forge_when_restore_fails(monkeypatch):
    class _LostDb(_StubDb):
        def execute(self, q, params):
            if q.startswith("update"):
                self.meta = {"tenant_id": "1"}     # the restore did not take
            return self

    monkeypatch.setattr("rlsproof.transports.sign_in", lambda *a: "new-tok")
    t = PostgrestTransport("http://api.test", "anon-key", {"B": "tok"}, db=_LostDb(), password="x")
    t.http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    with pytest.raises(RuntimeError, match="restoring B"), t.forged(B_FORGED):
        pass
    assert t.active_forge is None


def _forging(handler, db=None, sign_in=lambda *a: "new-tok", monkeypatch=None):
    monkeypatch.setattr("rlsproof.transports.sign_in", sign_in)
    t = PostgrestTransport("http://api.test", "anon-key", {"B": "tok"}, db=db or _StubDb(), password="x")
    t.http = httpx.Client(transport=httpx.MockTransport(handler))
    return t


def test_forge_restores_when_sign_in_after_put_fails(monkeypatch):
    n = iter(range(9))

    def boom(*a):   # the sign-in after the PUT fails; the restore's sign-in works
        if next(n) == 0:
            raise httpx.ConnectError("auth down")
        return "tok-again"

    db = _StubDb()
    t = _forging(lambda r: httpx.Response(200, json={}), db=db, sign_in=boom, monkeypatch=monkeypatch)
    with pytest.raises(httpx.ConnectError, match="auth down"), t.forged(B_FORGED):
        pass
    assert db.updates and t.active_forge is None and t.tokens["B"] == "tok-again"


def test_forge_put_500_raises_and_clears(monkeypatch):
    t = _forging(lambda r: httpx.Response(500, json={}), monkeypatch=monkeypatch)
    with pytest.raises(httpx.HTTPStatusError), t.forged(B_FORGED):
        pass
    assert t.active_forge is None


def test_forge_restores_when_the_block_raises(monkeypatch):
    db = _StubDb()
    t = _forging(lambda r: httpx.Response(200, json={}), db=db, monkeypatch=monkeypatch)
    with pytest.raises(KeyError), t.forged(B_FORGED):
        raise KeyError("probe")
    assert db.updates and t.active_forge is None


def test_forge_restores_sql_null_as_null(monkeypatch):
    class _NullDb(_StubDb):
        def fetchone(self):
            return (None,) if not self.updates or self.updates[-1] is None else ({"x": 1},)

    db = _NullDb()
    t = _forging(lambda r: httpx.Response(200, json={}), db=db, monkeypatch=monkeypatch)
    with t.forged(B_FORGED):
        pass
    assert db.updates == [None]


def test_non_autocommit_db_is_refused():
    with pytest.raises(ValueError, match="autocommit"):
        PostgrestTransport("http://api.test", "anon-key", {}, db=_StubDb(autocommit=False), password="x")


def test_401_without_42501_is_not_denied():
    t = _pg(lambda r: httpx.Response(401, json={"code": "PGRST301", "message": "JWT expired"}))
    with pytest.raises(RuntimeError, match="401 PGRST301"):
        t.call(IDENTITIES["A"], RPC, {})


def test_502_html_body_raises():
    t = _pg(lambda r: httpx.Response(502, text="<html>bad gateway</html>"))
    with pytest.raises(RuntimeError, match="502"):
        t.call(IDENTITIES["A"], RPC, {})


def _edge(handler):
    t = EdgeTransport("http://api", "anon-key", {"A": "tok-a"}, "search")
    t.http = httpx.Client(transport=httpx.MockTransport(handler))
    return t


def test_edge_rows_come_back():
    t = _edge(lambda r: httpx.Response(200, json=[{"id": 7, "content": "x"}]))
    assert t.call(IDENTITIES["A"], EDGE, {"query_text": "q"}) == [{"id": 7, "content": "x"}]


def test_edge_posts_to_the_function_with_the_callers_token():
    seen = {}

    def handler(r):
        seen.update(url=str(r.url), auth=r.headers["Authorization"], apikey=r.headers["apikey"])
        return httpx.Response(200, json=[])

    _edge(handler).call(IDENTITIES["A"], EDGE, {})
    assert seen == {"url": "http://api/functions/v1/search", "auth": "Bearer tok-a", "apikey": "anon-key"}


def test_edge_anon_sends_the_anon_key_as_bearer():
    seen = {}

    def handler(r):
        seen["auth"] = r.headers["Authorization"]
        return httpx.Response(200, json=[])

    _edge(handler).call(IDENTITIES["anon"], EDGE, {})
    assert seen["auth"] == "Bearer anon-key"


@pytest.mark.parametrize("status", [401, 403])
def test_edge_42501_is_denied(status):
    t = _edge(lambda r: httpx.Response(status, json={"code": "42501", "message": "permission denied"}))
    with pytest.raises(Denied):
        t.call(IDENTITIES["anon"], EDGE, {})


def test_edge_gateway_401_without_the_code_raises_and_hides_the_body():
    t = _edge(lambda r: httpx.Response(401, json={"msg": "secret-in-body"}))
    with pytest.raises(RuntimeError) as e:
        t.call(IDENTITIES["A"], EDGE, {})
    assert "secret-in-body" not in str(e.value) and "401" in str(e.value)


def test_edge_body_must_be_a_json_array():
    t = _edge(lambda r: httpx.Response(200, json={"id": 1}))
    with pytest.raises(RuntimeError):
        t.call(IDENTITIES["A"], EDGE, {})


def test_edge_has_no_server_or_no_token_form():
    assert _edge(lambda r: httpx.Response(200, json=[])).identities == frozenset({"A", "A2", "B", "revoked", "anon"})


@pytest.mark.parametrize("rows", [[{"section_id": 7}], [{"id": "7"}], [{"id": True}], [7]])
def test_edge_rows_without_an_int_id_raise(rows):
    t = _edge(lambda r: httpx.Response(200, json=rows))
    with pytest.raises(RuntimeError, match="row has no int id"):
        t.call(IDENTITIES["A"], EDGE, {})


def test_edge_match_count_equals_probe_k():
    # The Edge twin's hard-coded match_count must equal the probes' K, or edge rows are not comparable.
    from pathlib import Path as FsPath

    from rlsproof.probes import K

    src = (FsPath(__file__).parent.parent / "supabase" / "functions" / "search" / "index.ts").read_text()
    assert f"match_count: {K}" in src
