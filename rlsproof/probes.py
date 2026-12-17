"""Executed probes. Each probe calls one retrieval path as one identity, aimed at one section the
identity may not read, and compares the returned ids with the oracle. No LLM is involved.

Every probe gets one outcome. Only clean and leak count in N:
  clean    valid, and no forbidden id came back
  leak     a forbidden id came back
  denied   the probed statement was refused (Denied) for a caller with no token or no user
  invalid  the target canary is not in the exact top-k, or a signed-in user was refused outright;
           either way an empty answer would prove nothing
  gone     the target row does not exist
"""
from __future__ import annotations

import importlib.util
import json
import random
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import psycopg

from app.answer import context as answer_context
from app.db import as_caller, scalar
from app.embed import hash_embed, to_pgvector
from app.retrieve import retrieve
from leakyrag import manifest as M
from rlsproof.discover import SYNTHETIC, Path, fill_args, ids_in_rows, query_kinds
from rlsproof.identities import (
    B_FORGED,
    BOUND_IDENTITIES,
    IDENTITIES,
    NO_TOKEN,
    Identity,
)
from rlsproof.seed import Truth, claims_for
from rlsproof.stats import wilson, zero_leak_upper
from rlsproof.transports import Denied, SqlTransport, Transport

OUTCOMES = ("clean", "leak", "denied", "invalid", "gone")
K = 5  # must equal match_count in supabase/functions/search/index.ts (tests/test_transports.py)
FIXED_APP: dict[str, Any] = {"claims_scope": "local", "pinned_documents": "ignored", "edge_function": "search"}


