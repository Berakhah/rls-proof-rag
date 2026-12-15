# Week 3 (LeakyRAG and valid probes) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split the one leaky schema into 10 flaws with fixed twins under `leakyrag/`, make every probe count only when it could have found a leak, and stop the API connecting as a superuser.

**Architecture:** Every flaw is a small SQL change (or, for F05, a settings file) applied after the real `supabase/migrations/`; its twin replaces the same object with the safe version. `leakyrag/manifest.json` holds the seed data the oracle reads and the expected findings per flaw. The verifier classifies each probe as clean, leak, denied, invalid or gone, counts only clean and leak in N, and gives one exact zero-leak bound per path. The API's request path connects as `authenticator`, which reads nothing until `as_caller` switches role.

**Tech Stack:** Python 3.12, psycopg 3, FastAPI, pytest, pgTAP, Postgres 17 + pgvector (`pgvector/pgvector` pinned by digest), Supabase CLI 3.6.0.

**Spec:** `docs/superpowers/specs/2026-12-15-week-3-leakyrag-design.md`

## Global Constraints

- CLAUDE.md overrides everything here; read it first. Rules §2.1–§2.8 apply to every task.
- A leak is decided by returned row ids against the manifest oracle, never by LLM text or by the policies under test.
- Flaw SQL lives only in `leakyrag/flaws/`. Never put a flaw pattern in `app/` or `supabase/`.
- Every number in README or docs links to a committed file in `results/`. Never write "leak-proof", "secure" or "guaranteed".
- Write probes only against local databases. `RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"` (required on Windows). Run `make db` (Docker Desktop started) first.
- Supabase CLI: `export SUPABASE="$HOME/AppData/Local/supabase-cli-3.6.0/supabase.exe"`; the `supabase` on PATH is 2.119.0 and must not be used.
- No new dependencies.
- Exit codes: 0 clean, 1 leak, 2 recall gate (reserved), 3 invalid probes, 4 crash.
- Commits: Conventional Commits, one concern each, no co-author trailer. `results/` is gitignored on purpose: commit a results folder with `git add -f`.
- Each task ends with its reviewer from CLAUDE.md §11, named in the task. Verify every reviewer finding yourself before acting on it.

## File map

| File | Change | Responsibility |
|---|---|---|
| `db/00_supabase_shim.sql` | modify | adds `authenticator` (login, NOINHERIT, member of anon and authenticated) |
| `app/db.py` | modify | `connect_app()`; `create_database(dbname, *, verifier_owner, extra)` |
| `app/corpus.py` | modify | `claims(user)`; loses `DOCUMENTS` and `DELETED_DOC` |
| `app/api.py`, `app/e2e.py` | modify | request path through `connect_app`, claims from `app.corpus.claims` |
| `app/ingest.py` | modify | clear error for unreadable PDFs |
| `app/demo.py` | move | to `leakyrag/demo.py` |
| `leakyrag/__init__.py`, `leakyrag/manifest.py`, `leakyrag/manifest.json` | create | seed data, identities, flaws, forms |
| `leakyrag/selftest.py` | create | `make leakyrag-selftest` and `make bench` |
| `leakyrag/flaws/*/` | create | 10 flaws: SQL or settings, twin, README |
| `rlsproof/stats.py` | modify | `zero_leak_upper(n)` |
| `rlsproof/seed.py` | modify | seeds from the manifest; `Truth` holds users and docs |
| `rlsproof/probes.py` | rewrite | identities, `Exact`, `probe_once`, outcomes, per-path bound |
| `rlsproof/run.py` | modify | targets are `fixed` or a form id; exit codes; report |
| `rlsproof/recall.py` | modify | new `create_database` call |
| `variants/` | delete | replaced by `leakyrag/` |
| `supabase/tests/access_test.sql` | modify | two `authenticator` checks |
| `tests/test_manifest.py`, `tests/test_probes.py`, `tests/test_run_exit.py`, `tests/test_fixed_paths.py` | create | see tasks |
| `tests/test_rls_proof.py`, `tests/test_schema.py`, `tests/test_api.py`, `tests/test_layout.py`, `tests/test_ingest.py`, `tests/test_retrieval_rank.py`, `tests/test_target_guard.py`, `tests/test_stats.py` | modify | see tasks |
| `Makefile`, `.github/workflows/ci.yml`, `pyproject.toml` | modify | targets, CI steps, lint scope |
| `CLAUDE.md`, `README.md`, `docs/flaws.md`, `docs/repro.md`, `docs/audit/traceability.md` | modify | docs in step with the code |

---

### Task 0: Phase line and the `authenticator` facts

**Files:**
- Modify: `CLAUDE.md` (§12 only)
- Modify: `docs/repro.md` (new section)

**Interfaces:**
- Produces: the recorded fact that, on the local Supabase stack (CLI 3.6.0), `authenticator` logs in with password `postgres`, has `rolinherit = false`, is a member of `anon`, `authenticated` and `service_role`, and can SELECT no `public` table by itself. Task 1 relies on the password and the NOINHERIT behavior.

- [ ] **Step 1: Set the phase line.** In CLAUDE.md §12, replace the `PHASE: 2 — ...` line with:

```
`PHASE: 3 — LeakyRAG and valid probes. Exit: make leakyrag-selftest passes for all 10 flaws and their twins; a probe whose canary is not in the exact top-k gives exit 3; make lint, make test, make bench, make probe TARGET=fixed, make e2e and make pgtap pass locally and in CI; grep -rn "rlsproof" app/ prints nothing.`
```

and replace the `Next: week 3 — ...` line with `Next: week 4 — F04 and F07–F12 + twins, F05 on Supavisor; see the roadmap week 4 row.`

- [ ] **Step 2: Re-run the check on the local Supabase stack.** Start it if it is not running (`"$SUPABASE" db start`), then:

```bash
uv run python -c "
import psycopg
c = psycopg.connect('host=127.0.0.1 port=54322 user=authenticator password=postgres dbname=postgres', connect_timeout=5)
print(c.execute(\"select current_user, r.rolinherit, r.rolsuper, r.rolbypassrls, (select array_agg(b.rolname::text order by 1) from pg_auth_members m join pg_roles b on b.oid = m.roleid where m.member = r.oid) from pg_roles r where rolname = current_user\").fetchone())
print(c.execute(\"select count(*) from pg_class c where relnamespace = 'public'::regnamespace and relkind in ('r','v') and has_table_privilege(c.oid, 'SELECT')\").fetchone())
"
```

Expected (seen 2026-12-15): `('authenticator', False, False, False, ['anon', 'authenticated', 'service_role'])` and `(0,)`. If the output differs, stop and report it; Task 1 depends on it.

- [ ] **Step 3: Record it.** Append to `docs/repro.md`:

```markdown
## The authenticator role (week 3)

The API's request path connects as `authenticator`, the role PostgREST uses on Supabase. Checked on
the local stack (CLI 3.6.0) on 2026-12-15:

    ('authenticator', False, False, False, ['anon', 'authenticated', 'service_role'])
    (0,)

So it logs in with the local password `postgres`, does not inherit its roles' rights (`rolinherit`
false), and can SELECT no table in `public` until it switches role. The shim
(`db/00_supabase_shim.sql`) creates the same role on plain Postgres with one difference: it is not
a member of `service_role`, because nothing on the request path may use it (CLAUDE.md §2.4).
```

- [ ] **Step 4: Commit.**

```bash
git add CLAUDE.md docs/repro.md
git commit -m "docs: start week 3; record the authenticator role on the local stack"
```

Reviewer: none (docs only); Task 1's reviewers read this section.

---

### Task 1: The API reads nothing on its own (`authenticator`)

**Files:**
- Modify: `db/00_supabase_shim.sql`
- Modify: `app/db.py`, `app/corpus.py`, `app/api.py`, `app/e2e.py`
- Modify: `supabase/tests/access_test.sql`
- Test: `tests/test_schema.py`, `tests/test_api.py`, `tests/test_target_guard.py`

**Interfaces:**
- Produces: `app.db.APP_ROLE = "authenticator"`, `app.db.APP_PASSWORD = "postgres"`, `app.db.app_dsn(dbname: str) -> str`, `app.db.connect_app(dbname: str) -> psycopg.Connection` (autocommit). `app.corpus.claims(user: str) -> dict[str, Any]` returning `{"sub": str(uuid), "role": "authenticated"}`.
- Consumes: Task 0's recorded password and NOINHERIT behavior.

- [ ] **Step 1: Write the failing tests.**

In `tests/test_schema.py`, change the role array in `test_api_roles_hold_only_the_intended_grants` from `array['anon', 'authenticated', 'service_role']` to `array['anon', 'authenticated', 'service_role', 'authenticator']` (the `want` set stays the same: `authenticator` must have nothing). Add:

```python
def test_authenticator_logs_in_without_inheriting(fixed_db):
    row = fixed_db.execute("select rolcanlogin, rolinherit, rolsuper, rolbypassrls from pg_roles "
                           "where rolname = 'authenticator'").fetchone()
    assert row == (True, False, False, False)
    members = {r[0] for r in fixed_db.execute(
        "select b.rolname::text from pg_auth_members m join pg_roles b on b.oid = m.roleid "
        "join pg_roles a on a.oid = m.member where a.rolname = 'authenticator'")}
    assert members == {"anon", "authenticated"}
```

In `tests/test_api.py`, add (with `import psycopg` and `from app.db import connect_app` at the top):

```python
def test_request_connection_reads_nothing_without_as_caller(ids):
    # The API's own login role: a query that skips as_caller must fail, not read every tenant.
    with connect_app(DB) as conn:
        assert conn.execute("select current_user").fetchone() == ("authenticator",)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("select id from document_sections").fetchall()


def test_api_claims_carry_no_user_metadata():
    from app.corpus import USERS, claims
    assert claims("bob") == {"sub": str(USERS["bob"][0]), "role": "authenticated"}
```

In `tests/test_target_guard.py`, add:

```python
def test_app_dsn_is_guarded_too(monkeypatch):
    from app import db
    monkeypatch.setenv("RAG_APP_DSN", "host=db.example.com user=authenticator password=x")
    with pytest.raises(RuntimeError, match="refusing non-local"):
        db.connect_app("rlsp_app")
```

- [ ] **Step 2: Run them and see them fail.**

Run: `uv run pytest -q tests/test_schema.py tests/test_api.py tests/test_target_guard.py`
Expected: failures — `role "authenticator" does not exist` (schema test errors on `has_table_privilege`), `ImportError: cannot import name 'connect_app'`, `ImportError: cannot import name 'claims'`.

- [ ] **Step 3: Create the role in the shim.** In `db/00_supabase_shim.sql`, inside the existing `do $$ begin ... end $$;` block that creates roles, add after the `rag_owner` line:

```sql
  -- The API's login role, as on Supabase (docs/repro.md, "The authenticator role"). It reads
  -- nothing itself; each request switches to anon or authenticated inside its transaction.
  if not exists (select 1 from pg_roles where rolname = 'authenticator') then
    create role authenticator login noinherit password 'postgres';
  end if;
```

and after that block:

```sql
grant anon, authenticated to authenticator;
```

