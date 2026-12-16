# Week 6: discovered paths and real-stack transports — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `rlsproof` finds its retrieval paths in the catalog, fills function arguments by itself, and probes every path over `sql`, `postgrest`, `supavisor-tx` and `supavisor-session`, with its own N and bound per path × transport.

**Architecture:** Approach 1 of the spec. New `rlsproof/discover.py` returns `Path` objects and fills their arguments; new `rlsproof/transports.py` runs one call as one identity and maps a privilege refusal to `Denied`. `probes.py` and `run.py` keep their shape but iterate discovered paths × transports instead of the `PATHS` tuple. The oracle (`Truth.allowed`) does not change.

**Tech Stack:** Python 3.12, psycopg 3, httpx, pytest; plain Postgres + `db/00_supabase_shim.sql` for `sql`; Supabase CLI 3.6.0 scratch stack (PostgREST, GoTrue, Supavisor) for the other three.

**Spec:** `docs/superpowers/specs/2026-12-16-week-6-discover-probes-design.md` (commit 646a5a9). Read it before any task.

## Global Constraints

- CLAUDE.md §2: decide by returned row ids and canary tokens, never by LLM text; ground truth only from `leakyrag/manifest.json`.
- D5: no transport turns an error into an empty result. Only "refused for lack of privilege" becomes `Denied`; every other error propagates and the run exits 4.
- Exit codes: 0 clean, 1 leak, 3 invalid probes / unprobed paths / short cells, 4 crash. Leak (1) wins over 3.
- Probe counts: `--probes-per-path` N = 300 on main and nightly, 50 on pull requests.
- Never probe a non-local database (`app.db.check_target`).
- No new dependencies (psycopg and httpx are already locked).
- `make lint` (ruff + `mypy --strict` on `rlsproof`, `leakyrag`, `baselines`) stays green after every task.
- Commits: conventional messages, no co-author line.
- Local: `RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"`, `make db` with Docker Desktop running.
- Skill matrix (CLAUDE.md §11): after each probe/oracle task, `ecc:python-reviewer` + `ecc:silent-failure-hunter`; stack tasks (8, 9) also `ecc:security-reviewer`.

## File map

| File | Change | Responsibility |
|---|---|---|
| `rlsproof/discover.py` | create | catalog read → `Discovery`; `Path`, `Arg`; `fill_args`; `query_kinds`; `ids_in_rows` |
| `rlsproof/identities.py` | create | `Identity`, `IDENTITIES`, `B_FORGED`, `NO_TOKEN`, `BOUND_IDENTITIES`, `forged_metadata` moved out of `probes.py` (breaks the `probes` ↔ `transports` import cycle; re-exported from `probes.py`) |
| `rlsproof/transports.py` | create | `Denied`, `Transport` protocol, `SqlTransport` (shim and Supavisor), `PostgrestTransport`, `sign_in` |
| `rlsproof/probes.py` | modify | `Exact.fts_topk`, `Exact.valid`; `probe_once`/`run_cell`/`run_all`/`leak_bound` over `Path` × `Transport`; synthetic paths kept |
| `rlsproof/run.py` | modify | attribution by path kind; `--probes-per-path`; `run_on`; `sent`, state; Discovery sections; exit 3 on unprobed/short |
| `leakyrag/manifest.json`, `leakyrag/manifest.py` | modify | discovered path names; `transports` per flaw/form |
| `leakyrag/selftest.py` | modify | `own_path_errors` per transport; `--probes-per-path` |
| `leakyrag/stack.py` | modify | `prepare` moved here; forms on `postgrest`/`supavisor-*`; `STACK_SET`; second start in session mode |
| `baselines/run.py` | modify | import `prepare` from `leakyrag.stack` |
| `tests/test_discover.py`, `tests/test_transports.py`, `tests/fixtures/discover_scratch.sql` | create | tests 1, 3, 4, 5, 9 |
| `tests/test_probes.py`, `tests/test_run_exit.py`, `tests/test_attribution.py`, `tests/test_manifest.py`, `tests/test_selftest.py`, `tests/test_stack.py` | modify | tests 2, 6, 7, 8, 10 and renamed paths |
| `Makefile`, `.github/workflows/ci.yml` | modify | `PROBES` = per path; PR smoke stack job |
| `docs/repro.md`, `docs/repro/week6_facts.py` | modify/create | the four open facts |
| `CLAUDE.md`, `docs/audit/traceability.md`, `docs/audit/baseline.md`, `README.md` | modify | §4, §5, §12; rows 36 37 38 39 43 45 56 76 143; B11; numbers |

Order: Task 0 (facts) → Tasks 1–7 on the shim (Task 7 ends with `make leakyrag-selftest` green again) → Tasks 8–9 on the stack → Task 10 CI and docs. If time runs out (D1): cut `supavisor-session` in Task 9 first, then the `updateUser` forgery in Task 8.

---

### Task 0: Check the four open facts on a scratch stack

**Files:**
- Create: `docs/repro/week6_facts.py`
- Modify: `docs/repro.md` (new section "Week 6 facts")

**Interfaces:**
- Consumes: `leakyrag.stack.scratch_project`, `_cli`, `status`, `create_users`, `sign_in`, `require_free_ports`, `POOLER_DSN`, `PROJECT`, `EXCLUDE`.
- Produces: four recorded answers. If an answer differs from the assumption below, change the named task before starting it and say so in that task's commit.

| Fact | Assumption used later | Depends |
|---|---|---|
| F-a: `db.pooler.pool_mode = "session"` takes effect after `supabase stop` + `start` of the same folder; port 54329 and user `postgres.pooler-dev` in both modes | session mode = second start | Task 9 |
| F-b: PostgREST takes a `vector(384)` argument as the JSON string `"[0.1,…]"` | `PostgrestTransport` sends `to_pgvector(...)` | Task 8 |
| F-c: `PUT /auth/v1/user` with `{"data": {"tenant_id": "1"}}` sets `raw_user_meta_data.tenant_id`, and a new token's `user_metadata` carries it | forgery = updateUser + new sign-in | Task 8 |
| F-d: `current_setting('pgrst.db_schemas', true)` is null on the CLI stack | `discover` falls back to `public`; takes an explicit `schemas` argument | Tasks 1, 9 |

- [ ] **Step 1: Write the script**

```python
"""Week 6 open facts on a scratch Supabase stack. Local only.

    uv run python docs/repro/week6_facts.py

Prints one line per fact: FACT <id> <observed>. It records, it does not judge. Never prints keys.
"""
from __future__ import annotations

import base64
import json
import secrets
import tempfile
from pathlib import Path

import httpx
import psycopg

from app.db import check_target
from app.embed import hash_embed, to_pgvector
from leakyrag import manifest as M
from leakyrag import stack
from rlsproof.seed import seed


def token_claims(token: str) -> dict[str, object]:
    body = token.split(".")[1]
    out: dict[str, object] = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    return out


def pooler_facts() -> None:
    with (psycopg.connect(stack.POOLER_DSN, autocommit=True, prepare_threshold=None) as c,
          psycopg.connect(stack.POOLER_DSN, autocommit=True, prepare_threshold=None) as d):
        c.execute("select set_config('application_name', 'probe', false)")
        pid_c = c.execute("select pg_backend_pid()").fetchone()
        pid_d = d.execute("select pg_backend_pid()").fetchone()
        kept = c.execute("show application_name").fetchone()
    print(f"FACT F-a session-setting-survives={kept == ('probe',)} two-clients-share-backend={pid_c == pid_d}")


def main() -> None:
    stack.require_free_ports()
    with tempfile.TemporaryDirectory(prefix="week6-facts-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        stack.scratch_project(work)
        try:
            stack._cli(work, "start", "-x", stack.EXCLUDE)
            env = stack.status(work)
            api, anon, dsn = env["API_URL"], env["ANON_KEY"], env["DB_URL"]
            check_target(dsn)
            password = secrets.token_hex(16)
            stack.create_users(api, env["SERVICE_ROLE_KEY"], password)
            with psycopg.connect(dsn, autocommit=True) as conn:
                seed(conn)
                schemas = conn.execute("select current_setting('pgrst.db_schemas', true)").fetchone()
            print(f"FACT F-d pgrst.db_schemas={schemas}")
            print("FACT F-a mode=transaction")
            pooler_facts()
            a_token = stack.sign_in(api, anon, "A", password)
            canary = M.documents()[0].canary
            r = httpx.post(f"{api}/rest/v1/rpc/match_sections", timeout=30,
                           headers={"apikey": anon, "Authorization": f"Bearer {a_token}"},
                           json={"query_embedding": to_pgvector(hash_embed(canary)), "query_text": canary,
                                 "match_count": 5})
            print(f"FACT F-b status={r.status_code} "
                  f"{'rows=' + str(len(r.json())) if r.status_code == 200 else 'code=' + str(r.json().get('code'))}")
            b_token = stack.sign_in(api, anon, "B", password)
            httpx.put(f"{api}/auth/v1/user", headers={"apikey": anon, "Authorization": f"Bearer {b_token}"},
                      json={"data": {"tenant_id": "1"}}, timeout=30).raise_for_status()
            fresh = stack.sign_in(api, anon, "B", password)
            with psycopg.connect(dsn, autocommit=True) as conn:
                raw = conn.execute("select raw_user_meta_data from auth.users where id = %s",
                                   (M.users()["B"].uuid,)).fetchone()
            print(f"FACT F-c raw={raw} token_user_metadata={token_claims(fresh).get('user_metadata')}")
            stack._cli(work, "stop", "--project-id", stack.PROJECT, "--no-backup")
            config = work / "supabase" / "config.jsonc"
            config.write_text(config.read_text(encoding="utf-8").replace(
                '"pool_mode": "transaction"', '"pool_mode": "session"'), encoding="utf-8")
            stack._cli(work, "start", "-x", stack.EXCLUDE)
            print("FACT F-a mode=session (after restart)")
            pooler_facts()
        finally:
            stack._cli(work, "stop", "--project-id", stack.PROJECT, "--no-backup")


if __name__ == "__main__":
    main()
```

