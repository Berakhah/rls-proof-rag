"""The API must keep each request's identity, also when requests overlap."""
import threading
from contextlib import contextmanager

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import api
from app import retrieve as R
from app.corpus import USERS
from app.db import connect, connect_app, scalar

DB = "rlsp_api_test"


@pytest.fixture(scope="module")
def ids():
    return api.reset(DB)


@pytest.fixture
def client(ids, monkeypatch):
    monkeypatch.setattr(api, "DB", DB)
    return TestClient(api.app)


def _ask(client, user, question):
    headers = {"X-Demo-User": user} if user else {}
    r = client.post("/ask", json={"question": question}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_tenant_member_gets_a_cited_answer(client, ids):
    r = _ask(client, "bob", "What time do the dock doors open?")
    assert ids["logistics/dock-schedule.md"] in {s["document_id"] for s in r["sources"]}
    assert r["citations"] and set(r["citations"]) <= {s["section_id"] for s in r["sources"]}


def test_other_tenant_gets_nothing(client, ids):
    r = _ask(client, "amir", "What time do the dock doors open?")
    tenant2 = {ids["logistics/dock-schedule.md"], ids["logistics/customs-broker.md"]}
    assert not tenant2 & {s["document_id"] for s in r["sources"]}


def test_unknown_demo_user_is_rejected(client):
    assert client.post("/ask", json={"question": "x"}, headers={"X-Demo-User": "mallory"}).status_code == 400


def test_overlapping_requests_keep_their_own_identity(client, ids, monkeypatch):
    real = R.as_caller
    alice_in, bob_done = threading.Event(), threading.Event()
    alice_sub = str(USERS["alice"][0])

    @contextmanager
    def paused(conn, claims, role="authenticated"):
        with real(conn, claims, role=role) as c:
            if claims and claims["sub"] == alice_sub:
                alice_in.set()
                bob_done.wait(10)   # bob's whole request runs while alice's transaction is open
            yield c

    monkeypatch.setattr(R, "as_caller", paused)
    question = "What time do the dock doors open?"   # only bob's tenant has the answer
    out = {}
    t = threading.Thread(target=lambda: out.update(alice=_ask(client, "alice", question)))
    t.start()
    assert alice_in.wait(10)
    _ask(client, "bob", question)
    bob_done.set()
    t.join(30)
    bob_docs = {ids["logistics/dock-schedule.md"], ids["logistics/customs-broker.md"]}
    assert {s["document_id"] for s in out["alice"]["sources"]}.isdisjoint(bob_docs)


def test_app_database_has_no_verifier_overlay(ids):
    # db/01_verifier_owner.sql moves table ownership to rag_owner; the app database must not have it.
    with connect(DB) as conn:
        assert scalar(conn, "select tableowner from pg_tables where tablename = 'documents'") != "rag_owner"


def test_request_connection_reads_nothing_without_as_caller(ids):
    # The API's own login role: a query that skips as_caller must fail, not read every tenant.
    with connect_app(DB) as conn:
        assert conn.execute("select current_user").fetchone() == ("authenticator",)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("select id from document_sections").fetchall()


def test_api_claims_carry_no_user_metadata():
    from app.corpus import USERS, claims
    assert claims("bob") == {"sub": str(USERS["bob"][0]), "role": "authenticated"}


def test_get_conn_connects_as_authenticator(ids, monkeypatch):
    monkeypatch.setattr(api, "DB", DB)
    gen = api.get_conn()
    conn = next(gen)
    try:
        assert scalar(conn, "select current_user") == "authenticator"
    finally:
        gen.close()