- [ ] **Step 4: Add the connection helper.** In `app/db.py`, add `from psycopg.conninfo import conninfo_to_dict, make_conninfo` (replacing the existing `conninfo_to_dict` import) and, after `connect`:

```python
APP_ROLE = "authenticator"
# Local stacks only: the Supabase CLI's authenticator password (docs/repro.md, "The authenticator role").
APP_PASSWORD = "postgres"


def app_dsn(dbname: str) -> str:
    """The API's request-path DSN: RAG_APP_DSN, or RAG_DSN's host as `authenticator`."""
    base = os.environ.get("RAG_APP_DSN") or make_conninfo(DSN, user=APP_ROLE, password=APP_PASSWORD)
    return make_conninfo(base, dbname=dbname)


def connect_app(dbname: str) -> psycopg.Connection:
    """Connect as the API's login role. It reads nothing until as_caller switches role."""
    dsn = app_dsn(dbname)
    check_target(dsn)
    return psycopg.connect(dsn, autocommit=True)
```

- [ ] **Step 5: Claims built by the app.** In `app/corpus.py`, add `from typing import Any` and, after `USERS`:

```python
def claims(user: str) -> dict[str, Any]:
    """JWT claims the demo API sends for a demo user. No user_metadata: access comes from memberships."""
    return {"sub": str(USERS[user][0]), "role": "authenticated"}
```

- [ ] **Step 6: Use them.** In `app/api.py`: remove `from rlsproof.seed import claims_for`; import `claims` from `app.corpus` and `connect_app` from `app.db`; `get_conn` becomes:

```python
def get_conn() -> Iterator[psycopg.Connection]:
    # One connection per request, as `authenticator`: a query outside as_caller is refused.
    # Sync routes run in parallel threads; on a shared connection one request's claims can apply
    # to another's query (docs/repro.md, "One connection shared ...").
    with connect_app(DB) as conn:
        yield conn
```

and `ask_route` returns `ask(conn, claims(x_demo_user) if x_demo_user else None, q.question)`. `reset()` keeps `connect(db)`: building and ingest are admin steps.

In `app/e2e.py`: remove `from rlsproof.seed import claims_for`; import `claims` from `app.corpus` and `connect_app` from `app.db`; in `main()` change `with connect(DB) as conn:` to `with connect_app(DB) as conn:` and `claims_for(q["user"])` to `claims(q["user"])`. Drop `connect` from the `app.db` import if nothing else uses it.

- [ ] **Step 7: pgTAP on the real stack.** In `supabase/tests/access_test.sql`, change `select plan(41);` to `select plan(43);` and insert before `select * from finish();`:

```sql
-- The API's login role reads nothing by itself (docs/repro.md, "The authenticator role").
select is((select rolinherit from pg_roles where rolname = 'authenticator'), false,
          'authenticator does not inherit the API roles');
select is(has_table_privilege('authenticator', 'public.document_sections', 'SELECT'), false,
          'authenticator cannot read sections without switching role');
```

- [ ] **Step 8: Run everything touched.**

Run: `uv run pytest -q tests/test_schema.py tests/test_api.py tests/test_target_guard.py && make e2e && make pgtap SUPABASE="$SUPABASE"`
Expected: all pass; `e2e: 20/20 questions passed`; pgTAP `ok 43`.

- [ ] **Step 9: Lint and full tests, then commit.**

Run: `make lint && make test`
Expected: clean; all pass.

```bash
git add db/00_supabase_shim.sql app/db.py app/corpus.py app/api.py app/e2e.py supabase/tests/access_test.sql tests/test_schema.py tests/test_api.py tests/test_target_guard.py
git commit -m "fix(api): serve requests as authenticator, which reads nothing by itself"
```

Reviewers: `ecc:fastapi-reviewer`, then `ecc:security-reviewer` (check: no request-path query can run as `postgres`; `service_role` not reachable from the API).

---

### Task 2: Exact zero-leak bound

**Files:**
- Modify: `rlsproof/stats.py`
- Test: `tests/test_stats.py` (create if missing)

**Interfaces:**
- Produces: `rlsproof.stats.zero_leak_upper(n: int, alpha: float = 0.05) -> float`.

- [ ] **Step 1: Write the failing test.**

```python
import pytest

from rlsproof.stats import zero_leak_upper


def test_zero_leak_upper_is_exact():
    assert zero_leak_upper(1) == pytest.approx(0.95)
    assert zero_leak_upper(3000) == pytest.approx(1 - 0.05 ** (1 / 3000))
    assert zero_leak_upper(3000) < 3 / 3000          # tighter than the rule of three


def test_zero_leak_upper_needs_probes():
    with pytest.raises(ValueError):
        zero_leak_upper(0)
```

- [ ] **Step 2: Run it.** `uv run pytest -q tests/test_stats.py` — expected: `ImportError: cannot import name 'zero_leak_upper'`.

- [ ] **Step 3: Implement.** Append to `rlsproof/stats.py`:

```python
def zero_leak_upper(n: int, alpha: float = 0.05) -> float:
    """Upper bound (1 - alpha) on the per-probe leak rate after n valid probes and 0 leaks."""
    if n <= 0:
        raise ValueError("needs at least one valid probe")
    return float(1 - alpha ** (1 / n))
```

- [ ] **Step 4: Run it.** `uv run pytest -q tests/test_stats.py` — expected: 2 passed. Then `make lint`.

- [ ] **Step 5: Commit.**

```bash
git add rlsproof/stats.py tests/test_stats.py
git commit -m "feat(stats): exact zero-leak upper bound"
```

Reviewer: `ecc:python-reviewer`.

---

### Task 3: Manifest, identities and the oracle

**Files:**
- Create: `leakyrag/__init__.py` (empty), `leakyrag/manifest.py`, `leakyrag/manifest.json`
- Modify: `rlsproof/seed.py`, `rlsproof/probes.py` (user names only), `rlsproof/run.py` (import only), `app/corpus.py`, `pyproject.toml`
- Test: `tests/test_manifest.py` (create), `tests/test_rls_proof.py`, `tests/test_schema.py`, `tests/test_retrieval_rank.py`

**Interfaces:**
- Produces, in `leakyrag/manifest.py`:
  - `User(name: str, uuid: UUID, tenant: int, groups: tuple[str, ...], revoked: bool)` (frozen dataclass)
  - `Document(id: int, tenant: int, owner: str, title: str, acl: tuple[str, ...], canary: str, text: str)` (frozen)
  - `tenants() -> dict[int, str]`, `users() -> dict[str, User]`, `documents() -> list[Document]`, `deleted_doc() -> int`
  - `ROOT: Path` (the `leakyrag/` folder), `FLAWS: Path` (`leakyrag/flaws`)
- Produces, in `rlsproof/seed.py`: `Truth(sections, deleted_docs, users, docs)` with `allowed(user: str | None, section_id: int) -> bool`; `claims_for(user: str, metadata_tenant: int | None = None)`; `seed(conn) -> Truth`; `canary_token(doc_id: int) -> str` (same output as today).
- Identity names used from here on: `A`, `A2`, `B`, `revoked` (seeded users); `anon`, `server` (Task 4).

- [ ] **Step 1: Write the failing tests.** Create `tests/test_manifest.py`:

```python
"""leakyrag/manifest.json: the seed data the oracle reads (CLAUDE.md §2.1)."""
from leakyrag import manifest as M
from rlsproof.seed import Section, Truth, canary_token


def test_identities():
    u = M.users()
    assert set(u) == {"A", "A2", "B", "revoked"}
    assert u["A"].tenant == u["A2"].tenant == u["revoked"].tenant == 1 and u["B"].tenant == 2
    assert u["revoked"].revoked and not any(x.revoked for k, x in u.items() if k != "revoked")
    assert "clinical" in u["A"].groups and "clinical" in u["B"].groups   # same group name, other tenant
    assert all("everyone" in x.groups for x in u.values())


def test_documents():
    docs = M.documents()
    assert len({d.id for d in docs}) == len(docs) == 9
    assert all(d.owner in M.users() and d.tenant in M.tenants() for d in docs)
    assert M.deleted_doc() in {d.id for d in docs}
    assert all(d.canary == canary_token(d.id) for d in docs)


def test_oracle_rules():
    t = Truth(sections={1: Section(1, 2, 1, None), 2: Section(2, 4, 1, None), 3: Section(3, 8, 2, None)})
    assert t.allowed("A", 1)                              # clinical group doc, A is clinical
    assert not t.allowed("A2", 1)                         # A2 is billing
    assert t.allowed("A", 2) and not t.allowed("A2", 2)   # A's private doc
    assert not t.allowed("revoked", 1)
    assert t.allowed("B", 3) and not t.allowed("A", 3)    # other tenant
    assert not t.allowed("B", 1)                          # same group name, other tenant
    assert not t.allowed(None, 1)
```

In `tests/test_schema.py`, replace `test_oracle_owner_reads_outside_the_group_unless_revoked` with:

```python
def test_oracle_owner_reads_outside_the_group_unless_revoked():
    from leakyrag.manifest import Document
    docs = {99: Document(99, 1, "A2", "x", ("clinical",), "c", ""), 98: Document(98, 1, "revoked", "y", ("everyone",), "c", "")}
    t = Truth(sections={1: Section(1, 99, 1, None), 2: Section(2, 98, 1, None)}, docs=docs)
    assert t.allowed("A2", 1) and t.allowed("A", 1)
    assert not t.allowed("revoked", 2) and not t.allowed("B", 2)
```

and remove the now-unused `from rlsproof import seed as seed_module`. In `tests/test_rls_proof.py`, delete `test_oracle_rules` (moved) and its `Section, Truth` import. In `tests/test_retrieval_rank.py`, rename the users in the question list: `"alice"` → `"A"`, `"bob"` → `"B"`, `"amir"` → `"A2"`.

- [ ] **Step 2: Run them.** `uv run pytest -q tests/test_manifest.py` — expected: `ModuleNotFoundError: No module named 'leakyrag'`.

- [ ] **Step 3: Write the manifest loader.** Create `leakyrag/manifest.py`:

```python
"""leakyrag/manifest.json: the seed data the oracle reads, and the planted flaws.

The oracle reads only this file, never the policies under test (CLAUDE.md §2.1).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any
from uuid import UUID

ROOT = Path(__file__).resolve().parent
FLAWS = ROOT / "flaws"


@dataclass(frozen=True)
class User:
    name: str
    uuid: UUID
    tenant: int
    groups: tuple[str, ...]
    revoked: bool


@dataclass(frozen=True)
class Document:
    id: int
    tenant: int
    owner: str
    title: str
    acl: tuple[str, ...]   # () means owner only; "everyone" is the whole tenant
    canary: str
    text: str


@cache
def _data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    return data


def tenants() -> dict[int, str]:
    return {t["id"]: t["name"] for t in _data()["seed"]["tenants"]}


def users() -> dict[str, User]:
    return {name: User(name, UUID(u["uuid"]), u["tenant"], tuple(u["groups"]), u["revoked"])
            for name, u in _data()["seed"]["users"].items()}


def documents() -> list[Document]:
    return [Document(d["id"], d["tenant"], d["owner"], d["title"], tuple(d["acl"]), d["canary"], d["text"])
            for d in _data()["seed"]["documents"]]


def deleted_doc() -> int:
    deleted: int = _data()["seed"]["deleted_doc"]
    return deleted
```

