"""The API must keep each request's identity, also when requests overlap."""
import threading
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from app.corpus import USERS

QUESTION = "What is the contracted rate with Sealine Freight?"   # only bob's tenant has the answer
BOB_DOCS = {7, 8, 9}


@pytest.mark.xfail(strict=True, reason="app/app.py shares one connection across requests; fixed in Task 8")
def test_overlapping_requests_keep_their_own_identity(monkeypatch):
    from app import answer
    from app import app as A

    A.setup("fixed")
    client = TestClient(A.app)
    real = answer.as_caller
    alice_in, bob_done = threading.Event(), threading.Event()
    alice_sub = str(USERS["alice"][0])

    @contextmanager
    def paused(conn, claims, role="authenticated", **kw):
        with real(conn, claims, role=role, **kw) as c:
            if claims and claims["sub"] == alice_sub:
                alice_in.set()
                bob_done.wait(10)   # bob's whole request runs while alice's transaction is open
            yield c

    monkeypatch.setattr(answer, "as_caller", paused)
    out = {}
    t = threading.Thread(target=lambda: out.update(alice=client.post(
        "/ask", json={"question": QUESTION}, headers={"X-Demo-User": "alice"}).json()))
    t.start()
    assert alice_in.wait(10)
    client.post("/ask", json={"question": QUESTION}, headers={"X-Demo-User": "bob"})
    bob_done.set()
    t.join(30)
    assert {s["document_id"] for s in out["alice"]["sources"]}.isdisjoint(BOB_DOCS)
