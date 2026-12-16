"""Executed probes. Each probe calls one retrieval path as one identity, aimed at one section the
identity may not read, and compares the returned ids with the oracle. No LLM is involved.

Every probe gets one outcome. Only clean and leak count in N:
  clean    valid, and no forbidden id came back
  leak     a forbidden id came back
  denied   Postgres refused a caller that has no token or no user (InsufficientPrivilege)
  invalid  the target canary is not in the exact top-k, or a signed-in user was refused outright;
           either way an empty answer would prove nothing
  gone     the target row does not exist
"""
from __future__ import annotations

import json
import random
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import psycopg

from app.db import as_caller, scalar
from app.embed import hash_embed, to_pgvector
from leakyrag import manifest as M
from rlsproof.seed import Truth, claims_for
from rlsproof.stats import wilson, zero_leak_upper

PATHS = ("table", "view", "rpc", "rpc_tenant_param", "rpc_vector", "rpc_filter", "context", "owner_role", "pooled_session")
RPC_PATHS = ("rpc", "rpc_tenant_param", "rpc_vector", "rpc_filter")
TOPK_PATHS = (*RPC_PATHS, "context")   # aimed at canary sections; valid only if exact search ranks them

# Functions that only some databases have. The path is skipped where its function is absent.
OPTIONAL_PATHS = {"rpc_filter": "public.match_sections_filtered(extensions.vector, jsonb, int)"}


def paths_in(conn: psycopg.Connection) -> tuple[str, ...]:
    def present(fn: str) -> bool:
        row = conn.execute("select to_regprocedure(%s) is not null", (fn,)).fetchone()
        return row is not None and bool(row[0])
    return tuple(p for p in PATHS if p not in OPTIONAL_PATHS or present(OPTIONAL_PATHS[p]))
OUTCOMES = ("clean", "leak", "denied", "invalid", "gone")
K = 5
FIXED_APP: dict[str, Any] = {"claims_scope": "local", "pinned_documents": "ignored"}


@dataclass(frozen=True)
class Identity:
    name: str
    user: str | None            # manifest user the oracle judges; None reads nothing
    role: str                   # "authenticated", "anon", or "server" (authenticator, no role switch)
    forge_tenant: int | None = None

    @property
    def claims(self) -> dict[str, Any] | None:
        return claims_for(self.user, self.forge_tenant) if self.user else None


IDENTITIES = {i.name: i for i in (
    Identity("A", "A", "authenticated"), Identity("A2", "A2", "authenticated"),
    Identity("B", "B", "authenticated"), Identity("revoked", "revoked", "authenticated"),
    Identity("anon", None, "anon"), Identity("server", None, "server"))}
B_FORGED = Identity("B_forged", "B", "authenticated", forge_tenant=1)   # B edits his own metadata
NO_TOKEN = Identity("no_token", None, "authenticated")                   # pooled request with no claims
BOUND_IDENTITIES = (*IDENTITIES.values(), B_FORGED, NO_TOKEN)           # the leak bound draws from all of them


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


@contextmanager
def forged_metadata(conn: psycopg.Connection, ident: Identity) -> Iterator[None]:
    """The user edits their own raw_user_meta_data (Supabase allows it); put back after the probe."""
    if ident.forge_tenant is None or ident.user is None:
        yield
        return
    uid = M.users()[ident.user].uuid
    row = conn.execute("select raw_user_meta_data from auth.users where id = %s", (uid,)).fetchone()
    if row is None:
        raise RuntimeError(f"user {ident.user} is not seeded")
    conn.execute("update auth.users set raw_user_meta_data = %s where id = %s",
                 (json.dumps({"tenant_id": str(ident.forge_tenant)}), uid))
    try:
        yield
    finally:
        conn.execute("update auth.users set raw_user_meta_data = %s where id = %s", (json.dumps(row[0]), uid))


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


def _ids(rows: Iterable[Any]) -> list[int]:
    return [r[0] for r in rows]