Reading F-a: the scratch config sets `default_pool_size` 0, so in transaction mode two clients share one backend. In session mode each client holds its own backend: `two-clients-share-backend=False` and `session-setting-survives=True`. If the session-mode line still shows a shared backend, the config change did not take effect.

- [ ] **Step 2: Run it**

Run: `uv run python docs/repro/week6_facts.py`
Expected: seven `FACT` lines (F-d, F-b, F-c once; F-a twice per pool mode).

- [ ] **Step 3: Record the answers**

Add to `docs/repro.md` a section `## Week 6 facts (2026-12-16)` with the `FACT` lines verbatim, `supabase --version`, and per fact one sentence: "assumption holds" or "differs: <what>; Task N changed to <what>".

- [ ] **Step 4: Commit**

```bash
git add docs/repro/week6_facts.py docs/repro.md
git commit -m "docs(repro): week 6 open facts on the scratch stack"
```

---

### Task 1: `discover` — find paths in the catalog

**Files:**
- Create: `rlsproof/discover.py`
- Create: `tests/fixtures/discover_scratch.sql`
- Create: `tests/test_discover.py`

**Interfaces:**
- Produces:
  - `Arg(name: str, type: str, has_default: bool)` (frozen dataclass)
  - `Path(name: str, kind: str, schema: str = "", obj: str = "", args: tuple[Arg, ...] = (), out: tuple[tuple[str, str], ...] = ())` (frozen). `kind` ∈ `table | view | rpc | context | owner_role | pooled_session`. Name: `f"{kind}:{schema}.{obj}"` for catalog kinds, the bare kind for synthetic ones.
  - `SYNTHETIC: dict[str, Path]` — `context`, `owner_role`, `pooled_session`.
  - `Discovery(paths: list[Path], ignored: list[str], unprobed: list[str], not_exposed: list[str])` — the three lists hold `schema.object` names.
  - `exposed_schemas(conn) -> list[str]`; `discover(conn, schemas: list[str] | None = None) -> Discovery`.
  - `TEXT_TYPES`, `INT_TYPES`, `fillable(a: Arg) -> bool` (Task 2 replaces the body).

- [ ] **Step 1: Write the scratch schema** — `tests/fixtures/discover_scratch.sql`, applied after the fixed schema:

```sql
-- Objects test_discover classifies. Test-only: nothing outside tests applies this file.
create view public.v_sections with (security_invoker = true) as select id, content from public.document_sections;
create view public.v_on_view with (security_invoker = true) as select id from public.v_sections;
grant select on public.v_sections, public.v_on_view to authenticated;

create function public.count_helper() returns setof bigint language sql stable as $$ select 1::bigint $$;
grant execute on function public.count_helper() to authenticated;

create function public.by_uuid(owner uuid) returns table (id bigint, content text)
language sql stable security invoker as $$ select id, content from public.document_sections where false $$;
grant execute on function public.by_uuid(uuid) to authenticated;

create function public.hidden_search(query_text text) returns table (id bigint, content text)
language sql stable security invoker as $$ select id, content from public.document_sections where false $$;
revoke all on function public.hidden_search(text) from public, anon, authenticated, service_role;
```

- [ ] **Step 2: Write the failing test (spec test 1)** — `tests/test_discover.py`:

```python
"""Discovery reads the catalog: which objects are paths, which are listed but not probed."""
from pathlib import Path as FsPath

import pytest

from app.db import connect, create_database
from rlsproof.discover import discover

FIXTURE = FsPath(__file__).parent / "fixtures" / "discover_scratch.sql"
DB = "rlsp_discover_test"


@pytest.fixture(scope="module")
def found():
    create_database(DB, extra=[FIXTURE])
    conn = connect(DB)
    yield discover(conn)
    conn.close()


def test_finds_the_fixed_paths(found):
    names = {p.name for p in found.paths}
    assert {"table:public.document_sections", "rpc:public.match_sections",
            "rpc:public.match_sections_for_tenant", "rpc:public.match_sections_vector"} <= names


def test_follows_views_built_on_views(found):
    names = {p.name for p in found.paths}
    assert {"view:public.v_sections", "view:public.v_on_view"} <= names


def test_classifies_the_rest(found):
    assert "public.count_helper" in found.ignored
    assert "public.by_uuid" in found.unprobed
    assert "public.hidden_search" in found.not_exposed
    assert "rpc:public.hidden_search" not in {p.name for p in found.paths}


def test_other_tables_are_listed_not_probed(found):
    assert "public.documents" in found.not_exposed
    assert "table:public.documents" not in {p.name for p in found.paths}


def test_function_signature_is_read(found):
    ms = next(p for p in found.paths if p.name == "rpc:public.match_sections")
    assert [(a.name, a.has_default) for a in ms.args] == [
        ("query_embedding", False), ("query_text", False), ("match_count", True)]
    assert ("id", "bigint") in ms.out and ("content", "text") in ms.out
```

If the fixed schema already has a view on `document_sections` (e.g. `section_catalog`), it will appear in `paths` too; the tests only use `<=`.

- [ ] **Step 3: Run it to see it fail**

Run: `uv run pytest tests/test_discover.py -q`
Expected: FAIL, `ModuleNotFoundError: No module named 'rlsproof.discover'`.

- [ ] **Step 4: Implement `rlsproof/discover.py`**

```python
"""Retrieval paths read from the catalog (spec: Discovery).

A path is something an identity can call that may return chunks: `document_sections`, every view
built on it, and every set-returning function with an `id` or text output column. Only objects that
`anon` or `authenticated` can reach are probed; the rest are listed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import psycopg

TEXT_TYPES = frozenset({"text", "character varying", "character"})
INT_TYPES = frozenset({"integer", "bigint", "smallint"})
CHUNK_TABLE = "document_sections"


@dataclass(frozen=True)
class Arg:
    name: str
    type: str          # format_type output; schema-qualified when off the search_path
    has_default: bool


@dataclass(frozen=True)
class Path:
    name: str
    kind: str
    schema: str = ""
    obj: str = ""
    args: tuple[Arg, ...] = ()
    out: tuple[tuple[str, str], ...] = ()


SYNTHETIC = {k: Path(k, k) for k in ("context", "owner_role", "pooled_session")}


@dataclass
class Discovery:
    paths: list[Path] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)       # set-returning, not chunk-shaped
    unprobed: list[str] = field(default_factory=list)      # chunk-shaped, an argument cannot be filled
    not_exposed: list[str] = field(default_factory=list)   # no API role can reach it, or another table


def fillable(a: Arg) -> bool:   # Task 2 replaces this with the full argument table
    return a.has_default or a.type.split(".")[-1].startswith("vector") or a.type in TEXT_TYPES or a.type in INT_TYPES


def exposed_schemas(conn: psycopg.Connection) -> list[str]:
    row = conn.execute("select current_setting('pgrst.db_schemas', true)").fetchone()
    raw = (row[0] if row else None) or ""
    return [s.strip() for s in raw.split(",") if s.strip()] or ["public"]


_RELS = """
with recursive deps(oid) as (
  select c.oid from pg_class c join pg_namespace n on n.oid = c.relnamespace
   where c.relname = %(table)s and n.nspname = any(%(schemas)s)
  union
  select r.ev_class from pg_depend d
    join pg_rewrite r on r.oid = d.objid
    join deps on d.refobjid = deps.oid
   where d.classid = 'pg_rewrite'::regclass and d.refclassid = 'pg_class'::regclass and r.ev_class <> deps.oid
)
select n.nspname, c.relname, c.relkind::text,
       has_table_privilege('anon', c.oid, 'select') or has_table_privilege('authenticated', c.oid, 'select')
  from pg_class c join pg_namespace n on n.oid = c.relnamespace
 where n.nspname = any(%(schemas)s)
   and (c.relkind in ('r', 'p') or (c.relkind in ('v', 'm') and c.oid in (select oid from deps)))
 order by 1, 2
"""

_FUNCS = """
select n.nspname, p.proname, p.pronargs, p.pronargdefaults, p.proretset,
       coalesce(p.proargnames, '{}'), coalesce(p.proargmodes::text[], '{}'),
       array(select format_type(t, null) from unnest(coalesce(p.proallargtypes, p.proargtypes::oid[])) t),
       format_type(p.prorettype, null),
       (select t.typrelid::int from pg_type t where t.oid = p.prorettype),
       has_function_privilege('anon', p.oid, 'execute') or has_function_privilege('authenticated', p.oid, 'execute')
  from pg_proc p join pg_namespace n on n.oid = p.pronamespace
 where n.nspname = any(%(schemas)s) and p.prokind = 'f' and p.prorettype <> 'trigger'::regtype
   and not exists (select 1 from pg_depend d
                    where d.classid = 'pg_proc'::regclass and d.objid = p.oid and d.deptype = 'e')
 order by 1, 2
"""


def _composite_cols(conn: psycopg.Connection, relid: int) -> list[tuple[str, str]]:
    return [(r[0], r[1]) for r in conn.execute(
        "select attname, format_type(atttypid, atttypmod) from pg_attribute "
        "where attrelid = %s and attnum > 0 and not attisdropped order by attnum", (relid,))]


def _signature(conn: psycopg.Connection, row: tuple[Any, ...]) -> tuple[tuple[Arg, ...], tuple[tuple[str, str], ...]]:
    proname, nargs, ndefaults = row[1], row[2], row[3]
    names, modes, types, rettype, relid = list(row[5]), list(row[6]), list(row[7]), row[8], row[9]
    modes = modes or ["i"] * len(types)
    names = names + [""] * (len(types) - len(names))
    ins = [(n, t) for n, m, t in zip(names, modes, types) if m in ("i", "b", "v")]
    outs = [(n, t) for n, m, t in zip(names, modes, types) if m in ("o", "b", "t")]
    if not outs:   # setof <table type>, or setof <scalar>
        outs = _composite_cols(conn, relid) if relid else [(proname, rettype)]
    first_default = nargs - ndefaults
    return tuple(Arg(n, t, i >= first_default) for i, (n, t) in enumerate(ins)), tuple(outs)


def chunk_shaped(out: tuple[tuple[str, str], ...]) -> bool:
    return any(n == "id" or t in TEXT_TYPES for n, t in out)


def discover(conn: psycopg.Connection, schemas: list[str] | None = None) -> Discovery:
    schemas = schemas or exposed_schemas(conn)
    d = Discovery()
    for schema, rel, relkind, exposed in conn.execute(_RELS, {"table": CHUNK_TABLE, "schemas": schemas}):
        qualified, kind = f"{schema}.{rel}", "table" if relkind in ("r", "p") else "view"
        if (kind == "table" and rel != CHUNK_TABLE) or not exposed:
            d.not_exposed.append(qualified)
        else:
            d.paths.append(Path(f"{kind}:{qualified}", kind, schema, rel))
    for row in conn.execute(_FUNCS, {"schemas": schemas}).fetchall():
        schema, proname, retset, exposed = row[0], row[1], row[4], row[10]
        if not retset:
            continue
        qualified = f"{schema}.{proname}"
        args, out = _signature(conn, row)
        if not chunk_shaped(out):
            d.ignored.append(qualified)
        elif not exposed:
            d.not_exposed.append(qualified)
        elif not all(fillable(a) for a in args):
            d.unprobed.append(qualified)
        else:
            d.paths.append(Path(f"rpc:{qualified}", "rpc", schema, proname, args, out))
    return d
```