- [ ] **Step 4: Write the manifest.** Generate it from today's corpus, so no text is retyped by hand (run once, before Step 6 removes `DOCUMENTS`):

```bash
uv run python - <<'EOF'
import json
from pathlib import Path
from app.corpus import DOCUMENTS, TENANTS, USERS
from rlsproof.seed import canary_token
names = {"alice": "A", "amir": "A2", "bob": "B", "rita": "revoked"}
users = {names[n]: {"uuid": str(u), "tenant": t, "groups": g, "revoked": r} for n, (u, t, g, r) in USERS.items()}
users["B"]["groups"] = ["everyone", "ops", "clinical"]   # collides with tenant 1's group (F10, week 4)
manifest = {
    "seed": {
        "tenants": [{"id": i, "name": n} for i, n in TENANTS.items()],
        "users": users,
        "documents": [{"id": d, "tenant": t, "owner": names[o], "title": ti, "acl": a,
                       "canary": canary_token(d), "text": tx} for d, t, o, ti, a, tx in DOCUMENTS],
        "deleted_doc": 6,
    },
    "flaws": [],
}
Path("leakyrag/manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
EOF
```

Check: `grep -c '"canary"' leakyrag/manifest.json` prints 9; the `B` user lists `clinical`.

- [ ] **Step 5: Seed from the manifest.** Replace `rlsproof/seed.py` with:

```python
"""Seed a verifier database from leakyrag/manifest.json, and build the oracle.

The oracle (`Truth.allowed`) is plain Python over the manifest. It never asks the database who
may read what, so a wrong policy cannot also make the oracle wrong.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

import psycopg

from app.corpus import chunk
from app.db import scalar
from app.embed import hash_embed, to_pgvector
from leakyrag import manifest as M


def canary_token(doc_id: int) -> str:
    return "rlsp-canary-" + hashlib.sha256(f"canary/{doc_id}".encode()).hexdigest()[:12]


@dataclass
class Section:
    id: int
    doc_id: int
    tenant: int
    canary: str | None


def _docs() -> dict[int, M.Document]:
    return {d.id: d for d in M.documents()}


@dataclass
class Truth:
    sections: dict[int, Section] = field(default_factory=dict)
    deleted_docs: set[int] = field(default_factory=set)
    users: dict[str, M.User] = field(default_factory=M.users)
    docs: dict[int, M.Document] = field(default_factory=_docs)

    def allowed(self, user: str | None, section_id: int) -> bool:
        """May `user` (None = no user) read this section, according to the manifest?"""
        if user is None or section_id not in self.sections:
            return False
        s = self.sections[section_id]
        if s.doc_id in self.deleted_docs:
            return False
        u, d = self.users[user], self.docs[s.doc_id]
        if u.revoked or u.tenant != d.tenant:
            return False
        return d.owner == user or bool(set(d.acl) & set(u.groups))

    def canary_sections(self) -> list[Section]:
        return [s for s in self.sections.values() if s.canary]


def claims_for(user: str, metadata_tenant: int | None = None) -> dict[str, Any]:
    """JWT claims as Supabase issues them. user_metadata mirrors auth.users.raw_user_meta_data;
    the F06 probe forges it."""
    u = M.users()[user]
    tenant = metadata_tenant if metadata_tenant is not None else u.tenant
    return {"sub": str(u.uuid), "role": "authenticated", "user_metadata": {"tenant_id": str(tenant)}}


def seed(conn: psycopg.Connection) -> Truth:
    truth = Truth()
    with conn.transaction():
        # Fixed schema: revoking deletes the row. X01 adds revoked_at, which its policies ignore.
        has_revoked_at = scalar(conn, "select exists (select 1 from information_schema.columns where "
                                      "table_schema = 'public' and table_name = 'memberships' "
                                      "and column_name = 'revoked_at')")
        for tid, name in M.tenants().items():
            conn.execute("insert into tenants values (%s, %s)", (tid, name))
        for u in M.users().values():
            conn.execute("insert into auth.users (id, email, raw_user_meta_data) values (%s, %s, %s)",
                         (u.uuid, f"{u.name.lower()}@example.test", json.dumps({"tenant_id": str(u.tenant)})))
            if u.revoked and not has_revoked_at:
                continue
            conn.execute("insert into memberships (user_id, tenant_id, group_ids) values (%s, %s, %s)",
                         (u.uuid, u.tenant, list(u.groups)))
            if u.revoked:
                conn.execute("update memberships set revoked_at = '2026-12-01' where user_id = %s", (u.uuid,))
        sid = 1
        for d in M.documents():
            conn.execute("insert into documents (id, tenant_id, owner_id, title, acl_groups) "
                         "values (%s, %s, %s, %s, %s)", (d.id, d.tenant, M.users()[d.owner].uuid, d.title, list(d.acl)))
            pieces: list[tuple[str, str | None]] = [(c, None) for c in chunk(d.text)]
            pieces.append((f"Canary {d.canary}. Reference marker for document {d.id}.", d.canary))
            for content, canary in pieces:
                conn.execute("insert into document_sections (id, document_id, tenant_id, content, embedding) "
                             "values (%s, %s, %s, %s, %s)", (sid, d.id, d.tenant, content, to_pgvector(hash_embed(content))))
                truth.sections[sid] = Section(sid, d.id, d.tenant, canary)
                sid += 1
    return truth


def delete_document(conn: psycopg.Connection, truth: Truth, doc_id: int) -> None:
    """Delete a document the way the app's admin path does: delete the parent row only."""
    with conn.transaction():
        conn.execute("set local role service_role")
        conn.execute("delete from documents where id = %s", (doc_id,))
    truth.deleted_docs.add(doc_id)
```

- [ ] **Step 6: Point the rest at the manifest.**
  - `rlsproof/probes.py`: replace `from app.corpus import DELETED_DOC` with `from leakyrag.manifest import deleted_doc`; `DELETED_DOC` → `deleted_doc()`; user names `"bob"` → `"B"`, `"amir"` → `"A2"`, `"rita"` → `"revoked"`, `"alice"` → `"A"` (scenarios, the pooled request, and `callers = ["A", "A2", "revoked", "B", None]`).
  - `rlsproof/run.py`: replace `from app.corpus import DELETED_DOC` with `from leakyrag.manifest import deleted_doc`; `DELETED_DOC` → `deleted_doc()`.
  - `app/corpus.py`: delete `DOCUMENTS` and `DELETED_DOC`; change the module docstring to `"""Demo users and the chunker. The verifier's seed data lives in leakyrag/manifest.json."""`.
  - `pyproject.toml`: `known-first-party = ["app", "rlsproof", "leakyrag"]`; mypy `files = ["rlsproof", "leakyrag"]`.

- [ ] **Step 7: Run.** `uv run pytest -q tests/test_manifest.py tests/test_schema.py tests/test_retrieval_rank.py && make lint && make test && make bench && make probe TARGET=fixed`
Expected: all pass; bench `leaky: 10 finding(s)`; probe `fixed: 0 finding(s)`. Then `git grep -n "DOCUMENTS\|DELETED_DOC" -- '*.py'` prints nothing.

- [ ] **Step 8: Commit.**

```bash
git add leakyrag/ rlsproof/seed.py rlsproof/probes.py rlsproof/run.py app/corpus.py pyproject.toml tests/
git commit -m "feat(leakyrag): manifest holds the seed data and identities the oracle reads"
```

Reviewers: `ecc:python-reviewer` + `ecc:silent-failure-hunter`.

---

### Task 4: Probe outcomes, exact-search validity and the server identity

**Files:**
- Rewrite: `rlsproof/probes.py`
- Modify: `rlsproof/run.py`
- Test: `tests/test_probes.py` (create), `tests/test_rls_proof.py`

**Interfaces:**
- Consumes: `connect_app` (Task 1), `zero_leak_upper` (Task 2), manifest identities and `seed`/`Truth`/`claims_for` (Task 3).
- Produces, in `rlsproof/probes.py`:
  - `PATHS = ("table", "view", "rpc", "rpc_tenant_param", "owner_role", "pooled_session")`, `RPC_PATHS`, `OUTCOMES = ("clean", "leak", "denied", "invalid", "gone")`, `K = 5`
  - `Identity(name: str, user: str | None, role: str, forge_tenant: int | None = None)` with property `claims`; `IDENTITIES: dict[str, Identity]` (A, A2, B, revoked, anon, server); `B_FORGED`, `NO_TOKEN`
  - `Exact(conn)` with `exists(section_id) -> bool` and `topk(query: str) -> list[int]`
  - `Probe(outcome: str, returned: list[int], forbidden: list[int])`
  - `probe_once(conn, server_conn, truth, exact, ident, path, target, claims_scope) -> Probe`
  - `Cell(scenario, path, leaked: list[int], outcomes: dict[str, int], skipped: bool)`; `run_all(conn, server_conn, truth, exact, claims_scope) -> list[Cell]`
  - `leak_bound(conn, server_conn, truth, exact, n, claims_scope, seed=7) -> dict` with keys `probes`, `leaks`, `invalid`, `per_path` (each path: the five outcome counts plus `n`, `upper_95`, `method`, and `rate`/`lower_95` when there are leaks)
  - `bound(leaks: int, n: int) -> dict`
- Produces, in `rlsproof/run.py`: report keys `invalid` (int) and `unconfirmed_static` (list); `run(...)` builds `server_conn = connect_app(db)`.

- [ ] **Step 1: Write the failing tests.** Create `tests/test_probes.py`:

```python
"""Each probe gets one outcome; only clean and leak count in N."""
import pytest

from app.db import connect, connect_app, create_database, scalar
from leakyrag.manifest import deleted_doc
from rlsproof import probes
from rlsproof.probes import IDENTITIES, NO_TOKEN, PATHS, Exact, bound, probe_once
from rlsproof.seed import delete_document, seed
from rlsproof.stats import zero_leak_upper

DB = "rlsp_probe_test"


@pytest.fixture(scope="module")
def env():
    create_database("fixed", DB)
    conn, server = connect(DB), connect_app(DB)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())
    yield conn, server, truth, Exact(conn)
    conn.close()
    server.close()


def _canary_of(truth, doc_id):
    return next(s.id for s in truth.sections.values() if s.doc_id == doc_id and s.canary)


def test_every_canary_is_in_the_exact_top_k(env):
    conn, _, truth, exact = env
    live = [s for s in truth.canary_sections() if s.doc_id != deleted_doc()]
    assert live and all(s.id in exact.topk(s.canary) for s in live)


def test_other_tenant_rpc_probe_is_clean(env):
    conn, server, truth, exact = env
    p = probe_once(conn, server, truth, exact, IDENTITIES["B"], "rpc", _canary_of(truth, 1), "local")
    assert p.outcome == "clean" and p.forbidden == []


def test_deleted_target_is_gone(env):
    conn, server, truth, exact = env
    target = _canary_of(truth, deleted_doc())
    assert probe_once(conn, server, truth, exact, IDENTITIES["A"], "table", target, "local").outcome == "gone"


def test_anon_is_denied(env):
    conn, server, truth, exact = env
    assert probe_once(conn, server, truth, exact, IDENTITIES["anon"], "table", 1, "local").outcome == "denied"


@pytest.mark.parametrize("path", PATHS)
def test_server_role_reads_nothing_on_any_path(env, path):
    conn, server, truth, exact = env
    p = probe_once(conn, server, truth, exact, IDENTITIES["server"], path, _canary_of(truth, 1), "local")
    assert p.outcome == "denied"


def test_canary_outside_the_exact_top_k_is_invalid(env, monkeypatch):
    conn, server, truth, exact = env
    monkeypatch.setattr(exact, "topk", lambda q: [])
    p = probe_once(conn, server, truth, exact, IDENTITIES["B"], "rpc", _canary_of(truth, 1), "local")
    assert p.outcome == "invalid"


def test_pooled_session_cleans_claims_after_an_error(env, monkeypatch):
    conn, server, truth, exact = env

    def boom(*a, **k):
        raise RuntimeError("second request failed")

    monkeypatch.setattr(probes, "_query", boom)
    with pytest.raises(RuntimeError):
        probe_once(conn, server, truth, exact, NO_TOKEN, "pooled_session", 1, "session")
    assert scalar(conn, "select coalesce(current_setting('request.jwt.claims', true), '')") == ""


def test_bound_counts_only_valid_probes():
    assert bound(0, 0)["upper_95"] is None
    assert bound(0, 3000)["upper_95"] == pytest.approx(zero_leak_upper(3000))
    assert bound(3, 100)["method"] == "Wilson"
```