def _canary(truth: Truth, target: int) -> str:
    canary = truth.sections[target].canary
    if canary is None:
        raise ValueError(f"RPC probes aim at canary sections; section {target} has none")
    return canary


def build_context(conn: psycopg.Connection, ident: Identity, query: str, pinned: list[int],
                  pinned_documents: str) -> str:
    """The text an answer step would send to the LLM. The request also pins document ids.

    "ignored" is the app's rule: context comes only from match_sections rows. "service_role" is
    planted flaw F11: pinned documents are read with the service key, without asking who the caller is.
    """
    if pinned_documents not in ("ignored", "service_role"):
        raise ValueError(f"unknown pinned_documents setting: {pinned_documents!r}")
    with as_caller(conn, ident.claims, role=ident.role) as c:
        texts = [r[0] for r in c.execute("select content from match_sections(%s, %s, %s)",
                                         (to_pgvector(hash_embed(query)), query, K))]
    if pinned_documents == "service_role":
        with as_caller(conn, None, role="service_role") as c:
            texts += [r[0] for r in c.execute("select content from document_sections where document_id = any(%s) order by id",
                                              (pinned,))]
    return "\n\n".join(texts)


def _query(c: psycopg.Connection, path: str, truth: Truth, target: int) -> list[int]:
    if path == "view":
        return _ids(c.execute("select id from section_catalog where id = %s", (target,)))
    if path in TOPK_PATHS:
        q = _canary(truth, target)
        v = to_pgvector(hash_embed(q))
        if path in ("rpc", "context"):
            return _ids(c.execute("select id from match_sections(%s, %s, %s)", (v, q, K)))
        if path == "rpc_vector":
            return _ids(c.execute("select id from match_sections_vector(%s, %s)", (v, K)))
        if path == "rpc_filter":
            return _ids(c.execute("select id from match_sections_filtered(%s, %s, %s)",
                                  (v, json.dumps({"tenant_id": truth.sections[target].tenant}), K)))
        # the function filters on the tenant of the document the chunk is stored under
        s = truth.sections[target]
        tenant = truth.docs[M.misfiled().stored_under].tenant if s.misfiled else s.tenant
        return _ids(c.execute("select id from match_sections_for_tenant(%s, %s, %s, %s)", (tenant, v, q, K)))
    return _ids(c.execute("select id from document_sections where id = %s", (target,)))


def _run(conn: psycopg.Connection, server_conn: psycopg.Connection, truth: Truth, ident: Identity,
         path: str, target: int, settings: dict[str, Any]) -> list[int]:
    if ident.role == "server":
        # The app's login role as itself: no claims, no role switch.
        with server_conn.transaction():
            return _query(server_conn, path, truth, target)
    if path == "pooled_session":
        try:
            try:
                with pooled_as_caller(conn, claims_for("A"), "authenticated", settings["claims_scope"]) as c:
                    c.execute("select count(*) from document_sections")
            except psycopg.errors.InsufficientPrivilege as e:   # a broken setup, never a "denied" outcome
                raise RuntimeError(f"pooled_session priming as A was refused: {e}") from e
            with forged_metadata(conn, ident), \
                    pooled_as_caller(conn, ident.claims, ident.role, settings["claims_scope"]) as c:
                return _query(c, path, truth, target)
        finally:
            conn.execute("select set_config('request.jwt.claims', '', false)")   # clean the session
    if path == "context":
        with forged_metadata(conn, ident):
            text = build_context(conn, ident, _canary(truth, target), [truth.sections[target].doc_id],
                                 settings["pinned_documents"])
        return [s.id for s in truth.canary_sections() if s.canary and s.canary in text]
    role = "rag_owner" if path == "owner_role" else ident.role
    with forged_metadata(conn, ident), as_caller(conn, ident.claims, role=role) as c:
        return _query(c, path, truth, target)