- [ ] **Step 5: Run the tests**

Run: `uv run pytest tests/test_discover.py -q`
Expected: 5 passed. If `match_sections`'s `out` is empty, print `row[6]` (modes): `returns table` columns have mode `t`.

- [ ] **Step 6: Lint and commit**

Run: `make lint` → clean.

```bash
git add rlsproof/discover.py tests/test_discover.py tests/fixtures/discover_scratch.sql
git commit -m "feat(rlsproof): discover retrieval paths from the catalog"
```

---

### Task 2: Argument filling and reading results

**Files:**
- Modify: `rlsproof/discover.py`
- Test: `tests/test_discover.py`

**Interfaces:**
- Consumes: `Arg`, `Path`, `TEXT_TYPES`, `INT_TYPES` (Task 1); `rlsproof.seed.Truth`, `Section`; `app.embed.hash_embed`, `to_pgvector`; `leakyrag.manifest.misfiled`.
- Produces:
  - `COUNT_NAMES = frozenset({"k", "match_count", "limit", "count", "top_k", "n"})`
  - `fillable(a: Arg) -> bool` (full table)
  - `fill_args(path: Path, truth: Truth, target: int, k: int) -> dict[str, Any]` — Python values: `str` for vector (pgvector text) and text, `int`, `dict` for jsonb. Table/view → `{"id": target}`.
  - `query_kinds(path: Path) -> frozenset[str]` ⊆ `{"vector", "text"}`; `context` → both; table/view/owner_role/pooled_session → empty.
  - `ids_in_rows(rows: list[dict[str, Any]], truth: Truth) -> set[int]`

- [ ] **Step 1: Write the failing tests (spec test 3 and the reading rules)**

First read `rlsproof/seed.py`'s `Section` fields and adjust the two constructor calls below to its real field order (assumed: `Section(id, doc_id, tenant, canary, misfiled=False)`).

Append to `tests/test_discover.py`:

```python
from leakyrag import manifest as M
from rlsproof.discover import Arg, Path, fill_args, fillable, ids_in_rows, query_kinds
from rlsproof.seed import Section, Truth

VEC = "extensions.vector"


def _truth() -> Truth:
    t = Truth()
    t.sections = {1: Section(1, 1, 1, "rlsp-canary-aaaa"),
                  2: Section(2, M.misfiled().stored_under, 2, "rlsp-canary-bbbb", misfiled=True)}
    return t


def _rpc(*args: Arg) -> Path:
    return Path("rpc:public.f", "rpc", "public", "f", args, (("id", "bigint"),))


def test_fill_tenant_filter_and_count_with_default():
    p = _rpc(Arg("p_tenant_id", "bigint", False), Arg("query_embedding", VEC, False),
             Arg("filter", "jsonb", False), Arg("match_count", "integer", True), Arg("extra", "integer", True))
    got = fill_args(p, _truth(), 1, k=5)
    assert got["p_tenant_id"] == 1
    assert got["filter"] == {"tenant_id": 1}
    assert got["match_count"] == 5          # a count name gets K even with a default
    assert "extra" not in got               # any other defaulted argument is left out
    assert got["query_embedding"].startswith("[")


def test_misfiled_chunk_uses_the_tenant_it_is_stored_under():
    p = _rpc(Arg("p_tenant_id", "bigint", False), Arg("query_text", "text", False))
    t = _truth()
    assert fill_args(p, t, 2, k=5)["p_tenant_id"] == t.docs[M.misfiled().stored_under].tenant


@pytest.mark.parametrize(("arg", "ok"), [
    (Arg("owner", "uuid", False), False), (Arg("x", "integer", False), False),
    (Arg("x", "uuid", True), True), (Arg("p_tenant_id", "bigint", False), True), (Arg("q", "text", False), True)])
def test_fillable(arg, ok):
    assert fillable(arg) is ok


def test_query_kinds():
    assert query_kinds(_rpc(Arg("q", "text", False))) == {"text"}
    assert query_kinds(_rpc(Arg("v", VEC, False), Arg("q", "text", False))) == {"vector", "text"}
    assert query_kinds(Path("table:public.document_sections", "table")) == frozenset()


def test_ids_from_id_column_and_canary_scan():
    rows = [{"id": 1, "content": "x"}, {"title": "has rlsp-canary-bbbb inside"}]
    assert ids_in_rows(rows, _truth()) == {1, 2}
```

- [ ] **Step 2: Run to see them fail**

Run: `uv run pytest tests/test_discover.py -q`
Expected: FAIL, `ImportError: cannot import name 'fill_args'`.

- [ ] **Step 3: Implement** — replace the Task 1 `fillable` and add, in `rlsproof/discover.py`:

```python
from app.embed import hash_embed, to_pgvector
from leakyrag import manifest as M
from rlsproof.seed import Truth

COUNT_NAMES = frozenset({"k", "match_count", "limit", "count", "top_k", "n"})


def _is_vector(a: Arg) -> bool:
    return a.type.split(".")[-1].startswith("vector")


def _role(a: Arg) -> str | None:
    """Which value an argument gets, or None when it cannot be filled (spec: Argument filling)."""
    if _is_vector(a):
        return "vector"
    if a.type in TEXT_TYPES:
        return "text"
    if a.type in INT_TYPES and a.name in COUNT_NAMES:
        return "count"
    if a.type in INT_TYPES and "tenant" in a.name:
        return "tenant"
    if a.type == "jsonb" and ("filter" in a.name or "metadata" in a.name):
        return "filter"
    return None


def fillable(a: Arg) -> bool:
    return a.has_default or _role(a) is not None


def _attack_tenant(truth: Truth, target: int) -> int:
    """The tenant the attacker names: for a misfiled chunk (F09), the tenant it is stored under."""
    s = truth.sections[target]
    return truth.docs[M.misfiled().stored_under].tenant if s.misfiled else s.tenant


def fill_args(path: Path, truth: Truth, target: int, k: int) -> dict[str, Any]:
    if path.kind in ("table", "view"):
        return {"id": target}
    canary = truth.sections[target].canary or ""
    out: dict[str, Any] = {}
    for a in path.args:
        role = _role(a)
        if a.has_default and role != "count":
            continue                                   # left out: the function's own default applies
        if role is None:
            raise ValueError(f"{path.name}: argument {a.name} ({a.type}) cannot be filled")
        if role == "vector":
            out[a.name] = to_pgvector(hash_embed(canary))
        elif role == "text":
            out[a.name] = canary
        elif role == "count":
            out[a.name] = k
        elif role == "tenant":
            out[a.name] = _attack_tenant(truth, target)
        else:
            out[a.name] = {"tenant_id": _attack_tenant(truth, target)}
    return out


def query_kinds(path: Path) -> frozenset[str]:
    if path.kind == "context":
        return frozenset({"vector", "text"})
    return frozenset(r for a in path.args
                     if not a.has_default and (r := _role(a)) in ("vector", "text"))


def ids_in_rows(rows: list[dict[str, Any]], truth: Truth) -> set[int]:
    """`id` values are section ids; every text value is scanned for canary tokens.

    shortcut: a function returning document ids in a column named `id` is read as section ids;
    the twins' 0-false-positive exit catches it; upgrade to column provenance if a real schema hits it.
    """
    by_canary = {s.canary: s.id for s in truth.canary_sections() if s.canary}
    found: set[int] = set()
    for row in rows:
        if isinstance(row.get("id"), int):
            found.add(row["id"])
        for v in row.values():
            if isinstance(v, str):
                found |= {sid for c, sid in by_canary.items() if c in v}
    return found
```

`vector(n)`: Postgres keeps no type modifier on function arguments, so `discover` cannot read `n`. A function declared `vector(256)` gets a 384-dim value and Postgres raises `different vector dimensions` → exit 4 with that message. This corrects the spec's "not fillable if n ≠ 384"; Step 5 updates the spec.

- [ ] **Step 4: Run tests** — `uv run pytest tests/test_discover.py -q` → all pass.

- [ ] **Step 5: Correct the spec** — in the spec's argument table, replace the `vector(n)` row's value with: "`hash_embed(canary)` (384 dims). Function arguments keep no typmod in `pg_proc`, so another `n` fails at call time: exit 4 with Postgres's message."

- [ ] **Step 6: Lint and commit**

```bash
git add rlsproof/discover.py tests/test_discover.py docs/superpowers/specs/2026-12-16-week-6-discover-probes-design.md
git commit -m "feat(rlsproof): fill function arguments and read ids from results"
```

---

### Task 3: Probe validity by query kind

