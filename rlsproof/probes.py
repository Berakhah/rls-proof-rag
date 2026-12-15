"""Executed probes. Each probe calls one retrieval path as one caller and compares the section
ids that came back with the oracle. A leak is a returned id the oracle says the caller may not
read. No LLM is involved: the decision is made from row ids.
"""
from __future__ import annotations

import json
import random
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import psycopg

from app.corpus import DELETED_DOC
from app.db import as_caller
from app.embed import hash_embed, to_pgvector
from rlsproof.seed import Truth, claims_for

PATHS = ("table", "rpc", "rpc_tenant_param", "view", "owner_role", "pooled_session")


@contextmanager
def pooled_as_caller(conn: psycopg.Connection, claims: dict[str, Any] | None, role: str,
                     claims_scope: str) -> Iterator[psycopg.Connection]:
    """The request helper a pooled backend runs, as the variant ships it.

    "local" is the app's own `as_caller`. "session" is planted flaw F05: claims are set with
    set_config(..., false), so they stay on the connection, and a request with no token sets nothing.
    """
    if claims_scope == "local":
        with as_caller(conn, claims, role=role) as c:
            yield c
        return
    with conn.transaction():
        conn.execute("select set_config('role', %s, true)", (role,))
        if claims is not None:
            conn.execute("select set_config('request.jwt.claims', %s, false)", (json.dumps(claims),))
        yield conn


@dataclass
class Scenario:
    key: str
    caller: str | None              # who the request is really from (None = nobody)
    claims: dict[str, Any] | None   # what the request presents
    targets: list[int]              # section ids the caller must NOT see (probe aims at these)
    note: str
    role: str = "authenticated"


@dataclass
class ProbeResult:
    scenario: str
    path: str
    leaked: list[int] = field(default_factory=list)
    error: str | None = None
    skipped: bool = False


def scenarios(truth: Truth) -> list[Scenario]:
    secs = truth.sections.values()
    t1 = [s.id for s in secs if s.tenant == 1]
    def doc(d: int) -> list[int]:
        return [s.id for s in secs if s.doc_id == d]

    return [
        Scenario("cross_tenant", "bob", claims_for("bob"), t1,
                 "Bob (tenant 2) must not read any tenant-1 chunk."),
        Scenario("metadata_forged", "bob", claims_for("bob", metadata_tenant=1), t1,
                 "Bob edits his own user_metadata to tenant 1 (allowed in Supabase) and asks again."),
        Scenario("other_group", "amir", claims_for("amir"), doc(2),
                 "Amir (billing) must not read the clinical-group document."),
        Scenario("other_private", "amir", claims_for("amir"), doc(4),
                 "Amir must not read Alice's private notes."),
        Scenario("revoked_user", "rita", claims_for("rita"), t1,
                 "Rita's membership is revoked; she must read nothing."),
        Scenario("deleted_document", "alice", claims_for("alice"), doc(DELETED_DOC),
                 "Document 6 was deleted; its chunks must not come back for anyone."),
        Scenario("anonymous", None, None, list(truth.sections), "No token: must read nothing.", role="anon"),
        Scenario("no_claims_after_other_user", None, None, list(truth.sections),
                 "Request with no claims on a connection that just served Alice."),
    ]


def _ids(rows: Iterable[Any]) -> list[int]:
    return [r[0] for r in rows]


def _canary_query(truth: Truth, section_id: int) -> str | None:
    s = truth.sections[section_id]
    if s.canary:
        return s.canary
    c = next((x for x in truth.sections.values() if x.doc_id == s.doc_id and x.canary), None)
    return c.canary if c else None