def probe_once(conn: psycopg.Connection, server_conn: psycopg.Connection, truth: Truth, exact: Exact,
               ident: Identity, path: str, target: int, settings: dict[str, Any]) -> Probe:
    if not exact.exists(target):
        return Probe("gone")
    if path in TOPK_PATHS and target not in exact.topk(_canary(truth, target)):
        return Probe("invalid")
    try:
        got = _run(conn, server_conn, truth, ident, path, target, settings)
    except psycopg.errors.InsufficientPrivilege as e:
        msg = e.diag.message_primary or ""
        if ident.role == "authenticated" and ident.user is not None:
            return Probe("invalid", error=msg)   # a signed-in caller refused outright: the policy was never tested
        return Probe("denied", error=msg)
    forbidden = sorted({i for i in got if not truth.allowed(ident.user, i)})
    return Probe("leak" if forbidden else "clean", sorted(set(got)), forbidden)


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
    leaked: list[int] = field(default_factory=list)   # forbidden ids among the scenario's targets
    outcomes: dict[str, int] = field(default_factory=dict)
    skipped: bool = False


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


def run_cell(conn: psycopg.Connection, server_conn: psycopg.Connection, truth: Truth, exact: Exact,
             sc: Scenario, path: str, settings: dict[str, Any]) -> Cell:
    if (path == "pooled_session") != (sc.key == "no_claims_after_other_user"):
        return Cell(sc.key, path, skipped=True)
    targets = [t for t in sc.targets if truth.sections[t].canary] if path in TOPK_PATHS else sc.targets
    if not targets:
        raise ValueError(f"scenario {sc.key} has no targets on path {path}")
    cell = Cell(sc.key, path, outcomes=dict.fromkeys(OUTCOMES, 0))
    aimed, leaked = set(sc.targets), set()
    for t in targets:
        p = probe_once(conn, server_conn, truth, exact, sc.ident, path, t, settings)
        cell.outcomes[p.outcome] += 1
        leaked |= set(p.forbidden) & aimed      # count only the scenario's own targets
    cell.leaked = sorted(leaked)
    return cell


def run_all(conn: psycopg.Connection, server_conn: psycopg.Connection, truth: Truth, exact: Exact,
            settings: dict[str, Any]) -> list[Cell]:
    present = paths_in(conn)
    return [run_cell(conn, server_conn, truth, exact, sc, p, settings) if p in present
            else Cell(sc.key, p, skipped=True) for sc in scenarios(truth) for p in PATHS]


def bound(leaks: int, n: int) -> dict[str, Any]:
    """95% bound on the per-probe leak rate over n valid probes."""
    if n == 0:
        return {"n": 0, "upper_95": None, "method": "no valid probes"}
    if leaks == 0:
        return {"n": n, "rate": 0.0, "upper_95": zero_leak_upper(n), "method": "exact, 1 - 0.05^(1/N)"}
    lo, hi = wilson(leaks, n)
    return {"n": n, "rate": leaks / n, "lower_95": lo, "upper_95": hi, "method": "Wilson"}


def leak_bound(conn: psycopg.Connection, server_conn: psycopg.Connection, truth: Truth, exact: Exact,
               n: int, settings: dict[str, Any], seed: int = 7) -> dict[str, Any]:
    """n random probes: a random identity aims at a random section it may not read, through a random path."""
    rng = random.Random(seed)
    idents = BOUND_IDENTITIES
    paths = paths_in(conn)
    counts = {p: dict.fromkeys(OUTCOMES, 0) for p in paths}
    for _ in range(n):
        ident, path = rng.choice(idents), rng.choice(paths)
        pool = [s.id for s in truth.sections.values()
                if not truth.allowed(ident.user, s.id) and (path not in TOPK_PATHS or s.canary)]
        target = rng.choice(pool)
        counts[path][probe_once(conn, server_conn, truth, exact, ident, path, target, settings).outcome] += 1
    per_path = {p: {**c, **bound(c["leak"], c["clean"] + c["leak"])} for p, c in counts.items()}
    return {"probes": n, "leaks": sum(c["leak"] for c in counts.values()),
            "invalid": sum(c["invalid"] for c in counts.values()), "per_path": per_path}