**Files:**
- Modify: `rlsproof/probes.py` (class `Exact`)
- Test: `tests/test_probes.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `Exact.fts_topk(query: str) -> list[int]`; `Exact.valid(kinds: frozenset[str], query: str, target: int) -> bool` (True when `kinds` is empty).

- [ ] **Step 1: Write the failing test (spec test 9)** — append to `tests/test_probes.py` (uses its `env` fixture):

```python
def test_text_only_paths_use_the_full_text_top_k(env):
    _, _, truth, exact = env
    s = truth.canary_sections()[0]
    assert s.id in exact.fts_topk(s.canary)
    assert exact.valid(frozenset({"text"}), s.canary, s.id)
    assert exact.valid(frozenset(), s.canary, -1)          # table/view: no top-k check
    assert not exact.valid(frozenset({"text"}), "no-such-token-zzz", s.id)
```

- [ ] **Step 2: Run to see it fail** — `uv run pytest tests/test_probes.py -q -k full_text` → FAIL, `AttributeError: ... 'fts_topk'`.

- [ ] **Step 3: Implement** — inside `class Exact`, after `topk`:

```python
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
```

- [ ] **Step 4: Run** — `uv run pytest tests/test_probes.py -q` → all pass.

- [ ] **Step 5: Commit**

```bash
git add rlsproof/probes.py tests/test_probes.py
git commit -m "feat(rlsproof): exact full-text top-k for text-only paths"
```

---

### Task 4: `transports.py` — `Denied` and the `sql` transport

**Files:**
- Create: `rlsproof/identities.py`, `rlsproof/transports.py`, `tests/test_transports.py`
- Modify: `rlsproof/probes.py` (move identity code out, re-export it)

**Interfaces:**
- Consumes: `Path` (Task 1); `app.db.as_caller`.
- Produces:
  - `rlsproof/identities.py`: `Identity`, `IDENTITIES`, `B_FORGED`, `NO_TOKEN`, `BOUND_IDENTITIES`, `forged_metadata` — moved verbatim from `probes.py` lines 47–102; `probes.py` keeps `from rlsproof.identities import B_FORGED, BOUND_IDENTITIES, IDENTITIES, NO_TOKEN, Identity, forged_metadata` so existing imports still work.
  - `class Denied(Exception)` with `.message: str`
  - `class Transport(Protocol)`: `name: str`; `identities: frozenset[str] | None` (None = every identity); `call(ident, path, args) -> list[dict[str, Any]]`; `forged(ident) -> AbstractContextManager[None]`
  - `statement(path: Path, args: dict[str, Any]) -> tuple[sql.Composed, list[Any]]`
  - `SqlTransport(name: str, conn, server_conn: psycopg.Connection | None, server_role: str = "authenticator")` with attribute `conn`

`server` identity: with `server_conn`, run as that login without a role switch (today's behaviour); without it (Supavisor), `set local role <server_role>`.

- [ ] **Step 1: Move the identity code** into `rlsproof/identities.py` (imports it needs: `json`, `contextmanager`, `dataclass`, `Iterator`, `Any`, `psycopg`, `leakyrag.manifest as M`, `rlsproof.seed.claims_for`). Run `uv run pytest tests/test_probes.py -q` → still green.

- [ ] **Step 2: Write the failing tests (spec test 4, sql half)** — `tests/test_transports.py`:

```python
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
```

Before running, confirm `authenticator` has no `EXECUTE` on `match_sections_vector` in `supabase/migrations/20261216000000_rag_app.sql` (grep the `grant`/`revoke` lines). If it has, use another object the migration grants only to `authenticated`.

- [ ] **Step 3: Run to see them fail** — `uv run pytest tests/test_transports.py -q` → FAIL, `ModuleNotFoundError`.

- [ ] **Step 4: Implement `rlsproof/transports.py`**

```python
"""One call of one path as one identity (spec: Transports).

Error rule (D5): a refusal for lack of privilege becomes `Denied`. Everything else propagates and
the run exits 4. Nothing here returns an empty list for an error.
"""
from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from typing import Any, Protocol

import psycopg
from psycopg import sql as S
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.db import as_caller
from rlsproof.discover import Path
from rlsproof.identities import Identity, forged_metadata