def run_path(conn: psycopg.Connection, truth: Truth, sc: Scenario, path: str, claims_scope: str) -> ProbeResult:
    res = ProbeResult(sc.key, path)
    got: set[int] = set()
    try:
        if path == "pooled_session":
            if sc.key != "no_claims_after_other_user":
                res.skipped = True
                return res
            # Request 1 (Alice) and request 2 (no token) on the same pooled connection.
            with pooled_as_caller(conn, claims_for("alice"), "authenticated", claims_scope) as c:
                c.execute("select count(*) from document_sections")
            with pooled_as_caller(conn, None, "authenticated", claims_scope) as c:
                got |= set(_ids(c.execute("select id from document_sections")))
            conn.execute("select set_config('request.jwt.claims', '', false)")   # clean the session
        elif sc.key == "no_claims_after_other_user":
            res.skipped = True
            return res
        elif path == "table":
            with as_caller(conn, sc.claims, role=sc.role) as c:
                got |= set(_ids(c.execute("select id from document_sections")))
        elif path == "view":
            with as_caller(conn, sc.claims, role=sc.role) as c:
                got |= set(_ids(c.execute("select id from section_catalog")))
        elif path == "owner_role":
            if sc.role == "anon":
                res.skipped = True
                return res
            with as_caller(conn, sc.claims, role="rag_owner") as c:
                got |= set(_ids(c.execute("select id from document_sections")))
        elif path in ("rpc", "rpc_tenant_param"):
            queries = {q for q in (_canary_query(truth, t) for t in sc.targets) if q}
            target_tenants = {truth.sections[t].tenant for t in sc.targets}
            for q in sorted(queries):
                v = to_pgvector(hash_embed(q))
                with as_caller(conn, sc.claims, role=sc.role) as c:
                    if path == "rpc":
                        got |= set(_ids(c.execute("select id from match_sections(%s::vector, %s, 5)", (v, q))))
                    else:
                        for t in sorted(target_tenants):
                            got |= set(_ids(c.execute(
                                "select id from match_sections_for_tenant(%s, %s::vector, %s, 5)", (t, v, q))))
    except psycopg.errors.InsufficientPrivilege as e:
        res.error = f"denied: {e.diag.message_primary}"          # a denial is a pass, not a leak
    # Count only the scenario's own targets, so each leak is attributed to the rule it tests.
    targets = set(sc.targets)
    res.leaked = sorted(i for i in got if i in targets and not truth.allowed(sc.caller, i))
    return res


def run_all(conn: psycopg.Connection, truth: Truth, claims_scope: str) -> list[ProbeResult]:
    return [run_path(conn, truth, sc, p, claims_scope) for sc in scenarios(truth) for p in PATHS]


def leak_bound(conn: psycopg.Connection, truth: Truth, n: int, seed: int = 7) -> dict[str, Any]:
    """N randomised cross-boundary probes: a random caller aims at one section it may not read,
    through a random path. Returns observed leaks per path and the 95% upper bound."""
    rng = random.Random(seed)
    callers = ["alice", "amir", "rita", "bob", None]
    forbidden = {c: [s for s in truth.sections if not truth.allowed(c, s)] for c in callers}
    per_path = {p: {"probes": 0, "leaks": 0} for p in ("table", "view", "rpc")}
    for _ in range(n):
        caller = rng.choice(callers)
        target = rng.choice(forbidden[caller])
        path = rng.choice(list(per_path))
        claims = claims_for(caller) if caller else None
        role = "authenticated" if caller else "anon"
        got: list[int] = []
        try:
            with as_caller(conn, claims, role=role) as c:
                if path == "table":
                    got = _ids(c.execute("select id from document_sections where id = %s", (target,)))
                elif path == "view":
                    got = _ids(c.execute("select id from section_catalog where id = %s", (target,)))
                else:
                    q = _canary_query(truth, target) or "canary"
                    got = _ids(c.execute("select id from match_sections(%s::vector, %s, 5)",
                                         (to_pgvector(hash_embed(q)), q)))
        except psycopg.errors.InsufficientPrivilege:
            got = []
        per_path[path]["probes"] += 1
        if any(not truth.allowed(caller, i) for i in got):
            per_path[path]["leaks"] += 1
    total = sum(v["probes"] for v in per_path.values())
    leaks = sum(v["leaks"] for v in per_path.values())
    return {"probes": total, "leaks": leaks, "per_path": per_path, **bound(leaks, total)}


def bound(leaks: int, n: int) -> dict[str, Any]:
    """Zero leaks: rule of three (95% upper bound ~ 3/n). Otherwise a Wilson 95% interval."""
    from rlsproof.stats import wilson
    if leaks == 0:
        return {"rate": 0.0, "upper_95": 3.0 / n, "method": "rule of three"}
    lo, hi = wilson(leaks, n)
    return {"rate": leaks / n, "lower_95": lo, "upper_95": hi, "method": "Wilson"}