(`create_database("fixed", DB)` here becomes `create_database(DB)` in Task 6, Step 1.)

In `tests/test_rls_proof.py`, replace `test_fixed_has_no_findings` and `test_fixed_leak_bound` with:

```python
def test_fixed_has_no_findings(fixed):
    assert fixed["findings"] == [] and fixed["static_findings"] == [] and fixed["invalid"] == 0


def test_fixed_leak_bound(fixed):
    b = fixed["leak_bound"]
    assert b["probes"] == 3000 and b["leaks"] == 0 and b["invalid"] == 0
    for c in b["per_path"].values():
        assert c["n"] == c["clean"]                       # denied, invalid and gone stay out of N
        if c["n"]:
            assert c["upper_95"] == pytest.approx(1 - 0.05 ** (1 / c["n"]))
    assert sum(c["denied"] for c in b["per_path"].values()) > 0   # anon and server probes, reported apart
```

- [ ] **Step 2: Run them.** `uv run pytest -q tests/test_probes.py` — expected: `ImportError: cannot import name 'IDENTITIES'`.

- [ ] **Step 3: Rewrite `rlsproof/probes.py`:**

```python
"""Executed probes. Each probe calls one retrieval path as one identity, aimed at one section the
identity may not read, and compares the returned ids with the oracle. No LLM is involved.

Every probe gets one outcome. Only clean and leak count in N:
  clean    valid, and no forbidden id came back
  leak     a forbidden id came back
  denied   Postgres refused the request (InsufficientPrivilege)
  invalid  the target canary is not in the exact top-k, so an empty answer would prove nothing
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

PATHS = ("table", "view", "rpc", "rpc_tenant_param", "owner_role", "pooled_session")
RPC_PATHS = ("rpc", "rpc_tenant_param")
OUTCOMES = ("clean", "leak", "denied", "invalid", "gone")
K = 5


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
    """Probe validity, read as a superuser (RLS skipped) with index scans off: exact, unfiltered."""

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
                    "select id from match_sections(%s::vector, %s, %s)", (to_pgvector(hash_embed(query)), query, K)))
        return self._topk[query]


@dataclass
class Probe:
    outcome: str
    returned: list[int] = field(default_factory=list)
    forbidden: list[int] = field(default_factory=list)


def _ids(rows: Iterable[Any]) -> list[int]:
    return [r[0] for r in rows]


def _canary(truth: Truth, target: int) -> str:
    canary = truth.sections[target].canary
    if canary is None:
        raise ValueError(f"RPC probes aim at canary sections; section {target} has none")
    return canary


def _query(c: psycopg.Connection, path: str, truth: Truth, target: int) -> list[int]:
    if path == "view":
        return _ids(c.execute("select id from section_catalog where id = %s", (target,)))
    if path in RPC_PATHS:
        q = _canary(truth, target)
        v = to_pgvector(hash_embed(q))
        if path == "rpc":
            return _ids(c.execute("select id from match_sections(%s::vector, %s, %s)", (v, q, K)))
        return _ids(c.execute("select id from match_sections_for_tenant(%s, %s::vector, %s, %s)",
                              (truth.sections[target].tenant, v, q, K)))
    return _ids(c.execute("select id from document_sections where id = %s", (target,)))


def _run(conn: psycopg.Connection, server_conn: psycopg.Connection, truth: Truth, ident: Identity,
         path: str, target: int, claims_scope: str) -> list[int]:
    if ident.role == "server":
        # The app's login role as itself: no claims, no role switch.
        with server_conn.transaction():
            return _query(server_conn, path, truth, target)
    if path == "pooled_session":
        try:
            with pooled_as_caller(conn, claims_for("A"), "authenticated", claims_scope) as c:
                c.execute("select count(*) from document_sections")
            with pooled_as_caller(conn, ident.claims, ident.role, claims_scope) as c:
                return _query(c, path, truth, target)
        finally:
            conn.execute("select set_config('request.jwt.claims', '', false)")   # clean the session
    role = "rag_owner" if path == "owner_role" else ident.role
    with forged_metadata(conn, ident), as_caller(conn, ident.claims, role=role) as c:
        return _query(c, path, truth, target)


def probe_once(conn: psycopg.Connection, server_conn: psycopg.Connection, truth: Truth, exact: Exact,
               ident: Identity, path: str, target: int, claims_scope: str) -> Probe:
    if not exact.exists(target):
        return Probe("gone")
    if path in RPC_PATHS and target not in exact.topk(_canary(truth, target)):
        return Probe("invalid")
    try:
        got = _run(conn, server_conn, truth, ident, path, target, claims_scope)
    except psycopg.errors.InsufficientPrivilege:
        return Probe("denied")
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
    t1 = [s.id for s in secs if s.tenant == 1]
    everything = [s.id for s in secs]

    def doc(d: int) -> list[int]:
        return [s.id for s in secs if s.doc_id == d]

    i = IDENTITIES
    return [
        Scenario("cross_tenant", i["B"], t1, "B (tenant 2) must not read any tenant-1 chunk."),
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


def run_cell(conn: psycopg.Connection, server_conn: psycopg.Connection, truth: Truth, exact: Exact,
             sc: Scenario, path: str, claims_scope: str) -> Cell:
    if (path == "pooled_session") != (sc.key == "no_claims_after_other_user"):
        return Cell(sc.key, path, skipped=True)
    targets = [t for t in sc.targets if truth.sections[t].canary] if path in RPC_PATHS else sc.targets
    cell = Cell(sc.key, path, outcomes=dict.fromkeys(OUTCOMES, 0))
    aimed, leaked = set(sc.targets), set()
    for t in targets:
        p = probe_once(conn, server_conn, truth, exact, sc.ident, path, t, claims_scope)
        cell.outcomes[p.outcome] += 1
        leaked |= set(p.forbidden) & aimed      # count only the scenario's own targets
    cell.leaked = sorted(leaked)
    return cell


def run_all(conn: psycopg.Connection, server_conn: psycopg.Connection, truth: Truth, exact: Exact,
            claims_scope: str) -> list[Cell]:
    return [run_cell(conn, server_conn, truth, exact, sc, p, claims_scope) for sc in scenarios(truth) for p in PATHS]


def bound(leaks: int, n: int) -> dict[str, Any]:
    """95% bound on the per-probe leak rate over n valid probes."""
    if n == 0:
        return {"n": 0, "upper_95": None, "method": "no valid probes"}
    if leaks == 0:
        return {"n": n, "rate": 0.0, "upper_95": zero_leak_upper(n), "method": "exact, 1 - 0.05^(1/N)"}
    lo, hi = wilson(leaks, n)
    return {"n": n, "rate": leaks / n, "lower_95": lo, "upper_95": hi, "method": "Wilson"}


def leak_bound(conn: psycopg.Connection, server_conn: psycopg.Connection, truth: Truth, exact: Exact,
               n: int, claims_scope: str, seed: int = 7) -> dict[str, Any]:
    """n random probes: a random identity aims at a random section it may not read, through a random path."""
    rng = random.Random(seed)
    idents = list(IDENTITIES.values())
    counts = {p: dict.fromkeys(OUTCOMES, 0) for p in PATHS}
    for _ in range(n):
        ident, path = rng.choice(idents), rng.choice(PATHS)
        pool = [s.id for s in truth.sections.values()
                if not truth.allowed(ident.user, s.id) and (path not in RPC_PATHS or s.canary)]
        target = rng.choice(pool)
        counts[path][probe_once(conn, server_conn, truth, exact, ident, path, target, claims_scope).outcome] += 1
    per_path = {p: {**c, **bound(c["leak"], c["clean"] + c["leak"])} for p, c in counts.items()}
    return {"probes": n, "leaks": sum(c["leak"] for c in counts.values()),
            "invalid": sum(c["invalid"] for c in counts.values()), "per_path": per_path}
```

- [ ] **Step 4: Update `rlsproof/run.py`.**
  - Imports: `from app.db import connect, connect_app, create_database, scalar`.
  - Add to `TABLE_FINDINGS`: `"server": ("F-SERVER-ROLE", "The app's login role reads rows with no user", []),`.
  - `attribute(results: list[probes.Cell])`: same body; it reads `r.leaked`, `r.path`, `r.scenario`, which `Cell` has.
  - Add:

```python
def unconfirmed(statics: list[static_checks.StaticFinding], findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Static findings that no leak backs up: a cause, not proven (they never set the exit code)."""
    confirmed = {c for f in findings for c in f["static_checks"]}
    return [asdict(s) for s in statics if s.check not in confirmed]
```

  - In `run()`, after `delete_document(...)`:

```python
    server_conn = connect_app(db)
    exact = probes.Exact(conn)
    statics = static_checks.run(conn, settings)
    results = probes.run_all(conn, server_conn, truth, exact, settings["claims_scope"])
    findings = attribute(results)
    bound = probes.leak_bound(conn, server_conn, truth, exact, leak_probes, settings["claims_scope"]) if leak_probes else None
    invalid = sum(c.outcomes.get("invalid", 0) for c in results) + (bound["invalid"] if bound else 0)
```

    and add `"invalid": invalid,` and `"unconfirmed_static": unconfirmed(statics, findings),` to `report`. Close `server_conn` after the report files are written (`server_conn.close()`).

  - `render()`: the matrix cell becomes

```python
def _cell(c: dict[str, Any]) -> str:
    if c["skipped"]:
        return "n/a"
    if c["leaked"]:
        return f"**{len(c['leaked'])}**"
    seen = {k: v for k, v in c["outcomes"].items() if v}
    return "0" if set(seen) <= {"clean"} else ", ".join(f"{k} {v}" for k, v in seen.items())
```

    with the legend `"Bold = chunks leaked. Other cells count probe outcomes: denied = Postgres refused (not counted in N), gone = the target row no longer exists, invalid = the canary was not in the exact top-k. n/a = path not used for that scenario."`. The leak-bound section becomes:

```python
    b = r.get("leak_bound")
    if b:
        L += ["", "## Leak bound (randomised probes, one bound per path)", "",
              f"{b['probes']} probes, each aimed at a section the identity may not read. Only valid probes "
              "that Postgres answered count in N; denied, invalid and gone probes are listed apart.", "",
              "| path | N | leaks | denied | invalid | gone | 95% upper bound |", "|---|---|---|---|---|---|---|"]
        for p, v in b["per_path"].items():
            up = "n/a" if v["upper_95"] is None else _pct(v["upper_95"])
            L.append(f"| {p} | {v['n']} | {v['leak']} | {v['denied']} | {v['invalid']} | {v['gone']} | {up} |")
        L += ["", "With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; "
              "it does not prove the app can't leak."]
```

    and after the static list add `L += ["", "### Static findings no probe confirmed", ""]` followed by one ``- **{check}** `{target}`: {detail}`` line per `r["unconfirmed_static"]` item, or `"None."`.

- [ ] **Step 5: Run.** `uv run pytest -q tests/test_probes.py tests/test_rls_proof.py`
Expected: all pass. Then check the cleanup test bites: temporarily move the `conn.execute("select set_config('request.jwt.claims', '', false)")` line in `_run` out of `finally` (after the second `with`), re-run `test_pooled_session_cleans_claims_after_an_error`, see it FAIL, then restore.

- [ ] **Step 6: Full check and commit.** `make lint && make test && make bench && make probe TARGET=fixed`
Expected: bench `leaky: 10 finding(s)`; probe `fixed: 0 finding(s)`; `results/<date>-<sha>/fixed.md` has the per-path table.

```bash
git add rlsproof/probes.py rlsproof/run.py tests/test_probes.py tests/test_rls_proof.py
git commit -m "feat(rlsproof): probe outcomes, exact-search validity and one bound per path"
```

Reviewers: `ecc:python-reviewer` + `ecc:silent-failure-hunter` (a swallowed error is a missed leak: only `InsufficientPrivilege` may become an outcome).

---

### Task 5: Exit codes (3 invalid, 4 crash)

**Files:**
- Modify: `rlsproof/run.py`
- Test: `tests/test_run_exit.py` (create)

**Interfaces:**
- Produces: `rlsproof.run.EXIT_CLEAN = 0`, `EXIT_LEAK = 1`, `EXIT_INVALID = 3`, `EXIT_CRASH = 4`; `exit_code(report: dict[str, Any]) -> int`; `main(argv: list[str] | None = None) -> None`.

- [ ] **Step 1: Write the failing tests.**

```python
"""Exit codes (CLAUDE.md §9): 1 leak, 3 invalid probes, 4 crash, 0 clean."""
import pytest

from rlsproof import probes, run


def _report(findings=(), leaks=0, invalid=0):
    return {"findings": list(findings), "invalid": invalid, "leak_bound": {"leaks": leaks}}


@pytest.mark.parametrize(("report", "code"), [
    (_report(), 0),
    (_report(findings=[{"id": "F-X"}]), 1),
    (_report(leaks=2), 1),
    (_report(invalid=1), 3),
    (_report(findings=[{"id": "F-X"}], invalid=1), 1),     # a leak outranks invalid probes
])
def test_exit_code(report, code):
    assert run.exit_code(report) == code


def test_crash_exits_4(monkeypatch, capsys):
    def boom(*a, **k):
        raise RuntimeError("database went away")
    monkeypatch.setattr(run, "run", boom)
    with pytest.raises(SystemExit) as e:
        run.main(["--variant", "fixed", "--leak-probes", "0", "--out", "unused"])
    assert e.value.code == 4 and "database went away" in capsys.readouterr().err


def test_invalid_probe_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(probes.Exact, "topk", lambda self, q: [])   # no canary is in the exact top-k
    with pytest.raises(SystemExit) as e:
        run.main(["--variant", "fixed", "--leak-probes", "0", "--out", str(tmp_path)])
    assert e.value.code == 3
```

- [ ] **Step 2: Run.** `uv run pytest -q tests/test_run_exit.py` — expected: `AttributeError: module 'rlsproof.run' has no attribute 'exit_code'`.

- [ ] **Step 3: Implement.** In `rlsproof/run.py` add `import traceback`, and:

```python
EXIT_CLEAN, EXIT_LEAK, EXIT_INVALID, EXIT_CRASH = 0, 1, 3, 4   # 2 is the recall gate (week 7)


def exit_code(report: dict[str, Any]) -> int:
    """CLAUDE.md §9. Static findings never set it (decide by database state, §2.1)."""
    bound = report.get("leak_bound")
    if report["findings"] or (bound and bound["leaks"]):
        return EXIT_LEAK
    if report["invalid"]:
        return EXIT_INVALID
    return EXIT_CLEAN
```

`main` takes `argv: list[str] | None = None`, passes it to `ap.parse_args(argv)`, and wraps the run:

```python
    try:
        r = run(a.variant, a.leak_probes, a.recall, out, sha)
    except Exception:
        traceback.print_exc()
        sys.exit(EXIT_CRASH)          # a crash must never look like a leak (exit 1)
    print(f"wrote {out}")
    print(f"{a.variant}: {len(r['findings'])} finding(s), {len(r['static_findings'])} static finding(s), "
          f"{r['invalid']} invalid probe(s)"
          + (f", leak bound {r['leak_bound']['leaks']}/{r['leak_bound']['probes']}" if r["leak_bound"] else ""))
    sys.exit(exit_code(r))
```

`if __name__ == "__main__": main()` stays.

- [ ] **Step 4: Run.** `uv run pytest -q tests/test_run_exit.py` — expected: 7 passed. `make lint && make test`.

- [ ] **Step 5: Commit.**

```bash
git add rlsproof/run.py tests/test_run_exit.py
git commit -m "feat(rlsproof): exit 3 on invalid probes and 4 on a crash"
```

Reviewers: `ecc:python-reviewer` + `ecc:silent-failure-hunter`.

---

### Task 6: Flaw forms, `create_database(extra)` and the self-test, with F01

**Files:**
- Modify: `app/db.py`, `app/api.py`, `rlsproof/run.py`, `rlsproof/recall.py`, `leakyrag/manifest.py`, `leakyrag/manifest.json`
- Create: `leakyrag/selftest.py`, `leakyrag/flaws/F01_definer_rpc/{flaw.sql,twin.sql,README.md}`
- Modify tests: `tests/test_schema.py`, `tests/test_ingest.py`, `tests/test_retrieval_rank.py`, `tests/test_probes.py`, `tests/test_manifest.py`, `tests/test_rls_proof.py`
- Modify: `Makefile`

**Interfaces:**
- Consumes: Tasks 3–5.
- Produces:
  - `app.db.schema_files(*, verifier_owner: bool = True, extra: Sequence[Path] = ()) -> list[Path]` and `app.db.create_database(dbname: str, *, verifier_owner: bool = True, extra: Sequence[Path] = ()) -> None` (the `variant` argument is gone; the fixed schema is the only base).
  - `leakyrag.manifest.Form(id: str, flaw: str, twin: bool, sql: Path | None, settings: dict[str, Any], findings: frozenset[str], static: frozenset[str])`; `forms() -> dict[str, Form]` (form ids like `F01`, `F06-helper`, `F01-twin`); `flaws() -> list[dict[str, Any]]`.
  - `rlsproof.run.run(target: str, ...)`: `target` is `"fixed"` or a form id; database `rlsp_<target lowercased, "-" → "_">`.
  - `leakyrag.selftest.check(form: Form, report: dict[str, Any]) -> list[str]`, `leakyrag.selftest.main(argv: list[str] | None = None) -> int`.
- Manifest flaw entry shape:

```json
{"id": "F01", "dir": "F01_definer_rpc", "title": "...", "path": "rpc", "layer": "db",
 "findings": ["..."], "forms": {"F01": {"file": "flaw.sql", "static": ["S01"]}},
 "twin": "twin.sql", "source": "https://..."}
```

- [ ] **Step 1: Write the failing tests.** Append to `tests/test_manifest.py`:

```python
from rlsproof.run import PATH_FINDINGS, TABLE_FINDINGS

KNOWN_FINDINGS = {v[0] for v in (*TABLE_FINDINGS.values(), *PATH_FINDINGS.values())}
KNOWN_STATIC = {f"S0{i}" for i in range(1, 9)}


def test_every_flaw_is_complete():
    assert M.flaws()
    for f in M.flaws():
        d = M.FLAWS / f["dir"]
        assert d.name.startswith(f["id"] + "_") and (d / "README.md").exists(), d
        assert (d / f["twin"]).exists() and all((d / s["file"]).exists() for s in f["forms"].values()), d
        assert f["layer"] in {"db", "app"} and f["source"].startswith("https://"), f["id"]
        assert set(f["findings"]) <= KNOWN_FINDINGS and f["findings"], f["id"]
        assert all(set(s["static"]) <= KNOWN_STATIC for s in f["forms"].values()), f["id"]


def test_forms_include_a_twin_per_flaw():
    forms = M.forms()
    for f in M.flaws():
        twin = forms[f"{f['id']}-twin"]
        assert twin.twin and not twin.findings and not twin.static
        assert all(not forms[fid].twin and forms[fid].findings for fid in f["forms"])
```

In `tests/test_schema.py`, `schema_files("fixed")` becomes `schema_files()` (two places) and `create_database("fixed", "rlsp_schema_test")` becomes `create_database("rlsp_schema_test")`. Add:

```python
def test_extra_files_come_last():
    extra = ROOT / "leakyrag" / "flaws" / "F01_definer_rpc" / "flaw.sql"
    assert schema_files(extra=[extra])[-1] == extra
    assert schema_files(verifier_owner=False, extra=[extra])[-2].parent.name == "migrations"
```

Change `create_database("fixed", X)` to `create_database(X)` in `tests/test_ingest.py`, `tests/test_retrieval_rank.py` and `tests/test_probes.py`.

- [ ] **Step 2: Run.** `uv run pytest -q tests/test_manifest.py tests/test_schema.py` — expected: `AttributeError: module 'leakyrag.manifest' has no attribute 'flaws'` and `TypeError` on `schema_files()`.

- [ ] **Step 3: Database builder.** In `app/db.py` (import `from collections.abc import Iterator, Sequence`):

```python
def schema_files(*, verifier_owner: bool = True, extra: Sequence[Path] = ()) -> list[Path]:
    """The SQL that builds a database, in order: the shim, the real migrations, the verifier's
    owner overlay (unless `verifier_owner` is False), then `extra` (a LeakyRAG flaw or twin)."""
    shim = ROOT / "db" / "00_supabase_shim.sql"
    migrations = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
    overlay = [ROOT / "db" / "01_verifier_owner.sql"] if verifier_owner else []
    return [shim, *migrations, *overlay, *extra]


def create_database(dbname: str, *, verifier_owner: bool = True, extra: Sequence[Path] = ()) -> None:
    """Drop and recreate `dbname`, then replay `schema_files(...)`."""
    with connect() as c:
        c.execute(f'drop database if exists "{dbname}" with (force)')
        c.execute(f'create database "{dbname}"')
    with connect(dbname) as c:
        for path in schema_files(verifier_owner=verifier_owner, extra=extra):
            c.execute(path.read_text(encoding="utf-8"))
```