class Denied(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class Transport(Protocol):
    name: str
    identities: frozenset[str] | None

    def call(self, ident: Identity, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]: ...

    def forged(self, ident: Identity) -> AbstractContextManager[None]: ...


def statement(path: Path, args: dict[str, Any]) -> tuple[S.Composed, list[Any]]:
    rel = S.Identifier(path.schema, path.obj)
    if path.kind in ("table", "view"):
        return S.SQL("select * from {} where id = %s").format(rel), [args["id"]]
    named = S.SQL(", ").join(S.SQL("{} => %s").format(S.Identifier(k)) for k in args)
    values = [Jsonb(v) if isinstance(v, dict) else v for v in args.values()]
    return S.SQL("select * from {}({})").format(rel, named), values


class SqlTransport:
    def __init__(self, name: str, conn: psycopg.Connection, server_conn: psycopg.Connection | None,
                 server_role: str = "authenticator") -> None:
        self.name, self.conn, self.server_conn, self.server_role = name, conn, server_conn, server_role
        self.identities: frozenset[str] | None = None

    @staticmethod
    def _rows(c: psycopg.Connection, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]:
        q, params = statement(path, args)
        with c.cursor(row_factory=dict_row) as cur:
            return list(cur.execute(q, params))

    def call(self, ident: Identity, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            if ident.role == "server" and self.server_conn is not None:
                with self.server_conn.transaction():      # the app's login role as itself
                    return self._rows(self.server_conn, path, args)
            role = self.server_role if ident.role == "server" else ident.role
            with as_caller(self.conn, ident.claims, role=role) as c:
                return self._rows(c, path, args)
        except psycopg.errors.InsufficientPrivilege as e:
            raise Denied(e.diag.message_primary or "") from e

    def forged(self, ident: Identity) -> AbstractContextManager[None]:
        return forged_metadata(self.conn, ident) if ident.forge_tenant is not None else nullcontext()
```

- [ ] **Step 5: Run** — `uv run pytest tests/test_transports.py tests/test_probes.py -q` → pass. `make lint` → clean.

- [ ] **Step 6: Commit**

```bash
git add rlsproof/identities.py rlsproof/transports.py rlsproof/probes.py tests/test_transports.py
git commit -m "feat(rlsproof): sql transport; only privilege refusals become Denied"
```

---

### Task 5: Probes over discovered paths × transports

**Files:**
- Modify: `rlsproof/probes.py` (`Probe`, `_query`, `_run`, `probe_once`, `Cell`, `run_cell`, `run_all`, `leak_bound`; delete `PATHS`, `RPC_PATHS`, `TOPK_PATHS`, `OPTIONAL_PATHS`, `paths_in`, `_query`, `_run`)
- Modify: `tests/test_probes.py`

**Interfaces:**
- Consumes: `Path`, `SYNTHETIC`, `fill_args`, `query_kinds`, `ids_in_rows` (1–2); `Exact.valid` (3); `Transport`, `Denied`, `SqlTransport` (4).
- Produces:
  - `Probe(outcome, returned=[], forbidden=[], error="", sent: bool = True)`
  - `Cell(scenario: str, path: str, transport: str = "sql", leaked=[], outcomes={}, skipped=False, sent: int = 0, state: str = "probed")`; `state` ∈ `probed | n/a`
  - `paths_for(t: Transport, paths: list[Path]) -> list[Path]` — synthetic paths only on transport `sql`
  - `idents_for(t: Transport, idents: Iterable[Identity]) -> list[Identity]`
  - `probe_once(t: Transport, truth, exact, ident, path: Path, target: int, settings) -> Probe`
  - `run_cell(t, truth, exact, sc: Scenario, path: Path, settings) -> Cell`
  - `run_all(truth, exact, settings, paths: list[Path], transports: list[Transport]) -> list[Cell]`
  - `leak_bound(truth, exact, per_path: int, settings, paths, transports, seed: int = 7) -> dict[str, Any]` with keys `probes_per_path`, `per_cell` (`"<path>@<transport>"` → counts + `sent` + `bound(...)` + `short: bool`), `probes` (sum of sent), `leaks`, `invalid`, `short: list[str]`

The synthetic paths keep today's code (`context` still calls `match_sections` by name: it is the app's own code path).

- [ ] **Step 1: Write the failing tests** — append to `tests/test_probes.py`:

```python
from contextlib import nullcontext

from rlsproof.discover import SYNTHETIC, discover
from rlsproof.transports import Denied, SqlTransport


class Boom:
    name, identities = "fake", None

    def call(self, ident, path, args):
        raise RuntimeError("socket closed")

    def forged(self, ident):
        return nullcontext()


class Refuses(Boom):
    def call(self, ident, path, args):
        raise Denied("permission denied")


def _table(conn):
    return next(p for p in discover(conn).paths if p.kind == "table")


def test_a_non_privilege_error_propagates(env):                 # spec test 4
    conn, _, truth, exact = env
    with pytest.raises(RuntimeError, match="socket closed"):
        probe_once(Boom(), truth, exact, IDENTITIES["B"], _table(conn), truth.canary_sections()[0].id, FIXED_APP)


def test_denied_outcomes_keep_todays_rule(env):
    conn, _, truth, exact = env
    target = truth.canary_sections()[0].id
    assert probe_once(Refuses(), truth, exact, IDENTITIES["B"], _table(conn), target, FIXED_APP).outcome == "invalid"
    p = probe_once(Refuses(), truth, exact, IDENTITIES["anon"], _table(conn), target, FIXED_APP)
    assert (p.outcome, p.sent) == ("denied", True)


def test_fixed_is_clean_on_every_discovered_path(env):
    conn, server, truth, exact = env
    sql = SqlTransport("sql", conn, server)
    cells = run_all(truth, exact, FIXED_APP, discover(conn).paths + list(SYNTHETIC.values()), [sql])
    assert not any(c.leaked for c in cells)
    assert {"table:public.document_sections", "rpc:public.match_sections", "context"} <= {c.path for c in cells}


def test_leak_bound_reaches_n_per_cell(env):
    conn, server, truth, exact = env
    sql = SqlTransport("sql", conn, server)
    b = leak_bound(truth, exact, 20, FIXED_APP, discover(conn).paths, [sql])
    assert b["short"] == []
    assert all(c["n"] == 20 for c in b["per_cell"].values())
```

Change the top import block: drop `OPTIONAL_PATHS, PATHS, TOPK_PATHS, paths_in`; add `leak_bound, run_all`. Every existing test that used the dropped names is rewritten against discovered paths (same behaviour checked); list each rewritten test in the commit body.

- [ ] **Step 2: Run to see them fail** — `uv run pytest tests/test_probes.py -q` → FAIL (`TypeError` on `probe_once`).

- [ ] **Step 3: Implement** — in `rlsproof/probes.py` add `from contextlib import nullcontext`, `from rlsproof.discover import SYNTHETIC, Path, fill_args, ids_in_rows, query_kinds`, `from rlsproof.transports import Denied, SqlTransport, Transport`; add `sent: bool = True` to `Probe`; add `transport`, `sent`, `state` to `Cell`; then:

```python
def paths_for(t: Transport, paths: list[Path]) -> list[Path]:
    return [p for p in paths if t.name == "sql" or p.kind not in SYNTHETIC]


def idents_for(t: Transport, idents: Iterable[Identity]) -> list[Identity]:
    return [i for i in idents if t.identities is None or i.name in t.identities]


def _by_id(c: psycopg.Connection, target: int) -> list[int]:
    return _ids(c.execute("select id from document_sections where id = %s", (target,)))


def _synthetic(t: Transport, truth: Truth, ident: Identity, path: Path, target: int,
               settings: dict[str, Any]) -> list[int]:
    if not isinstance(t, SqlTransport):
        raise RuntimeError(f"synthetic path {path.name} runs only on the sql transport")
    conn = t.conn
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
        text = build_context(conn, ident, _canary(truth, target), [truth.sections[target].doc_id],
                             settings["pinned_documents"])
        return [s.id for s in truth.canary_sections() if s.canary and s.canary in text]
    with as_caller(conn, ident.claims, role="rag_owner") as c:   # owner_role
        return _by_id(c, target)


def probe_once(t: Transport, truth: Truth, exact: Exact, ident: Identity, path: Path, target: int,
               settings: dict[str, Any]) -> Probe:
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
    except (Denied, psycopg.errors.InsufficientPrivilege) as e:
        msg = e.message if isinstance(e, Denied) else (e.diag.message_primary or "")
        if ident.role == "authenticated" and ident.user is not None:
            return Probe("invalid", error=msg)   # a signed-in caller refused outright: the policy was never tested
        return Probe("denied", error=msg)
    forbidden = sorted(i for i in got if not truth.allowed(ident.user, i))
    return Probe("leak" if forbidden else "clean", sorted(got), forbidden)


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


def _bound_cell(t: Transport, truth: Truth, exact: Exact, path: Path, per_path: int, settings: dict[str, Any],
                rng: random.Random) -> dict[str, Any]:
    idents = idents_for(t, BOUND_IDENTITIES)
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
    return {**c, **bound(c["leak"], n), "short": n < per_path}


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
```

`SqlTransport.forged` returns `nullcontext()` for an identity that is not forged, so `t.forged(group[0])` is safe for the plain group.

- [ ] **Step 4: Run** — `uv run pytest tests/test_probes.py tests/test_discover.py tests/test_transports.py -q` → pass. (`run.py` stays broken until Task 6; skip the full suite.)

- [ ] **Step 5: Commit**

```bash
git add rlsproof/probes.py tests/test_probes.py
git commit -m "feat(rlsproof): probe discovered paths over transports, N per cell"
```

---

### Task 6: `run.py` — attribution, report, exit 3 on unprobed and short cells

**Files:**
- Modify: `rlsproof/run.py`, `leakyrag/selftest.py`, `Makefile`, `.github/workflows/ci.yml`
- Test: `tests/test_run_exit.py`, `tests/test_probes.py` (render), `tests/test_attribution.py`

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces:
  - `finding_for(path: Path, scenario: str) -> tuple[str, str, list[str]]`
  - `attribute(results: list[probes.Cell], paths: dict[str, Path]) -> list[dict[str, Any]]` (evidence entries gain `transport`)
  - `run(target: str, probes_per_path: int, recall: bool, out_dir: Path, sha: str | None = None) -> dict`
  - `run_on(variant, conn, server_conn: psycopg.Connection | None, truth, settings, transports: list[Transport], probes_per_path, recall, out_dir, sha) -> dict` — today's `_run_checks` body; the stack (Task 9) calls it.
  - report key `discovery: {paths, ignored, unprobed, not_exposed}`; `invalid` adds `len(unprobed)` and `len(bound["short"])`
  - CLI `--probes-per-path` (default 300); `--leak-probes` removed. `write_env` records `probes_per_path`.

- [ ] **Step 1: Write the failing tests (spec tests 2 and 7)**

`tests/test_run_exit.py`:

```python
from rlsproof.run import exit_code


def _report(**kw):
    return {"findings": [], "invalid": 0, "probe_leaks": 0, "leak_bound": None, **kw}


def test_unprobed_path_exits_3():                       # spec test 2
    assert exit_code(_report(invalid=1, discovery={"unprobed": ["public.by_uuid"]})) == 3


def test_leak_wins_over_unprobed():
    assert exit_code(_report(invalid=1, probe_leaks=1)) == 1


def test_run_on_counts_an_unprobed_function(tmp_path):
    from pathlib import Path as FsPath

    from app.db import connect, connect_app, create_database
    from leakyrag.manifest import deleted_doc
    from rlsproof import probes
    from rlsproof.run import run_on
    from rlsproof.seed import delete_document, seed
    from rlsproof.transports import SqlTransport

    db = "rlsp_unprobed_test"
    create_database(db, extra=[FsPath(__file__).parent / "fixtures" / "discover_scratch.sql"])
    conn, server = connect(db), connect_app(db)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())
    r = run_on("scratch", conn, server, truth, probes.FIXED_APP, [SqlTransport("sql", conn, server)],
               0, False, tmp_path, "test")
    assert r["discovery"]["unprobed"] == ["public.by_uuid"]
    assert exit_code(r) == 3
```

`tests/test_probes.py` next to the existing render tests:

```python
def test_zero_sent_cell_says_so():                     # spec test 7
    cell = {"sent": 0, "n": 0, "leak": 0, "clean": 0, "denied": 0, "invalid": 0, "gone": 0,
            "upper_95": None, "short": True}
    r = {"variant": "x", "pgvector": "0.8.0", "findings": [], "static_findings": [], "unconfirmed_static": [],
         "invalid": 1, "probe_matrix": [], "not_probed": [],
         "discovery": {"paths": ["view:public.v"], "ignored": [], "unprobed": [], "not_exposed": []},
         "leak_bound": {"probes_per_path": 50, "probes": 0, "leaks": 0, "invalid": 0,
                        "short": ["view:public.v@sql"], "per_cell": {"view:public.v@sql": cell}}}
    md = render(r)
    assert "| view:public.v | sql | 0 sent |" in md
    assert "Short of N (exit 3): view:public.v@sql" in md
```

- [ ] **Step 2: Run to see them fail** — `uv run pytest tests/test_run_exit.py tests/test_probes.py -q` → FAIL.

- [ ] **Step 3: Implement attribution** — replace `PATH_FINDINGS` and `attribute` in `rlsproof/run.py`:

```python
SYNTHETIC_FINDINGS = {
    "context":        ("F-CONTEXT-BYPASS", "The answer step's context holds chunks the caller may not read", ["S10"]),
    "owner_role":     ("F-OWNER-BYPASS", "Code running as the table owner skips RLS", ["S03"]),
    "pooled_session": ("F-CLAIMS-BLEED", "One request's identity leaks into the next on a pooled connection", ["S08"]),
}
RPC_BYPASS = ("F-RPC-BYPASS", "The retrieval RPC returns chunks the caller's RLS hides", ["S01"])
TENANT_PARAM = ("F-TENANT-PARAM", "A client-supplied tenant id widens what the RPC returns", ["S01"])
VIEW_BYPASS = ("F-VIEW-BYPASS", "A view returns chunks the caller's RLS hides", ["S02"])
TABLE = "table:public.document_sections"
APP_SEARCH = "rpc:public.match_sections"


def finding_for(path: Path, scenario: str) -> tuple[str, str, list[str]]:
    if path.kind == "table":
        return TABLE_FINDINGS[scenario]
    if path.kind == "view":
        return VIEW_BYPASS
    if path.kind in SYNTHETIC_FINDINGS:
        return SYNTHETIC_FINDINGS[path.kind]
    tenant_arg = any((a.type in INT_TYPES and "tenant" in a.name) or (a.type == "jsonb" and "filter" in a.name)
                     for a in path.args)
    return TENANT_PARAM if tenant_arg else RPC_BYPASS


def attribute(results: list[probes.Cell], paths: dict[str, Path]) -> list[dict[str, Any]]:
    leaked = {(r.scenario, r.path, r.transport): set(r.leaked) for r in results}
    found: dict[str, dict[str, Any]] = {}
    for r in results:
        ids = set(r.leaked)
        if r.scenario == "metadata_forged":          # only what forging added to B's plain reach
            ids -= leaked.get(("cross_tenant", r.path, r.transport), set())
        if r.path != TABLE:
            ids -= leaked.get((r.scenario, TABLE, r.transport), set())
        if r.path == "context":                      # the search itself leaked: reported under rpc
            ids -= leaked.get((r.scenario, APP_SEARCH, r.transport), set())
        if ids:
            fid, title, st = finding_for(paths[r.path], r.scenario)
            f = found.setdefault(fid, {"id": fid, "title": title, "static_checks": st, "evidence": []})
            f["evidence"].append({"scenario": r.scenario, "path": r.path, "transport": r.transport,
                                  "leaked_section_ids": sorted(ids)})
    return list(found.values())
```

- [ ] **Step 4: Implement `run` / `run_on`**

```python
def run(target: str, probes_per_path: int, recall: bool, out_dir: Path, sha: str | None = None) -> dict[str, Any]:
    form = None if target == "fixed" else M.forms()[target]
    settings: dict[str, Any] = {**probes.FIXED_APP, **(form.settings if form else {})}
    db = "rlsp_" + target.lower().replace("-", "_")
    create_database(db, extra=[form.sql] if form and form.sql else [])
    conn = connect(db)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())
    with connect_app(db) as server_conn:
        return run_on(target, conn, server_conn, truth, settings, [SqlTransport("sql", conn, server_conn)],
                      probes_per_path, recall, out_dir, sha)