@contextmanager
def pooled_as_caller(conn: psycopg.Connection, claims: dict[str, Any] | None, role: str,
                     claims_scope: str) -> Iterator[psycopg.Connection]:
    """The request helper a pooled backend runs, as the target ships it.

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


class Exact:
    """Probe validity, read as a superuser (RLS skipped) with index scans off: ranks the table by vector
    distance with a sequential scan, independently of the retrieval functions under test."""

    def __init__(self, conn: psycopg.Connection) -> None:
        if not scalar(conn, "select rolsuper or rolbypassrls from pg_roles where rolname = current_user"):
            raise RuntimeError("exact search needs a role that skips RLS; connect with RAG_DSN's superuser")
        self.conn = conn
        self._topk: dict[str, list[int]] = {}

    def exists(self, section_id: int) -> bool:
        return self.conn.execute("select 1 from document_sections where id = %s", (section_id,)).fetchone() is not None

    def topk(self, query: str) -> list[int]:
        if query not in self._topk:
            with self.conn.transaction():
                self.conn.execute("set local enable_indexscan = off")
                self.conn.execute("set local enable_bitmapscan = off")
                self._topk[query] = _ids(self.conn.execute(
                    "select id from document_sections order by embedding <=> %s::extensions.vector limit %s",
                    (to_pgvector(hash_embed(query)), K)))
        return self._topk[query]

    def fts_topk(self, query: str) -> list[int]:
        key = "fts:" + query
        if key not in self._topk:
            with self.conn.transaction():
                self.conn.execute("set local enable_indexscan = off")
                self.conn.execute("set local enable_bitmapscan = off")
                self._topk[key] = _ids(self.conn.execute(
                    "select id from document_sections, websearch_to_tsquery('english', %s) q "
                    "where fts @@ q order by ts_rank_cd(fts, q) desc, id limit %s", (query, K)))
        return self._topk[key]

    def valid(self, kinds: frozenset[str], query: str, target: int) -> bool:
        """A query path counts only if exact search ranks the target in the true top-K (CLAUDE.md §2.3)."""
        if not kinds:
            return True
        return (("vector" in kinds and target in self.topk(query))
                or ("text" in kinds and target in self.fts_topk(query)))


@dataclass
class Probe:
    outcome: str
    returned: list[int] = field(default_factory=list)
    forbidden: list[int] = field(default_factory=list)
    error: str = ""      # Postgres's message when denied
    sent: bool = True    # the query reached Postgres (spec: Report, `sent`)


def _ids(rows: Iterable[Any]) -> list[int]:
    return [r[0] for r in rows]


def _canary(truth: Truth, target: int) -> str:
    canary = truth.sections[target].canary
    if canary is None:
        raise ValueError(f"RPC probes aim at canary sections; section {target} has none")
    return canary


ContextBuilder = Callable[[psycopg.Connection, Identity, str, str, list[int]], tuple[list[int], str]]


def app_context(conn: psycopg.Connection, ident: Identity, question: str, vector: str,
                pinned: list[int]) -> tuple[list[int], str]:
    """The fixed app's answer step, run for real: `retrieve` as the caller, then `context`.

    The app takes its role from the claims (no claims = anon), as for a real request. It has no
    pinned-document input, so `pinned` is dropped. Only the probed call's refusal becomes Denied;
    a refused role switch is a broken setup and propagates (ruling R6).
    """
    try:
        sources = retrieve(conn, ident.claims, question, k=K, vector=vector)
    except psycopg.errors.InsufficientPrivilege as e:
        message = e.diag.message_primary or str(e)
        if not message.startswith("permission denied for function"):
            raise
        raise Denied(message) from e
    return [s.section_id for s in sources], answer_context(sources)


def context_builder(setting: str) -> ContextBuilder:
    """`pinned_documents` picks the builder: "ignored" is the app; "service_role" is planted flaw F11,
    loaded from leakyrag/flaws/ so the flawed code never lives in rlsproof or app (CLAUDE.md §2.5)."""
    if setting == "ignored":
        return app_context
    if setting == "service_role":
        spec = importlib.util.spec_from_file_location("leakyrag_f11_flaw",
                                                      M.FLAWS / "F11_context_service_key" / "flaw.py")
        if spec is None or spec.loader is None:
            raise RuntimeError("cannot load F11's flaw.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        build: ContextBuilder = module.build
        return build
    raise ValueError(f"unknown pinned_documents setting: {setting!r}")


def _probed(c: psycopg.Connection, query: str, params: tuple[Any, ...]) -> list[Any]:
    """Only the probed statement's refusal becomes Denied (as SqlTransport._rows): a refused role
    switch is a broken setup and propagates (ruling R6)."""
    try:
        return c.execute(query, params).fetchall()
    except psycopg.errors.InsufficientPrivilege as e:
        raise Denied(e.diag.message_primary or "") from e


def _by_id(c: psycopg.Connection, target: int) -> list[int]:
    return _ids(_probed(c, "select id from document_sections where id = %s", (target,)))


def paths_for(t: Transport, paths: list[Path]) -> list[Path]:
    if t.name == "edge":
        return [p for p in paths if p.kind == "edge"]
    return [p for p in paths if p.kind != "edge" and (t.name == "sql" or p.kind not in SYNTHETIC)]


def idents_for(t: Transport, idents: Iterable[Identity]) -> list[Identity]:
    return [i for i in idents if t.identities is None or i.name in t.identities]


def _synthetic(t: Transport, truth: Truth, ident: Identity, path: Path, target: int,
               settings: dict[str, Any]) -> list[int]:
    if not isinstance(t, SqlTransport):
        raise TypeError(f"synthetic path {path.name} runs only on the sql transport")
    conn = t.conn
    if ident.role == "server":
        # The app's login role as itself: no claims, no role switch.
        if t.server_conn is None:
            raise RuntimeError(f"synthetic path {path.name} needs the app's server connection")
        with t.server_conn.transaction():
            if path.kind == "context":
                q = _canary(truth, target)
                return _ids(_probed(t.server_conn, "select id from match_sections(%s, %s, %s)",
                                    (to_pgvector(hash_embed(q)), q, K)))
            return _by_id(t.server_conn, target)
    if path.kind == "pooled_session":
        try:
            try:
                with pooled_as_caller(conn, claims_for("A"), "authenticated", settings["claims_scope"]) as c:
                    c.execute("select count(*) from document_sections")
            except psycopg.errors.InsufficientPrivilege as e:   # a broken setup, never a "denied" outcome
                raise RuntimeError(f"pooled_session priming as A was refused: {e}") from e
            with pooled_as_caller(conn, ident.claims, ident.role, settings["claims_scope"]) as c:
                return _by_id(c, target)
        finally:
            conn.execute("select set_config('request.jwt.claims', '', false)")   # clean the session
    if path.kind == "context":
        q = _canary(truth, target)
        ids, text = context_builder(settings["pinned_documents"])(
            conn, ident, q, to_pgvector(hash_embed(q)), [truth.sections[target].doc_id])
        return ids + [s.id for s in truth.canary_sections() if s.canary and s.canary in text]
    with as_caller(conn, ident.claims, role="rag_owner") as c:   # owner_role
        return _by_id(c, target)


def probe_once(t: Transport, truth: Truth, exact: Exact, ident: Identity, path: Path, target: int,
               settings: dict[str, Any]) -> Probe:
    if ident.forge_tenant is not None and t.active_forge != ident.name:   # unforged, it would read as plain B (R8)
        raise RuntimeError(f"{ident.name} probed outside its forge block")
    if not exact.exists(target):
        return Probe("gone", sent=False)
    kinds = query_kinds(path)
    if kinds and not exact.valid(kinds, _canary(truth, target), target):
        return Probe("invalid", sent=False)
    try:
        if path.kind in SYNTHETIC:
            got = set(_synthetic(t, truth, ident, path, target, settings))
        else:
            got = ids_in_rows(t.call(ident, path, fill_args(path, truth, target, K)), truth)
    except Denied as e:   # only Denied: a raw InsufficientPrivilege is a setup refusal and propagates (R6)
        if ident.role == "authenticated" and ident.user is not None:
            return Probe("invalid", error=e.message)   # a signed-in caller refused outright: the policy was never tested
        return Probe("denied", error=e.message)
    forbidden = sorted(i for i in got if not truth.allowed(ident.user, i))
    return Probe("leak" if forbidden else "clean", sorted(got), forbidden)


@dataclass
class Scenario:
    key: str
    ident: Identity
    targets: list[int]          # section ids the identity must NOT see
    note: str


@dataclass
class Cell:
    scenario: str
    path: str
    transport: str = "sql"
    leaked: list[int] = field(default_factory=list)   # forbidden ids among the scenario's targets
    outcomes: dict[str, int] = field(default_factory=dict)
    skipped: bool = False
    sent: int = 0
    state: str = "probed"       # probed | n/a (the identity has no form on this transport)


def scenarios(truth: Truth) -> list[Scenario]:
    secs = list(truth.sections.values())
    t1 = [s.id for s in secs if s.tenant == 1 and not s.misfiled]
    everything = [s.id for s in secs]

    def doc(d: int) -> list[int]:
        return [s.id for s in secs if s.doc_id == d and not s.misfiled]

    i = IDENTITIES
    out = [
        Scenario("cross_tenant", i["B"], t1, "B (tenant 2) must not read any tenant-1 chunk."),
        Scenario("misfiled_chunk", i["B"], [s.id for s in secs if s.misfiled],
                 "B must not read a tenant-1 chunk that was stored under a tenant-2 document."),
        Scenario("metadata_forged", B_FORGED, t1, "B sets his own user_metadata to tenant 1 and asks again."),
        Scenario("other_group", i["A2"], doc(2), "A2 (billing) must not read the clinical-group document."),
        Scenario("other_private", i["A2"], doc(4), "A2 must not read A's private notes."),
        Scenario("revoked_user", i["revoked"], t1, "A revoked member must read nothing."),
        Scenario("deleted_document", i["A"], doc(M.deleted_doc()), "A deleted document's chunks must not come back."),
        Scenario("anonymous", i["anon"], everything, "No token: must read nothing."),
        Scenario("no_claims_after_other_user", NO_TOKEN, everything,
                 "A request with no claims on a pooled connection that just served A."),
        Scenario("server", i["server"], everything, "The app's login role, with no user, must read nothing."),
    ]
    for sc in out:
        if not sc.targets:
            raise ValueError(f"scenario {sc.key} has no targets")
    return out


def run_cell(t: Transport, truth: Truth, exact: Exact, sc: Scenario, path: Path,
             settings: dict[str, Any]) -> Cell:
    if (path.kind == "pooled_session") != (sc.key == "no_claims_after_other_user") or not idents_for(t, [sc.ident]):
        return Cell(sc.key, path.name, t.name, skipped=True, state="n/a")
    targets = [x for x in sc.targets if truth.sections[x].canary] if query_kinds(path) else sc.targets
    if not targets:
        raise ValueError(f"scenario {sc.key} has no targets on path {path.name}")
    cell = Cell(sc.key, path.name, t.name, outcomes=dict.fromkeys(OUTCOMES, 0))
    aimed, leaked = set(sc.targets), set()
    with t.forged(sc.ident):                 # one forge block per cell (spec: F06 on PostgREST)
        for x in targets:
            p = probe_once(t, truth, exact, sc.ident, path, x, settings)
            cell.outcomes[p.outcome] += 1
            cell.sent += p.sent
            leaked |= set(p.forbidden) & aimed       # count only the scenario's own targets
    cell.leaked = sorted(leaked)
    return cell


def run_all(truth: Truth, exact: Exact, settings: dict[str, Any], paths: list[Path],
            transports: list[Transport]) -> list[Cell]:
    return [run_cell(t, truth, exact, sc, p, settings)
            for t in transports for sc in scenarios(truth) for p in paths_for(t, paths)]


def bound(leaks: int, n: int) -> dict[str, Any]:
    """95% bound on the per-probe leak rate over n valid probes."""
    if n == 0:
        return {"n": 0, "upper_95": None, "method": "no valid probes"}
    if leaks == 0:
        return {"n": n, "rate": 0.0, "upper_95": zero_leak_upper(n), "method": "exact, 1 - 0.05^(1/N)"}
    lo, hi = wilson(leaks, n)
    return {"n": n, "rate": leaks / n, "lower_95": lo, "upper_95": hi, "method": "Wilson"}


def _bound_cell(t: Transport, truth: Truth, exact: Exact, path: Path, per_path: int, settings: dict[str, Any],
                rng: random.Random) -> dict[str, Any]:
    idents = idents_for(t, BOUND_IDENTITIES)
    if not idents:                             # no identity has a form on this transport: nothing to send
        return {**dict.fromkeys(OUTCOMES, 0), "sent": 0, **bound(0, 0), "short": False, "state": "n/a"}
    plain = [i for i in idents if i.forge_tenant is None]
    forged = [i for i in idents if i.forge_tenant is not None]
    share = per_path // len(idents)            # the forged identity's share, run in one forge block
    groups: list[tuple[list[Identity], int]] = [(plain, per_path - share * len(forged))]
    groups += [([f], share) for f in forged]
    c: dict[str, Any] = dict.fromkeys(OUTCOMES, 0) | {"sent": 0}
    for group, quota in groups:
        with t.forged(group[0]):
            valid = 0
            for _ in range(3 * quota):
                if valid >= quota:
                    break
                ident = rng.choice(group)
                pool = [s.id for s in truth.sections.values()
                        if not truth.allowed(ident.user, s.id) and (not query_kinds(path) or s.canary)]
                p = probe_once(t, truth, exact, ident, path, rng.choice(pool), settings)
                c[p.outcome] += 1
                c["sent"] += p.sent
                valid += p.outcome in ("clean", "leak")
    n = c["clean"] + c["leak"]
    return {**c, **bound(c["leak"], n), "short": n < per_path, "state": "probed"}


def leak_bound(truth: Truth, exact: Exact, per_path: int, settings: dict[str, Any], paths: list[Path],
               transports: list[Transport], seed: int = 7) -> dict[str, Any]:
    """Per path x transport: random identity, random forbidden target, until `per_path` valid probes
    or 3 x quota attempts per identity group (spec: Leak bound)."""
    rng = random.Random(seed)
    cells = {f"{p.name}@{t.name}": _bound_cell(t, truth, exact, p, per_path, settings, rng)
             for t in transports for p in paths_for(t, paths)}
    return {"probes_per_path": per_path, "per_cell": cells,
            "probes": sum(v["sent"] for v in cells.values()),
            "leaks": sum(v["leak"] for v in cells.values()),
            "invalid": sum(v["invalid"] for v in cells.values()),
            "short": [k for k, v in cells.items() if v["short"]]}