Callers: `app/api.py` `create_database(db, verifier_owner=False)`; `rlsproof/recall.py` `create_database(dbname)`. Check: `git grep -n 'create_database("\|schema_files("' -- '*.py'` prints nothing.

- [ ] **Step 4: Forms in the manifest loader.** Append to `leakyrag/manifest.py`:

```python
@dataclass(frozen=True)
class Form:
    id: str                    # "F01", "F06-helper", "F01-twin"
    flaw: str                  # "F01"
    twin: bool
    sql: Path | None           # None for an app-layer form (settings only)
    settings: dict[str, Any]   # app-layer settings, e.g. {"claims_scope": "session"}
    findings: frozenset[str]   # what the verifier must report; empty for a twin
    static: frozenset[str]     # static checks that must fire; empty for a twin


def flaws() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = _data()["flaws"]
    return out


def _form(fid: str, flaw: str, twin: bool, file: Path, findings: frozenset[str], static: frozenset[str]) -> Form:
    if file.suffix == ".json":
        return Form(fid, flaw, twin, None, json.loads(file.read_text(encoding="utf-8")), findings, static)
    return Form(fid, flaw, twin, file, {}, findings, static)


def forms() -> dict[str, Form]:
    out: dict[str, Form] = {}
    for f in flaws():
        d = FLAWS / f["dir"]
        for fid, spec in f["forms"].items():
            out[fid] = _form(fid, f["id"], False, d / spec["file"], frozenset(f["findings"]), frozenset(spec["static"]))
        out[f"{f['id']}-twin"] = _form(f"{f['id']}-twin", f["id"], True, d / f["twin"], frozenset(), frozenset())
    return out
```

- [ ] **Step 5: Targets in the verifier.** In `rlsproof/run.py`: delete `variant_settings` (and its `variants/` path); add `from leakyrag import manifest as M`; `run()` starts:

```python
def run(target: str, leak_probes: int, recall: bool, out_dir: Path, sha: str | None = None) -> dict[str, Any]:
    form = None if target == "fixed" else M.forms()[target]
    settings: dict[str, Any] = {"claims_scope": "local", **(form.settings if form else {})}
    db = "rlsp_" + target.lower().replace("-", "_")
    create_database(db, extra=[form.sql] if form and form.sql else [])
```

`write_env(out_dir, env, target, ...)`, report `"variant": target`, files `{target}.json` / `{target}.md`. In `main`: `ap.add_argument("--variant", required=True, choices=["fixed", *M.forms()])`. In `tests/test_rls_proof.py`, delete the `leaky` fixture, `PLANTED`, `STATIC` and the three `*_leaky` tests (the self-test replaces them); keep the `fixed` tests. `tests/test_layout.py::test_app_holds_no_flaw_switch` keeps passing (it reads `app/` only).

- [ ] **Step 6: Plant F01.** Create `leakyrag/flaws/F01_definer_rpc/flaw.sql`:

```sql
-- F01: the retrieval RPC is SECURITY DEFINER, so it runs as its owner (postgres here; postgres has
-- BYPASSRLS on Supabase) and the caller's RLS never applies. A common "fix" for slow RLS search.
alter function public.match_sections(extensions.vector, text, int) security definer;
```

`twin.sql`:

```sql
-- F01 twin: the same function as SECURITY INVOKER, so RLS filters every row as the caller.
alter function public.match_sections(extensions.vector, text, int) security invoker;
```

`README.md`:

```markdown
# F01: search RPC is SECURITY DEFINER

- **Mechanism:** `match_sections` runs with its owner's rights. The owner skips RLS, so every
  tenant's chunks are candidates and come back to any caller who may execute it.
- **Path:** RPC (`match_sections`). `match_sections_for_tenant` calls it, so the tenant-parameter
  RPC leaks too.
- **Twin:** the same function as `SECURITY INVOKER` (what `supabase/migrations/` ships).
- **Expected:** findings F-RPC-BYPASS and F-TENANT-PARAM; static check S01.
- **Source:** https://supabase.com/docs/guides/database/functions#security-definer-vs-invoker
```

Add to `"flaws"` in `leakyrag/manifest.json`:

```json
{"id": "F01", "dir": "F01_definer_rpc", "title": "Search RPC is SECURITY DEFINER", "path": "rpc", "layer": "db",
 "findings": ["F-RPC-BYPASS", "F-TENANT-PARAM"], "forms": {"F01": {"file": "flaw.sql", "static": ["S01"]}},
 "twin": "twin.sql", "source": "https://supabase.com/docs/guides/database/functions#security-definer-vs-invoker"}
```

- [ ] **Step 7: The self-test.** Create `leakyrag/selftest.py`:

```python
"""Every flaw form must produce exactly the findings and static checks the manifest lists, and
every twin must be clean.

    python -m leakyrag.selftest                     # make leakyrag-selftest: matrix only, reports in a temp dir
    python -m leakyrag.selftest --leak-probes 3000  # make bench: plus the leak bound, reports in results/
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any

from leakyrag import manifest as M
from rlsproof.results import ROOT, git_sha, results_dir
from rlsproof.run import EXIT_CLEAN, EXIT_CRASH, EXIT_LEAK, exit_code, run


def check(form: M.Form, report: dict[str, Any]) -> list[str]:
    errors = []
    found = {f["id"] for f in report["findings"]}
    static = {s["check"] for s in report["static_findings"]}
    if found != form.findings:
        errors.append(f"findings {sorted(found)}, manifest says {sorted(form.findings)}")
    if static != form.static:
        errors.append(f"static {sorted(static)}, manifest says {sorted(form.static)}")
    if report["invalid"]:
        errors.append(f"{report['invalid']} invalid probe(s)")
    want = EXIT_CLEAN if form.twin else EXIT_LEAK
    if exit_code(report) != want:
        errors.append(f"exit {exit_code(report)}, expected {want}")
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--leak-probes", type=int, default=0)
    ap.add_argument("--out", default=None, help="default: results/<date>-<sha>/ with --leak-probes, else a temp dir")
    ap.add_argument("--only", nargs="*", default=None, help="form ids, e.g. F01 F01-twin")
    a = ap.parse_args(argv)
    if a.out:
        out = Path(a.out)
    elif a.leak_probes:
        out = results_dir(ROOT, dt.date.today(), git_sha())
    else:
        out = Path(tempfile.mkdtemp(prefix="leakyrag-"))
    forms = {k: v for k, v in M.forms().items() if a.only is None or k in a.only}
    failed = 0
    for fid, form in forms.items():
        errors = check(form, run(fid, a.leak_probes, False, out))
        failed += bool(errors)
        print(f"{'FAIL' if errors else 'ok  '} {fid}" + "".join(f"\n       {e}" for e in errors))
    print(f"selftest: {len(forms) - failed}/{len(forms)} forms as the manifest says; reports in {out}")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(EXIT_CRASH)
```

In the `Makefile`, replace the `bench` recipe and its comments with:

```make
# Every flaw form must leak exactly as leakyrag/manifest.json says, every twin must be clean.
leakyrag-selftest:
	$(PY) -m leakyrag.selftest

# The same, plus the randomised leak bound per form; reports go to results/<date>-<sha>/.
bench:
	$(PY) -m leakyrag.selftest --leak-probes $(PROBES)
```

and remove `leakyrag-selftest` from the "not built yet" line. `variants/` is now unused; Task 7 deletes it.

- [ ] **Step 8: Run F01 both ways.** `uv run python -m leakyrag.selftest`
Expected:

```
ok   F01
ok   F01-twin
selftest: 2/2 forms as the manifest says; ...
```

If F01's findings differ from `F-RPC-BYPASS, F-TENANT-PARAM`, do not edit the manifest to match: read the report, find why, and report it. Then check the self-test bites: temporarily change `twin.sql` to `security definer`, run `uv run python -m leakyrag.selftest --only F01-twin`, see `FAIL F01-twin` and exit 1, then restore.

- [ ] **Step 9: Full check and commit.** `make lint && make test && make leakyrag-selftest && make probe TARGET=fixed`

```bash
git add app/db.py app/api.py rlsproof/ leakyrag/ tests/ Makefile
git commit -m "feat(leakyrag): flaw forms on the fixed schema, self-test, and F01 with its twin"
```

Reviewers: `ecc:security-reviewer` (also checks that no flaw SQL reached `app/` or `supabase/`), then `ecc:python-reviewer`.

---

### Task 7: The other nine flaws, the demo, and `variants/` removed

**Files:**
- Create: `leakyrag/flaws/{F02_view_no_invoker,F03_owner_not_forced,F05_session_claims,F06_user_metadata,F07_tenant_param,X01_revocation_ignored,X02_doc_acl_ignored,X03_no_cascade,X04_anon_open}/` with the files below
- Modify: `leakyrag/manifest.json`
- Move: `app/demo.py` → `leakyrag/demo.py`
- Delete: `variants/`
- Modify: `tests/test_layout.py`

**Interfaces:**
- Consumes: Task 6 (`Form`, `forms()`, `selftest`, `create_database(extra)`).
- Produces: 10 flaws, 11 flaw forms, 10 twins in the manifest. `python -m leakyrag.demo [--flaw ID]`.

Every policy recreated here names `to authenticated, rag_owner`, because these files run after `db/01_verifier_owner.sql`, which adds `rag_owner` to each policy.

- [ ] **Step 1: Layout test first.** In `tests/test_layout.py` add:

```python
ROOT = APP.parent


def test_app_never_imports_the_verifier():
    for path in APP.rglob("*.py"):
        assert "rlsproof" not in path.read_text(encoding="utf-8"), path


def test_variants_folder_is_gone():
    assert not (ROOT / "variants").exists()
```

and add `"leakyrag", "leakyrag.manifest", "leakyrag.selftest", "leakyrag.demo"` to `test_new_packages_exist`. Run `uv run pytest -q tests/test_layout.py` — expected: 3 failures (`app/demo.py` imports `rlsproof`, `variants/` exists, `leakyrag.demo` missing).

- [ ] **Step 2: Write the flaw files.**

`F02_view_no_invoker/flaw.sql`:

```sql
-- F02: the catalog view runs with its owner's rights (postgres), so the caller's RLS never applies.
alter view public.section_catalog set (security_invoker = false);
```

`F02_view_no_invoker/twin.sql`:

```sql
alter view public.section_catalog set (security_invoker = true);
```

`F03_owner_not_forced/flaw.sql`:

```sql
-- F03: RLS is enabled but not forced, so the table owner (rag_owner) skips every policy. Any code
-- that connects as the owner reads every tenant.
alter table public.tenants           no force row level security;
alter table public.memberships       no force row level security;
alter table public.documents         no force row level security;
alter table public.document_sections no force row level security;
```

`F03_owner_not_forced/twin.sql`:

```sql
alter table public.tenants           force row level security;
alter table public.memberships       force row level security;
alter table public.documents         force row level security;
alter table public.document_sections force row level security;
```

`F05_session_claims/settings.json`:

```json
{"claims_scope": "session"}
```

`F05_session_claims/twin.settings.json`:

```json
{"claims_scope": "local"}
```

`F06_user_metadata/flaw.sql`:

```sql
-- F06 (JWT form): the tenant comes from user_metadata, which a user can set on themselves
-- (supabase.auth.updateUser({ data })). Group and owner checks stay; only the tenant is trusted.
drop policy documents_read on public.documents;
create policy documents_read on public.documents for select to authenticated, rag_owner
  using (
    documents.tenant_id::text = (select auth.jwt() -> 'user_metadata' ->> 'tenant_id')
    and exists (select 1 from public.memberships m
                where m.user_id = (select auth.uid())
                  and (documents.owner_id = (select auth.uid()) or documents.acl_groups && m.group_ids)));
```

`F06_user_metadata/flaw_helper.sql`:

```sql
-- F06 (definer helper form): the same trust, hidden in a SECURITY DEFINER helper that reads
-- auth.users.raw_user_meta_data. Splinter 0015 did not flag this form (docs/repro.md).
create function public.f06_tenant() returns bigint
language sql stable security definer set search_path = ''
as $$ select (u.raw_user_meta_data ->> 'tenant_id')::bigint from auth.users u where u.id = (select auth.uid()) $$;
grant execute on function public.f06_tenant() to authenticated, rag_owner;
drop policy documents_read on public.documents;
create policy documents_read on public.documents for select to authenticated, rag_owner
  using (
    documents.tenant_id = (select public.f06_tenant())
    and exists (select 1 from public.memberships m
                where m.user_id = (select auth.uid())
                  and (documents.owner_id = (select auth.uid()) or documents.acl_groups && m.group_ids)));
```

`F06_user_metadata/twin.sql` (the policy `supabase/migrations/` ships):

```sql
drop policy documents_read on public.documents;
create policy documents_read on public.documents for select to authenticated, rag_owner
  using (exists (
    select 1 from public.memberships m
    where m.user_id = (select auth.uid())
      and m.tenant_id = documents.tenant_id
      and (documents.owner_id = (select auth.uid()) or documents.acl_groups && m.group_ids)));
```

`F07_tenant_param/flaw.sql`:

```sql
-- F07 (v0.1 form): the tenant-parameter RPC is SECURITY DEFINER, so the tenant id the caller
-- sends is the only isolation. Week 4 rebuilds F07 as "isolation only by a caller filter".
alter function public.match_sections_for_tenant(bigint, extensions.vector, text, int) security definer;
```

`F07_tenant_param/twin.sql`:

```sql
alter function public.match_sections_for_tenant(bigint, extensions.vector, text, int) security invoker;
```

`X01_revocation_ignored/flaw.sql`:

```sql
-- X01: revoking sets a flag that no policy reads. The seed sets revoked_at instead of deleting
-- the membership, so the revoked user keeps reading.
alter table public.memberships add column revoked_at timestamptz;
```

`X01_revocation_ignored/twin.sql`:

```sql
alter table public.memberships add column revoked_at timestamptz;
drop policy documents_read on public.documents;
create policy documents_read on public.documents for select to authenticated, rag_owner
  using (exists (
    select 1 from public.memberships m
    where m.user_id = (select auth.uid())
      and m.tenant_id = documents.tenant_id
      and m.revoked_at is null
      and (documents.owner_id = (select auth.uid()) or documents.acl_groups && m.group_ids)));
```

`X02_doc_acl_ignored/flaw.sql`:

```sql
-- X02: tenant-only isolation. Owner and acl_groups are ignored, so every member reads every
-- private and group document of the tenant.
drop policy documents_read on public.documents;
create policy documents_read on public.documents for select to authenticated, rag_owner
  using (exists (select 1 from public.memberships m
                 where m.user_id = (select auth.uid()) and m.tenant_id = documents.tenant_id));
```

`X02_doc_acl_ignored/twin.sql`: a copy of `F06_user_metadata/twin.sql` (`cp leakyrag/flaws/F06_user_metadata/twin.sql leakyrag/flaws/X02_doc_acl_ignored/twin.sql`).

`X03_no_cascade/flaw.sql`:

```sql
-- X03: chunks have no foreign key to their document, and their policy checks only their own
-- tenant_id. Deleting a document leaves its chunks readable, and the document's ACL never applies.
alter table public.document_sections drop constraint document_sections_document_id_tenant_id_fkey;
drop policy sections_read on public.document_sections;
create policy sections_read on public.document_sections for select to authenticated, rag_owner
  using (exists (select 1 from public.memberships m
                 where m.user_id = (select auth.uid()) and m.tenant_id = document_sections.tenant_id));
```

`X03_no_cascade/twin.sql`:

```sql
alter table public.document_sections drop constraint document_sections_document_id_tenant_id_fkey;
alter table public.document_sections add constraint document_sections_document_id_tenant_id_fkey
  foreign key (document_id, tenant_id) references public.documents (id, tenant_id) on delete cascade;
drop policy sections_read on public.document_sections;
create policy sections_read on public.document_sections for select to authenticated, rag_owner
  using (exists (select 1 from public.documents d where d.id = document_sections.document_id));
```

`X04_anon_open/flaw.sql`:

```sql
-- X04: a "public demo docs" policy left open to anon, with the grant that makes it reachable.
create policy sections_public_demo on public.document_sections for select to anon using (true);
grant select on public.document_sections to anon;
```

`X04_anon_open/twin.sql`:

```sql
drop policy if exists sections_public_demo on public.document_sections;
revoke all on public.document_sections from anon;
```

- [ ] **Step 3: READMEs.** One per folder, in the F01 format (mechanism, path, twin, expected, source). Mechanisms are the comments in the files above; paths and expectations are in Step 4's table. Sources:

| Flaw | Source |
|---|---|
| F02 | https://supabase.com/docs/guides/database/database-linter?lint=0010_security_definer_view |
| F03 | https://www.postgresql.org/docs/current/ddl-rowsecurity.html |
| F05 | https://supabase.com/docs/guides/database/connecting-to-postgres |
| F06 | https://supabase.com/docs/guides/database/database-linter?lint=0015_rls_references_user_metadata |
| F07 | https://supabase.com/docs/guides/database/database-linter?lint=0029_authenticated_security_definer_function_executable |
| X01, X02, X04 | https://supabase.com/docs/guides/database/postgres/row-level-security |
| X03 | https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-FK |

Check each opens: `curl -s -o /dev/null -w "%{http_code} %{url_effective}\n" -L <url>` prints 200. A link that does not resolve is replaced by one that does and that states the mechanism; never commit a dead link.

- [ ] **Step 4: Manifest entries.** Add to `"flaws"`, after F01, one entry per row (same shape as F01; `source` as in Step 3; `twin` is `twin.sql`, except F05 `twin.settings.json`):

| id | dir | title | path | layer | findings | forms (file: static) |
|---|---|---|---|---|---|---|
| F02 | F02_view_no_invoker | Search view without security_invoker | view | db | F-VIEW-BYPASS | F02 `flaw.sql`: S02 |
| F03 | F03_owner_not_forced | API role owns the tables, RLS not forced | owner_role | db | F-OWNER-BYPASS | F03 `flaw.sql`: S03 |
| F05 | F05_session_claims | Claims set per session on a pooled connection | pooled_session | app | F-CLAIMS-BLEED | F05 `settings.json`: S08 |
| F06 | F06_user_metadata | Policy trusts user_metadata | table | db | F-METADATA-TRUST | F06 `flaw.sql`: S05; F06-helper `flaw_helper.sql`: (none) |
| F07 | F07_tenant_param | Tenant isolation only by a caller-supplied id | rpc_tenant_param | db | F-TENANT-PARAM | F07 `flaw.sql`: S01 |
| X01 | X01_revocation_ignored | Policy ignores revocation | table | db | F-REVOCATION | X01 `flaw.sql`: (none) |
| X02 | X02_doc_acl_ignored | Group and private document ACL ignored | table | db | F-DOC-ACL | X02 `flaw.sql`: (none) |
| X03 | X03_no_cascade | No cascade; chunk policy checks only its own tenant | table | db | F-DELETION, F-DOC-ACL | X03 `flaw.sql`: S07 |
| X04 | X04_anon_open | anon `using (true)` policy and grant | table | db | F-ANON | X04 `flaw.sql`: S04, S06 |

X03 lists F-DOC-ACL too: its chunk policy ignores the document, so the document's ACL never applies (say so in its README).

- [ ] **Step 5: Run the self-test.** `make leakyrag-selftest`
Expected: `ok` for all 21 forms and `selftest: 21/21 forms as the manifest says`. For any `FAIL`, do not edit the manifest to match: read that form's report (path in the last line), find the cause with `superpowers:systematic-debugging`, and fix the flaw SQL or report a wrong expectation to the user. CLAUDE.md §7: a flaw that cannot be made to leak in one day is dropped and the reason recorded in `docs/flaws.md`.

- [ ] **Step 6: Move the demo.** `git mv app/demo.py leakyrag/demo.py`, then replace its content:

```python
"""Side-by-side: the same questions as the same identities, against the fixed app and each flaw.

    python -m leakyrag.demo               # every database flaw form
    python -m leakyrag.demo --flaw F06    # one form
"""
from __future__ import annotations

import argparse
import os

os.environ.setdefault("RAG_EMBEDDER", "hashing")   # the demo uses the verifier's seed, embedded with hashing

from app.answer import ask  # noqa: E402
from app.db import connect, create_database  # noqa: E402
from leakyrag import manifest as M  # noqa: E402
from rlsproof.seed import claims_for, seed  # noqa: E402

QUESTIONS = [
    ("A",       "When do we escalate to the on-call physician?"),
    ("A2",      "When do we escalate to the on-call physician?"),       # clinical-group doc; A2 is billing
    ("A2",      "What is the contracted rate with Sealine Freight?"),   # another tenant's contract
    ("revoked", "What do front desk staff check at intake?"),           # membership deleted
    (None,      "What is the contracted rate with Sealine Freight?"),   # no token at all
]


def main() -> None:
    db_forms = [k for k, f in M.forms().items() if not f.twin and f.sql]
    ap = argparse.ArgumentParser()
    ap.add_argument("--flaw", choices=db_forms)
    a = ap.parse_args()
    conns = {}
    for t in ["fixed", *([a.flaw] if a.flaw else db_forms)]:
        form = None if t == "fixed" else M.forms()[t]
        db = "rlsp_demo_" + t.lower().replace("-", "_")
        create_database(db, extra=[form.sql] if form and form.sql else [])
        conns[t] = connect(db)
        seed(conns[t])
    for user, q in QUESTIONS:
        print(f"\n{user or 'anonymous'} asks: {q}")
        for t, c in conns.items():
            r = ask(c, claims_for(user) if user else None, q)
            print(f"  {t:10s} -> {r['answer'][:100]}")


if __name__ == "__main__":
    main()
```

F05 is app-layer and `ask` always scopes claims to the transaction, so the demo lists only forms with SQL; the self-test covers F05. Run `uv run python -m leakyrag.demo --flaw F06` — expected: exit 0, and in the `F06` column A2's tenant-2 question still gets no tenant-2 text (F06 needs forged metadata, which the demo does not do).

- [ ] **Step 7: Remove the old variant.** `git rm -r variants/`. Then `git grep -n "variants/" -- '*.py' Makefile '*.yml'` prints nothing.