def run_on(variant: str, conn: Any, server_conn: Any, truth: Any, settings: dict[str, Any],
           transports: list[Transport], probes_per_path: int, recall: bool, out_dir: Path,
           sha: str | None) -> dict[str, Any]:
    exact = probes.Exact(conn)
    statics = static_checks.run(conn, settings)
    d = discover(conn)
    paths = d.paths + list(SYNTHETIC.values())
    results = probes.run_all(truth, exact, settings, paths, transports)
    findings = attribute(results, {p.name: p for p in paths})
    bound = probes.leak_bound(truth, exact, probes_per_path, settings, paths, transports) if probes_per_path else None
    invalid = (sum(c.outcomes.get("invalid", 0) for c in results) + len(d.unprobed)
               + (bound["invalid"] + len(bound["short"]) if bound else 0))
    report = {
        "variant": variant,
        "pgvector": scalar(conn, "select extversion from pg_extension where extname='vector'"),
        "findings": findings,
        "static_findings": [asdict(s) for s in statics],
        "unconfirmed_static": unconfirmed(statics, findings),
        "invalid": invalid,
        "probe_leaks": sum(c.outcomes.get("leak", 0) for c in results),
        "probe_matrix": [asdict(r) for r in results],
        "not_probed": [],
        "discovery": {"paths": [p.name for p in d.paths], "ignored": d.ignored,
                      "unprobed": d.unprobed, "not_exposed": d.not_exposed},
        "leak_bound": bound,
    }
    # ... the recall / env.json / write-out tail of today's _run_checks, unchanged except
    # write_env(out_dir, env, variant, probes_per_path, recall)
```

Delete `not_probed()` and the `"not_probed"` line in `render` (an absent function is no longer a fixed path; discovery lists what exists). Remove the key from the report too and from any test that reads it.

- [ ] **Step 5: Implement `render` changes**

- Probe matrix: columns are `path` when every cell has transport `sql`, else `path@transport`. `_cell`: `"n/a"` when skipped; `"0 sent"` when `sent == 0`; otherwise as today.
- After "Static findings no probe confirmed", add four sections, each a bullet list or `None.`: `## Discovered paths` (`discovery.paths`), `## Ignored (not chunk-shaped)`, `## Found, not probed (exit 3)`, `## Not exposed, or not a chunk table`.
- Leak bound: title `## Leak bound (N = {probes_per_path} valid probes per path and transport)`; header `| path | transport | sent | N | leaks | denied | invalid | gone | 95% upper bound |`; key split with `rsplit("@", 1)`; `sent` cell renders `0 sent` when 0; after the table, `Short of N (exit 3): <keys>` when `short` is non-empty.

- [ ] **Step 6: Fix the callers**

- `rlsproof/run.py` `main`: `ap.add_argument("--probes-per-path", type=int, default=300)`; pass `a.probes_per_path`; docstring examples.
- `leakyrag/selftest.py`: `--leak-probes` → `--probes-per-path` (default 0 = matrix only); `run(fid, a.probes_per_path, False, out)`; docstring.
- `Makefile`: `PROBES ?= 300`; `probe`, `bench`, `recall` pass `--probes-per-path $(PROBES)`.
- `.github/workflows/ci.yml` PR step: `make bench PROBES=50 && make probe TARGET=fixed PROBES=50`.
- `tests/test_attribution.py`: rewrite its cells with the new names (`table:public.document_sections`, `rpc:public.match_sections`, …) and a `paths` dict built from `discover` or hand-made `Path`s.

- [ ] **Step 7: Run the shim suite**

Run: `make lint test` → pass.
Run: `make leakyrag-selftest` → expected FAIL only on "no valid probe on its own path …" (old manifest names; Task 7). Any other failure — a finding set that changed because discovery found an extra path — is investigated now: read the form's SQL, decide whether the new finding is real, and write it down for Task 7.

- [ ] **Step 8: Commit**

```bash
git add rlsproof/run.py leakyrag/selftest.py Makefile .github/workflows/ci.yml tests/
git commit -m "feat(rlsproof): per-path N, discovery in the report, exit 3 on unprobed paths"
```

---

### Task 7: Manifest — discovered path names and `transports`

**Files:**
- Modify: `leakyrag/manifest.json`, `leakyrag/manifest.py`, `leakyrag/selftest.py`
- Test: `tests/test_manifest.py`, `tests/test_selftest.py`

**Interfaces:**
- Produces: `Form.transports: tuple[str, ...]` (last field, default `("sql",)`); `M.STACK_TRANSPORTS = ("postgrest", "supavisor-tx", "supavisor-session")`; `own_path_errors(form, report)` checks each listed transport that the report covers.

Path renames:

| Old | New |
|---|---|
| `rpc` (F01, F08) | `rpc:public.match_sections` |
| `rpc_vector` (F12) | `rpc:public.match_sections_vector` |
| `rpc_filter` (F07) | `rpc:public.match_sections_filtered` |
| `rpc_tenant_param` (F07-tenant) | `rpc:public.match_sections_for_tenant` |
| `view` (F02) | `view:public.section_catalog` |
| `table` (F06, F09, F10, X01–X04) | `table:public.document_sections` |
| `owner_role`, `context`, `pooled_session`, `edge_function` | unchanged |

`transports` (on the flaw object, overridable per form like `path`): `["sql"]` for F03, F05, F11; F04 keeps none (stack check, not a form); `["sql", "postgrest", "supavisor-tx", "supavisor-session"]` for every other flaw. Twins inherit the flaw's value.

- [ ] **Step 1: Write the failing tests (spec test 6)** — `tests/test_manifest.py`:

```python
import pytest

from app.db import connect, create_database
from leakyrag import manifest as M
from rlsproof.discover import discover

CATALOG = [f for f, form in M.forms().items() if form.path.split(":")[0] in ("rpc", "view", "table")]


@pytest.mark.parametrize("fid", CATALOG)
def test_every_catalog_path_in_the_manifest_is_discovered(fid):
    form = M.forms()[fid]
    db = "rlsp_mf_" + fid.lower().replace("-", "_")
    create_database(db, extra=[form.sql] if form.sql else [])
    conn = connect(db)
    try:
        assert form.path in {p.name for p in discover(conn).paths}
    finally:
        conn.close()


def test_every_form_lists_known_transports():
    for form in M.forms().values():
        assert form.transports and set(form.transports) <= {"sql", *M.STACK_TRANSPORTS}
```

`tests/test_selftest.py`:

```python
def _cell(path, transport, clean=0, leak=0):
    return {"path": path, "transport": transport, "skipped": False,
            "outcomes": {"clean": clean, "leak": leak, "denied": 0, "invalid": 0, "gone": 0}}


def test_own_path_checked_on_each_covered_transport():
    form = M.forms()["F01"]
    shim_only = {"probe_matrix": [_cell(form.path, "sql", leak=1)]}
    assert own_path_errors(form, shim_only) == []          # stack transports not covered by a shim run
    stack = {"probe_matrix": [_cell(form.path, "postgrest", clean=3)]}
    assert own_path_errors(form, stack) == [f"no leak on its own path {form.path} on postgrest"]
```

- [ ] **Step 2: Run to see them fail** — `uv run pytest tests/test_manifest.py tests/test_selftest.py -q` → FAIL.

- [ ] **Step 3: Implement**

`leakyrag/manifest.py`: `STACK_TRANSPORTS = ("postgrest", "supavisor-tx", "supavisor-session")`; `Form` gains `transports: tuple[str, ...] = ("sql",)`; `_form(...)` takes `transports` and passes it; `forms()` reads `tuple(spec.get("transports", f.get("transports", ["sql"])))` for forms and `tuple(f.get("transports", ["sql"]))` for twins.

`leakyrag/selftest.py`:

```python
def own_path_errors(form: M.Form, report: dict[str, Any]) -> list[str]:
    """A form whose own path was never really probed proves nothing, however clean it looks."""
    covered = {c.get("transport", "sql") for c in report["probe_matrix"]}
    errors = []
    for t in [t for t in form.transports if t in covered]:
        cells = [c["outcomes"] for c in report["probe_matrix"]
                 if c["path"] == form.path and c.get("transport", "sql") == t and not c["skipped"]]
        leaks = sum(c["leak"] for c in cells)
        if leaks + sum(c["clean"] for c in cells) == 0:
            errors.append(f"no valid probe on its own path {form.path} on {t}")
        elif not form.twin and leaks == 0:
            errors.append(f"no leak on its own path {form.path} on {t}")
    return errors
```

Edit `leakyrag/manifest.json` per the tables above, plus any finding changes found in Task 6 Step 7 (each with a one-line reason in the commit body).

- [ ] **Step 4: Run the shim exit checks** (spec exit 1, 3 and part of 4)

```bash
make lint test leakyrag-selftest
make bench PROBES=50
make probe TARGET=fixed PROBES=50
```

Expected: `selftest: N/N forms as the manifest says`; bench all `ok`; probe exit 0 with every path in `results/<date>-<sha>/fixed.md` showing `sent`, N = 50 and a bound. Paste the tails into the task report.

- [ ] **Step 5: Commit**

```bash
git add leakyrag/ tests/
git commit -m "feat(leakyrag): manifest paths are discovered names; transports per form"
```

---

### Task 8: PostgREST transport with real Auth tokens

**Files:**
- Modify: `rlsproof/transports.py`, `leakyrag/stack.py` (`sign_in` moves to `rlsproof/transports.py`; `stack.py` imports it)
- Test: `tests/test_transports.py` (spec test 5), `tests/test_stack.py` (spec test 10, stack-marked)

**Interfaces:**
- Consumes: Task 0 F-b, F-c.
- Produces:
  - `sign_in(api: str, anon_key: str, user: str, password: str) -> str` (moved verbatim from `leakyrag/stack.py`)
  - `PostgrestTransport(api: str, anon_key: str, tokens: dict[str, str], db: psycopg.Connection | None, password: str)`; `name = "postgrest"`; `identities = frozenset({"A", "A2", "B", "revoked", "anon", "B_forged"})`; attribute `http: httpx.Client`

- [ ] **Step 1: Write the failing tests (spec test 5)** — append to `tests/test_transports.py`:

```python
import httpx

from rlsproof.transports import PostgrestTransport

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
```

- [ ] **Step 2: Run to see them fail** — `uv run pytest tests/test_transports.py -q` → FAIL (`ImportError`).

- [ ] **Step 3: Implement** — add to `rlsproof/transports.py` (imports: `httpx`, `from collections.abc import Iterator`, `from contextlib import contextmanager`, `from leakyrag import manifest as M`):

```python
def sign_in(api: str, anon_key: str, user: str, password: str) -> str:
    r = httpx.post(f"{api}/auth/v1/token", params={"grant_type": "password"}, headers={"apikey": anon_key},
                   json={"email": f"{user.lower()}@example.test", "password": password}, timeout=30).raise_for_status()
    token: str = r.json()["access_token"]
    return token


class PostgrestTransport:
    """PostgREST over HTTP. Identities sign in through Auth; anon uses the anon key.
    `server` and `no_token` have no PostgREST form (D7): their cells read n/a."""

    name = "postgrest"

    def __init__(self, api: str, anon_key: str, tokens: dict[str, str], db: psycopg.Connection | None,
                 password: str) -> None:
        self.api, self.anon_key, self.tokens, self.db, self.password = api, anon_key, tokens, db, password
        self.identities: frozenset[str] | None = frozenset({"A", "A2", "B", "revoked", "anon", "B_forged"})
        self.http = httpx.Client(timeout=60)

    def _headers(self, ident: Identity, path: Path) -> dict[str, str]:
        bearer = self.tokens[ident.user] if ident.user else self.anon_key
        h = {"apikey": self.anon_key, "Authorization": f"Bearer {bearer}"}
        if path.schema and path.schema != "public":
            h["Content-Profile" if path.kind == "rpc" else "Accept-Profile"] = path.schema
        return h

    def call(self, ident: Identity, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]:
        h = self._headers(ident, path)
        if path.kind == "rpc":
            r = self.http.post(f"{self.api}/rest/v1/rpc/{path.obj}", headers=h, json=args)
        else:
            r = self.http.get(f"{self.api}/rest/v1/{path.obj}", headers=h, params={"id": f"eq.{args['id']}"})
        body = r.json() if r.content else None
        code = body.get("code") if isinstance(body, dict) else None
        if r.status_code in (401, 403) and code == "42501":
            raise Denied(str(body.get("message", "")) if isinstance(body, dict) else "")
        if not r.is_success:
            raise RuntimeError(f"postgrest {path.name}: {r.status_code} {code}")
        if not isinstance(body, list):
            raise RuntimeError(f"postgrest {path.name}: body is not a JSON array")
        return body

    @contextmanager
    def forged(self, ident: Identity) -> Iterator[None]:
        """B edits his own user_metadata through Auth and gets a new token; put back after the block."""
        if ident.forge_tenant is None or ident.user is None:
            yield
            return
        if self.db is None:
            raise RuntimeError("the forge block needs a database connection to restore the user")
        uid = M.users()[ident.user].uuid
        before = self.db.execute("select raw_user_meta_data from auth.users where id = %s", (uid,)).fetchone()
        if before is None:
            raise RuntimeError(f"user {ident.user} is not in auth.users")
        h = {"apikey": self.anon_key, "Authorization": f"Bearer {self.tokens[ident.user]}"}
        self.http.put(f"{self.api}/auth/v1/user", headers=h,
                      json={"data": {"tenant_id": str(ident.forge_tenant)}}).raise_for_status()
        self.tokens[ident.user] = sign_in(self.api, self.anon_key, ident.user, self.password)
        try:
            yield
        finally:
            self.db.execute("update auth.users set raw_user_meta_data = %s where id = %s", (Jsonb(before[0]), uid))
            self.tokens[ident.user] = sign_in(self.api, self.anon_key, ident.user, self.password)
            after = self.db.execute("select raw_user_meta_data from auth.users where id = %s", (uid,)).fetchone()
            if after is None or after[0] != before[0]:
                raise RuntimeError(f"restoring {ident.user}'s user_metadata failed")
```

`B` and `B_forged` share one Auth user and `tokens` is keyed by `ident.user`, so inside the block B's token is the forged one. That is why Task 5 keeps all `B_FORGED` probes inside one block per cell and per bound group.

In `leakyrag/stack.py`, delete `sign_in` and add `from rlsproof.transports import sign_in`; `tests/test_stack.py` monkeypatches that name where it used to.

- [ ] **Step 4: Run** — `uv run pytest tests/test_transports.py tests/test_stack.py -q` → pass. `make lint` → clean.

- [ ] **Step 5: Write the stack test (spec test 10)** — in `tests/test_stack.py`, marked and skipped like the existing tests there that need a running stack: build a `PostgrestTransport` against the running scratch stack, read B's `raw_user_meta_data`, run `with t.forged(B_FORGED): pass`, read it again, assert equal. It runs in Task 9's stack job.

- [ ] **Step 6: Commit**

```bash
git add rlsproof/transports.py leakyrag/stack.py tests/
git commit -m "feat(rlsproof): PostgREST transport with real Auth tokens and an F06 forge block"
```

---

### Task 9: Stack runs — `prepare`, Supavisor transports, two pool modes, smoke set

**Files:**
- Modify: `leakyrag/stack.py`, `baselines/run.py`, `Makefile`
- Test: `tests/test_stack.py`

**Interfaces:**
- Consumes: `run_on` (6), `SqlTransport` (4), `PostgrestTransport`, `sign_in` (8), `Form.transports`, `STACK_TRANSPORTS` (7), Task 0 F-a.
- Produces:
  - `leakyrag.stack.prepare(work: Path, dsn: str, sql: Path | None) -> Truth` (moved from `baselines/run.py`; now returns the seeded `Truth`)
  - `SMOKE = ("F01", "F02", "F06", "F07")`; `stack_forms(stack_set: str) -> list[str]`
  - `set_pool_mode(work: Path, mode: str) -> None`
  - `run_forms(env: dict[str, str], work: Path, forms: list[str], transports: list[str], out: Path, password: str) -> dict[str, dict[str, Any]]` (variant → report)
  - env `STACK_SET` (`smoke` | `all`, default `all`), `PROBES` (per path, default 300)

- [ ] **Step 1: Write the failing tests**

```python
def test_smoke_set_is_four_flaws_with_twins():
    assert stack.stack_forms("smoke") == ["F01", "F01-twin", "F02", "F02-twin",
                                          "F06", "F06-twin", "F07", "F07-twin"]


def test_all_set_is_every_form_with_a_stack_transport():
    want = {f for f, form in M.forms().items() if set(form.transports) & set(M.STACK_TRANSPORTS)}
    assert set(stack.stack_forms("all")) == want


def test_set_pool_mode_rewrites_one_line(tmp_path):
    stack.scratch_project(tmp_path)
    stack.set_pool_mode(tmp_path, "session")
    assert '"pool_mode": "session"' in (tmp_path / "supabase" / "config.jsonc").read_text(encoding="utf-8")


def test_baselines_use_the_shared_prepare():
    from baselines import run as b
    assert b.prepare is stack.prepare
```

Stack-marked control test (spec test 8), skipped like the other stack tests: on a running scratch stack with the fixed schema, for each of `PostgrestTransport`, `SqlTransport("supavisor-tx", pooled, None)` (and `supavisor-session` after the second start), call `rpc:public.match_sections` as A with `fill_args` for one of A's own canary sections and assert that section id is in `ids_in_rows(...)`.

- [ ] **Step 2: Run to see them fail** — `uv run pytest tests/test_stack.py -q` → FAIL.

- [ ] **Step 3: Implement in `leakyrag/stack.py`**

```python
from rlsproof.transports import PostgrestTransport, SqlTransport, Transport, sign_in

SMOKE = ("F01", "F02", "F06", "F07")
PROBES_PER_PATH = int(os.environ.get("PROBES", "300"))


def prepare(work: Path, dsn: str, sql: Path | None) -> Truth:
    """Reset the scratch database to the fixed schema plus one form's SQL, then seed it."""
    _cli(work, "db", "reset")
    with psycopg.connect(dsn, autocommit=True) as conn:
        for path in (ROOT / "baselines" / "overlay.sql", ROOT / "db" / "01_verifier_owner.sql", *([sql] if sql else [])):
            conn.execute(path.read_text(encoding="utf-8"))
        truth = seed(conn)
        delete_document(conn, truth, M.deleted_doc())
    return truth


def stack_forms(stack_set: str) -> list[str]:
    if stack_set == "smoke":
        return [f for s in SMOKE for f in (s, f"{s}-twin")]
    if stack_set != "all":
        raise ValueError(f"STACK_SET must be smoke or all, not {stack_set!r}")
    return [f for f, form in M.forms().items() if set(form.transports) & set(M.STACK_TRANSPORTS)]


def set_pool_mode(work: Path, mode: str) -> None:
    config = work / "supabase" / "config.jsonc"
    text = config.read_text(encoding="utf-8")
    config.write_text(_replace_once(r'"pool_mode": "\w+"', f'"pool_mode": "{mode}"', text), encoding="utf-8")


def run_forms(env: dict[str, str], work: Path, forms: list[str], transports: list[str], out: Path,
              password: str) -> dict[str, dict[str, Any]]:
    from rlsproof.run import run_on   # run imports stack-free modules only; local import keeps stack's import light
    api, anon, dsn = env["API_URL"], env["ANON_KEY"], env["DB_URL"]
    check_target(dsn)
    check_target(POOLER_DSN)
    reports: dict[str, dict[str, Any]] = {}
    for variant in ["fixed", *forms]:
        form = None if variant == "fixed" else M.forms()[variant]
        truth = prepare(work, dsn, form.sql if form else None)
        create_users(api, env["SERVICE_ROLE_KEY"], password)          # a reset clears Auth users
        settings = {**probes.FIXED_APP, **(form.settings if form else {})}
        with (psycopg.connect(dsn, autocommit=True) as conn,
              psycopg.connect(POOLER_DSN, autocommit=True, prepare_threshold=None) as pooled):
            ts: list[Transport] = []
            if "postgrest" in transports:
                tokens = {u: sign_in(api, anon, u, password) for u in ("A", "A2", "B", "revoked")}
                ts.append(PostgrestTransport(api, anon, tokens, conn, password))
            ts += [SqlTransport(name, pooled, None) for name in transports if name.startswith("supavisor")]
            reports[variant] = run_on(variant, conn, None, truth, settings, ts, PROBES_PER_PATH, False, out, git_sha())
    return reports
```