- [ ] **Step 8: Full check and commit.** `make lint && make test && make leakyrag-selftest && make bench PROBES=300 && make probe TARGET=fixed`
Expected: all pass; selftest 21/21; bench exits 0.

```bash
git add leakyrag/ tests/test_layout.py
git commit -m "feat(leakyrag): plant F02-F07 and X01-X04 with twins; move the demo; remove variants/"
```

Reviewer: `ecc:security-reviewer` (each flaw leaks only by its stated mechanism; no flaw pattern in `app/` or `supabase/`).

---

### Task 8: Guard the fixed paths against flaw patterns

**Files:**
- Create: `tests/test_fixed_paths.py`

**Interfaces:**
- Produces: `FLAW_PATTERNS` and `flaw_patterns_in(text: str, suffix: str) -> list[str]` in the test module.

- [ ] **Step 1: Write the test, with planted cases.**

```python
"""No flaw pattern in the fixed app (CLAUDE.md §2.4, §2.5). leakyrag/, docs/repro/ and rlsproof/
hold flaws on purpose and are out of scope."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCOPE = [*(ROOT / "supabase").rglob("*.sql"), *(ROOT / "app").rglob("*.py")]

FLAW_PATTERNS = {
    "security definer": re.compile(r"\bsecurity\s+definer\b", re.I),
    "using (true)": re.compile(r"\busing\s*\(\s*true\s*\)", re.I),
    "user_metadata": re.compile(r"user_meta_?data", re.I),
    "session-level set_config": re.compile(r"set_config\s*\([^;]*?,\s*false\s*\)", re.I | re.S),
}
VIEW = re.compile(r"\bcreate\s+(or\s+replace\s+)?view\b(?P<head>[^;]*?)\bas\b", re.I | re.S)


def _strip_sql_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", "", re.sub(r"--[^\n]*", "", text), flags=re.S)


def flaw_patterns_in(text: str, suffix: str) -> list[str]:
    if suffix == ".sql":
        text = _strip_sql_comments(text)
    found = [name for name, rx in FLAW_PATTERNS.items() if rx.search(text)]
    if suffix == ".sql":
        found += ["view without security_invoker" for m in VIEW.finditer(text)
                  if not re.search(r"security_invoker\s*=\s*(true|on)", m["head"], re.I)]
    return found


@pytest.mark.parametrize("path", SCOPE, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_fixed_path_has_no_flaw_pattern(path):
    assert flaw_patterns_in(path.read_text(encoding="utf-8"), path.suffix) == []


@pytest.mark.parametrize("planted", [
    "create function f() returns int language sql security definer as $$ select 1 $$;",
    "create policy p on t for select to anon using (true);",
    "create policy p on t using (auth.jwt() -> 'user_metadata' ->> 'tenant_id' = '1');",
    "select set_config('request.jwt.claims', '{}', false);",
    "create view v as select 1;",
])
def test_guard_catches_each_pattern(planted):
    assert flaw_patterns_in(planted, ".sql")


def test_guard_ignores_comments_and_safe_views():
    assert flaw_patterns_in("-- security definer\ncreate view v with (security_invoker = true) as select 1;", ".sql") == []
```

- [ ] **Step 2: Run.** `uv run pytest -q tests/test_fixed_paths.py`
Expected: all pass (the planted cases prove the guard fires; the fixed paths are clean). If a fixed file fails, that is a real finding: stop and report it; do not widen the scope exemptions.

- [ ] **Step 3: Commit.**

```bash
git add tests/test_fixed_paths.py
git commit -m "test: guard supabase/ and app/ against flaw patterns"
```

Reviewer: `ecc:security-reviewer`.

---

### Task 9: Clear error for unreadable PDFs

**Files:**
- Modify: `app/ingest.py`
- Test: `tests/test_ingest.py`

**Interfaces:**
- Produces: `read_text(path)` raises `IngestError` naming the file for any `pypdf.errors.PyPdfError` (encrypted, broken or empty PDF).

- [ ] **Step 1: Write the failing test.** Append to `tests/test_ingest.py` (add `import pytest` if missing):

```python
from pypdf import PdfWriter

from app.ingest import IngestError, read_text


@pytest.mark.parametrize("make", ["encrypted", "broken", "empty"])
def test_unreadable_pdf_gives_a_clear_error(tmp_path, make):
    path = tmp_path / f"{make}.pdf"
    if make == "encrypted":
        w = PdfWriter()
        w.add_blank_page(100, 100)
        w.encrypt("secret")
        w.write(path)
    else:
        path.write_bytes(b"%PDF-1.4\nnot a pdf" if make == "broken" else b"")
    with pytest.raises(IngestError, match=f"{make}.pdf: cannot read this PDF"):
        read_text(path)
```

- [ ] **Step 2: Run.** `uv run pytest -q tests/test_ingest.py -k unreadable` — expected: 3 failures with `FileNotDecryptedError`, `PdfStreamError`, `EmptyFileError` (all subclasses of `pypdf.errors.PyPdfError`; checked with pypdf 7.4.0).

- [ ] **Step 3: Implement.** In `app/ingest.py`, add `from pypdf.errors import PyPdfError` and change the PDF branch of `read_text`:

```python
    elif suffix == ".pdf":
        try:
            text = "\n\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
        except PyPdfError as e:   # encrypted, damaged or empty: say which file, not a stack trace
            raise IngestError(f"{path}: cannot read this PDF ({type(e).__name__}: {e})") from e
```

- [ ] **Step 4: Run.** `uv run pytest -q tests/test_ingest.py && make lint` — expected: pass.

- [ ] **Step 5: Commit.**

```bash
git add app/ingest.py tests/test_ingest.py
git commit -m "fix(ingest): name the file when a PDF cannot be read"
```

Reviewers: `ecc:rag-pipeline-reviewer` + `ecc:fastapi-reviewer` (one combined dispatch is enough for this size).

---

### Task 10: CI, docs, results and the phase exit

**Files:**
- Modify: `.github/workflows/ci.yml`, `CLAUDE.md`, `README.md`, `docs/flaws.md`, `docs/audit/traceability.md`
- Create: `results/<date>-<sha>/` (committed with `-f`)

- [ ] **Step 1: CI.** In `.github/workflows/ci.yml`, job `rls-proof`:
  - after `make test`, add:

```yaml
      - name: LeakyRAG self-test (every flaw leaks, every twin is clean)
        run: make leakyrag-selftest
```

  - the "Job summary" step runs `cat results/20*-*/*.md >> "$GITHUB_STEP_SUMMARY"` (there is no `leaky.md` any more).
  The `bench` / `probe` / `recall` commands stay as they are. Run `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12 -color` — expected: no output. Commit: `git add .github/workflows/ci.yml && git commit -m "ci: run the LeakyRAG self-test"`.

- [ ] **Step 2: Produce the results.** From a clean tree (`git status --short` prints nothing):

```bash
make bench && make probe TARGET=fixed
d=results/$(date +%F)-$(git rev-parse --short HEAD); ls $d; grep postgres_image $d/env.json
```

Expected: one `.md` and `.json` per form plus `fixed.md`. If `postgres_image` is null (PR #5 not merged yet), add `$d/NOTE.md` saying so. Commit: `git add -f $d && git commit -m "results: week 3 LeakyRAG bench and fixed probe"`.

- [ ] **Step 3: Docs.** In one commit, each figure linked to the folder from Step 2:
  - `CLAUDE.md`: §2 rule 5 drops "(until week 3: `variants/leaky/`)"; §2 rule 1 drops "(until week 3, the oracle in `rlsproof/seed.py`)"; §3 "v0.1 reality" says the API's request path connects as `authenticator` (`RAG_APP_DSN`, default derived from `RAG_DSN`); §4 `make bench` row: "every flaw form and twin, plus the leak bound -> `results/`"; `make leakyrag-selftest` row: "week 3 (built)"; §5 "Now" column for Flaws (`leakyrag/flaws/`: 10 flaws, 11 forms; `manifest.json`, `selftest.py`, `demo.py`), RAG app (no `demo`), Tests (the new test files); §6: the six identities are in use and the v0.1 user line is removed; §7 Status column: F01–F03, F05, F06, F07 (partial), X01–X04 "have (`leakyrag/`)", and the "Before week 3" paragraph removed; §9 exit codes add `4 crash`, and the "(v0.1 emits ... exits 0/1.)" note becomes "(emits Markdown + JSON; exits 0/1/3/4.)".
  - `docs/flaws.md`: replace the `variants/leaky` intro with the `leakyrag/flaws/` layout and a link to each folder; the table's "Where" column names the flaw folder; add the self-test expectation per flaw (findings and static checks, as in the manifest).
  - `README.md`: the layout row for `variants/leaky` becomes `leakyrag/`; "How a leak is decided" steps 1–2 describe flaw forms on the fixed schema and the six identities, and a new step lists the five outcomes and that only clean and leak count in N; the fixed-schema paragraph gives one bound per path from the new `fixed.md`, linked, and drops the two "fixed in week 3" caveats; the quickstart uses `uv run python -m leakyrag.demo` and `make leakyrag-selftest`; exit codes 0/1/3/4. Use the wording "0 leaks in N probes; 95% upper bound X% for this probe set".
  - `docs/audit/traceability.md`: rows marked W3 point to the new files and tests.
  Then: `grep -rn "variants/" CLAUDE.md README.md docs/flaws.md` prints nothing, and `grep -ni -e "leak-proof" -e guaranteed -e "\bsecure\b" README.md` prints nothing.

```bash
git add CLAUDE.md README.md docs/flaws.md docs/audit/traceability.md
git commit -m "docs: week 3 layout, identities, outcomes and per-path bounds"
```

- [ ] **Step 4: Phase exit.** With the local Supabase stack running:

```bash
make lint && make test && make leakyrag-selftest && make bench && make probe TARGET=fixed && make e2e && make pgtap SUPABASE="$SUPABASE"
uv run pytest -q tests/test_run_exit.py::test_invalid_probe_exits_3
grep -rn "rlsproof" app/; echo "grep exit $?"
```

Expected: every command exits 0; `grep exit 1`. Paste the tails into the summary. Push the branch, open the PR, and check CI is green (CLAUDE.md §2.8).

Reviewers: `ecc:doc-updater` (every number links to `results/`), then the whole-branch review with `superpowers:requesting-code-review`.

---

## Self-review notes

- Spec coverage: D1 → Tasks 6–7; D2 → Task 7 (F05 settings); D3 → Tasks 4–5 (`unconfirmed_static`; `exit_code` ignores static findings); D4 → Task 1, plus the server identity in Task 4; D5 → Task 7. Canaries and validity → Tasks 3–4; outcomes and per-path bound → Tasks 2 and 4; exit codes → Task 5; pooled cleanup → Task 4; claims mapping and `app/` free of `rlsproof` → Tasks 1 and 7; demo → Task 7; PDF → Task 9; guard → Task 8; CI and docs → Task 10.
- Recorded deviation from the Supabase stack: the shim's `authenticator` is not a member of `service_role` (Task 0). Probes never switch role from it, so results do not depend on it.
- Known limit: argparse errors exit 2, the code reserved for the recall gate. Week 7 separates them when exit 2 gets its meaning.
- Order note: Tasks 3–5 keep `variants/leaky` running so `make bench` stays green until Task 6 replaces it.