`run_on` with `server_conn=None`: the `server` identity on Supavisor runs as `set local role authenticator` (Task 4). On PostgREST it is `n/a`.

`main()` becomes:

```python
def main() -> int:
    require_free_ports()
    out = results_dir(ROOT, dt.date.today(), git_sha()) / "stack"
    forms = stack_forms(os.environ.get("STACK_SET", "all"))
    version = subprocess.run([CLI, "--version"], check=True, capture_output=True, text=True).stdout.strip()
    password = secrets.token_hex(16)
    with tempfile.TemporaryDirectory(prefix="leakyrag-stack-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        scratch_project(work)
        try:
            _cli(work, "start", "-x", EXCLUDE)
            started = images()
            if not started:
                raise RuntimeError(f"no {PROJECT} container is running after start: refusing to seed another project")
            env = status(work)
            checks, record = run_checks(env)                           # F04, F05 as today
            tx = run_forms(env, work, forms, ["postgrest", "supavisor-tx"], out / "tx", password)
        finally:
            _cli(work, "stop", "--project-id", PROJECT, "--no-backup")
        set_pool_mode(work, "session")
        try:
            _cli(work, "start", "-x", EXCLUDE)
            session = run_forms(status(work), work, forms, ["supavisor-session"], out / "session", password)
        finally:
            _cli(work, "stop", "--project-id", PROJECT, "--no-backup")
    code = max(verdict(checks), form_verdict({**{f"{k}@tx": v for k, v in tx.items()},
                                              **{f"{k}@session": v for k, v in session.items()}}),
               key=EXIT_ORDER.index)
    record |= {"images": started, "supabase_cli": version, "stack_set": os.environ.get("STACK_SET", "all")}
    out.mkdir(parents=True, exist_ok=True)
    (out / "env.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    (out / "stack.json").write_text(json.dumps({"exit": code, "checks": [asdict(c) for c in checks]}, indent=2),
                                    encoding="utf-8")
    (out / "stack.md").write_text(render(checks), encoding="utf-8")
    print(render(checks) + f"wrote {out}")
    return code
```

with

```python
EXIT_ORDER = [EXIT_CLEAN, EXIT_INVALID, EXIT_LEAK]   # later = worse: a wrong leak/clean result beats invalid


def form_verdict(reports: dict[str, dict[str, Any]]) -> int:
    """Each form against the manifest, as the self-test judges it, on the stack transports it ran."""
    from leakyrag.selftest import check
    worst = EXIT_CLEAN
    for key, report in reports.items():
        variant = key.split("@")[0]
        if variant == "fixed":
            errors = [] if exit_code(report) == EXIT_CLEAN else [f"fixed exit {exit_code(report)}"]
        else:
            errors = check(M.forms()[variant], report)
        if errors:
            print(f"FAIL {key}: " + "; ".join(errors))
            worst = max(worst, EXIT_INVALID if report["invalid"] else EXIT_LEAK, key=EXIT_ORDER.index)
    return worst
```

Add `exit_code` to the existing `from rlsproof.run import ...` line in `leakyrag/stack.py`; `form_verdict` uses it.

Task 0 F-a found that in session mode the pooler refuses every client at `default_pool_size` 0 (`EMAXCONNSESSION`), so the scratch config's 0 cannot be reused. Amended rule: `set_pool_mode` for session also sets `default_pool_size` to 1 or more; the first pooler connect retries for a bounded time (pooler start-up). If it still cannot connect, delete the second `start`, cut `supavisor-session` (D1), remove it from `STACK_TRANSPORTS` and the manifest, and record it in `docs/repro.md`.

`baselines/run.py`: delete `prepare`, add `from leakyrag.stack import prepare` (its return value is ignored there). `Makefile` `leakyrag-stack`: `export STACK_SET ?= all` and `export PROBES`.

- [ ] **Step 4: Unit tests** — `uv run pytest tests/test_stack.py -q` → pass (stack-marked tests skip).

- [ ] **Step 5: Stack exit check** (spec exit 2)

PowerShell: `$env:STACK_SET='smoke'; $env:PROBES='50'; make leakyrag-stack` — note the wall time.
Then: `Remove-Item Env:STACK_SET; Remove-Item Env:PROBES; make leakyrag-stack` — note the wall time.
Expected: exit 0; `results/<date>-<sha>/stack/{tx,session}/*.md` show every form's own path caught on `postgrest`, `supavisor-tx`, `supavisor-session`; 0 invalid. Put both wall times in the commit body; if the full run is over 60 minutes, say so in the task report (a CI budget decision for the user).

Run `uv run python -m baselines.run --fixed-only` to show the moved `prepare` still works for baselines.

- [ ] **Step 6: Commit**

```bash
git add leakyrag/stack.py baselines/run.py Makefile tests/test_stack.py
git commit -m "feat(leakyrag): forms on PostgREST and Supavisor in both pool modes"
```

---

### Task 10: CI split, docs, phase line

**Files:**
- Modify: `.github/workflows/ci.yml`, `CLAUDE.md` (§4, §5, §12), `docs/audit/traceability.md`, `docs/audit/baseline.md`, `README.md`

- [ ] **Step 1: CI** — in the `leakyrag-stack` job's `make leakyrag-stack` step add:

```yaml
        env:
          STACK_SET: ${{ github.event_name == 'pull_request' && 'smoke' || 'all' }}
          PROBES: ${{ github.event_name == 'pull_request' && '50' || '300' }}
```

and change its summary step to `cat results/*-"$(git rev-parse --short HEAD)"/stack/stack.md results/*-"$(git rev-parse --short HEAD)"/stack/*/fixed.md >> "$GITHUB_STEP_SUMMARY"`. Check: `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12 -color` → no output.

- [ ] **Step 2: Full exit list** (spec exit 1–4)

```bash
make lint test bench
make probe TARGET=fixed
make leakyrag-selftest
make leakyrag-stack
```

Expected: all exit 0. Paste each tail.

- [ ] **Step 3: Docs from the new results** (spec exit 5)

- `CLAUDE.md` §4: `make probe`/`bench` N is per path and transport (`PROBES` default 300); `make leakyrag-stack` runs forms on PostgREST and Supavisor, `STACK_SET=smoke|all`. §5 "Now": verifier row adds `discover`, `identities`, `transports`; tests row adds `tests/test_discover.py`, `tests/test_transports.py`. §12: week 7 phase line from the roadmap.
- `docs/audit/traceability.md`: rows 36, 37, 38, 39, 43, 45, 56, 76, 143 → closed, each linking the results file or test that closes it. `docs/audit/baseline.md` B11 → closed (`tests/test_transports.py`, D5).
- `README.md`: replace leak-bound numbers with the per-path × transport numbers, each linked to `results/<date>-<sha>/fixed.md` or `stack/…`. Wording only "0 leaks in N probes; 95% upper bound X% for this probe set".

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/ci.yml CLAUDE.md docs/ README.md results/
git commit -m "docs: week 6 results, CI smoke split, phase line"
```

Then `superpowers:finishing-a-development-branch` (push, PR, CI green, `ecc:pr-test-analyzer`). Push only when the user says so.

---

## Spec coverage

| Spec item | Task |
|---|---|
| D1 order and cut list | order note; Task 9 Step 3 |
| D2 fill or unprobed + exit 3 | 1, 2, 6 |
| D3 N per path × transport, 300 / 50 | 5, 6, 9, 10 |
| D4 `Path`, `Transport`, oracle unchanged | 1, 4, 5 |
| D5 error rule | 4, 5, 8 |
| D6 synthetic paths on `sql`; `pooled_session` on Supavisor via the kept F05 checks; F04 unchanged | 5, 9 |
| D7 real Auth tokens, `updateUser` forgery, `n/a` for server/no_token | 8, 5 (`idents_for`, `state`) |
| D8 new files (plus `identities.py`, forced by the import cycle) | 1, 4 |
| Discovery: four lists, exposure, recursive views | 1 |
| Argument filling incl. count-with-default | 2 |
| Reading results + shortcut comment | 2 |
| Probe validity by query kind | 3, 5 |
| Transports table, error mapping, profile headers | 4, 8 |
| F06 forge block + restore check | 5, 8 |
| Manifest names, `transports`, `own_path_errors` | 7 |
| Scenario grid transport axis | 5, 6 |
| Report: `sent`, state, Discovery sections, short cells exit 3, exit order | 6 |
| Stack: `prepare` move, two starts, F04/F05 kept | 9 |
| Make and CI split | 6, 9, 10 |
| Tests 1–10 | 1; 6; 2; 5; 8; 7; 6; 9; 3; 8 |
| Exit 1–5 | 7; 9; 7; 10; 10 |
| Open facts | 0 |

Spec corrections made by this plan: `vector(n)` dimension is not readable from `pg_proc` (mismatch → exit 4; Task 2 Step 5 edits the spec); `rlsproof/identities.py` is added to break the `probes` ↔ `transports` import cycle; `not_probed` in the report is replaced by the Discovery sections.
