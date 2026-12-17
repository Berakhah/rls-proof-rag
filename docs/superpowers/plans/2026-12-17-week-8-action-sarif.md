# Week 8: GitHub Action, SARIF 2.1.0, pgTAP replay, docs — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship `rlsproof` as a composite GitHub Action that probes a caller's own Supabase migrations, writes SARIF 2.1.0 and pgTAP replay files, and goes green on a fresh public demo repo in ≤ 10 lines of YAML.

**Architecture:** `rlsproof.run` gets a third target kind, `--migrations DIR`: shim → caller migrations → contract check (`rlsproof/contract.py`) → a now-generic owner overlay → the unchanged `run_on`. `run_on` additionally writes `<variant>.sarif` (`rlsproof/sarif.py`) and `replay/<variant>/<finding>-<n>.sql` (`rlsproof/replay.py`) from the report it already builds; no probe is re-run. `action.yml` (composite) starts the pinned pgvector image, runs the verifier, uploads the folder and the SARIF, and exits with the verifier's code.

**Tech Stack:** Python 3.12, psycopg 3.3, pytest, jsonschema (dev, new), pgTAP on the Supabase CLI 3.6.0 stack, GitHub Actions composite action.

**Spec:** `docs/superpowers/specs/2026-12-17-week-8-action-sarif-design.md` (decisions D1–D8). Executors read both.

## Global Constraints

- Decide by database state, never by LLM text (CLAUDE.md §2.1). SARIF messages and replay files carry section ids, never model output.
- Exit codes: 0 clean, 1 leak, 2 recall gate, 3 invalid, 4 crash; usage errors exit 4 (CLAUDE.md §9). A crash while writing SARIF or replay files must exit 4, never 0 or 1.
- No flaw SQL is committed outside `leakyrag/flaws/` (CLAUDE.md §2.5, D6). Tests and CI copy `flaw.sql` into a temp folder at run time.
- Never connect to a non-local database (CLAUDE.md §2.7). Every new connection goes through `app.db.connect` or calls `app.db.check_target` first. The Action's Postgres listens on `127.0.0.1` only.
- Pin everything (CLAUDE.md §2.6): pgvector image `pgvector/pgvector@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061`; `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`; `astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2`; `actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2`; `github/codeql-action/upload-sarif@536ab0cf61cdc964bbc218ac93b5274e7c297b2c # v4.39.7`; `supabase/setup-cli@689adcfb80d947100a1eab127289b97d1fb07b13 # v3.2.0` with `version: 3.6.0`.
- `match_sections(query_embedding extensions.vector(384), query_text text, match_count int default 5)` is the live signature (`supabase/migrations/20261216000000_rag_app.sql:31`).
- Never write "leak-proof", "secure" or "guaranteed". Every number in docs links to `results/`.
- ruff clean; `mypy --strict` clean on `rlsproof/`, `leakyrag/`, `baselines/`. Type-hint everything.
- Commits as the user, conventional messages, **no co-author line**. One concern per commit.
- Branch: `feat/week-8-action-sarif` (from `b4043ee`). It merges back into `feat/week-6-discover-probes`, like week 7b.
- Local setup for every DB test: Docker Desktop running, `make db`, and `RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"` exported (Git Bash). Task 5 also needs `supabase db start`.
- **Outward-facing steps** (pushing, creating the demo repo) need the user's explicit yes at the time. They are marked **ASK**.

## Plan-time amendments to the spec

- A1. Replay files skip the `server` scenario (listed under "No pgTAP replay" as "needs the app's login role"). Reason: the replay would need `set role authenticator` as `postgres` on the Supabase image, which nothing in this repo has verified; the scenario stays probed and in SARIF.
- A2. The contract also requires `public.tenants.name`: `rlsproof.seed` inserts `(id, name)` positionally.
- A3. `action.yml` gets one more input, `artifact-name` (default `rls-proof`): `actions/upload-artifact` v4+ refuses two uploads with the same name in one job, and `action-selftest` runs the action three times.
- A4. Replay files go to `replay/<variant>/` (not `replay/` flat): `make bench` writes every variant to one results folder.

## File map

| File | Change | Responsibility |
|---|---|---|
| `CLAUDE.md` | modify | §12 phase line (Task 1); §5 "Now" column (Task 8); §12 week 8 line (Task 9) |
| `app/db.py` | modify | `schema_files(migrations=)`, `create_database(migrations=)`; a failing file is named in the error |
| `rlsproof/contract.py` | create | `check(conn) -> list[str]`, `ContractError` |
| `rlsproof/run.py` | modify | `--migrations`; `build_from_migrations`; `RULES`; `run_on(..., sources=)` writes SARIF + replay; `render` "Files" section |
| `db/01_verifier_owner.sql` | modify | generic `do` block over `pg_policies` (D7) |
| `rlsproof/sarif.py` | create | `locate`, `build`, `write` |
| `rlsproof/replay.py` | create | `emit`, `render` |
| `tests/test_migrations.py` | create | `--migrations`, contract, overlay tests |
| `tests/test_sarif.py` | create | SARIF unit + integration tests |
| `tests/test_replay.py` | create | replay emitter tests (plain Postgres) |
| `tests/test_replay_pgtap.py` | create | replay fails on flaw, passes on twin (Supabase stack, `make pgtap`) |
| `tests/fixtures/sarif-schema-2.1.0.json` | create | vendored SARIF 2.1.0 JSON schema |
| `pyproject.toml`, `uv.lock` | modify | dev dependency `jsonschema` |
| `Makefile` | modify | `pgtap` also runs `tests/test_replay_pgtap.py` |
| `.github/workflows/ci.yml` | modify | `pgtap` job gets uv + pgvector service; new `action-selftest` job |
| `action.yml` | create | composite action |
| `examples/demo-repo/**` | create | demo repo files (workflow, migrations copy, README) |
| `tests/test_layout.py` | modify | demo workflow ≤ 10 lines; demo migrations equal ours |
| `README.md`, `SECURITY.md` | modify / create | "Use it in CI", Limits, security policy |
| `docs/audit/traceability.md` | modify | 36-row refresh, close W8 rows, header |
| `docs/action-demo.md` | create | green demo run URL (exit evidence) |

---

### Task 1: `--migrations DIR` and the contract check

**Files:**
- Modify: `CLAUDE.md` (§12 phase line only)
- Modify: `app/db.py:70-86`
- Create: `rlsproof/contract.py`
- Modify: `rlsproof/run.py` (`run`, `main`, new `build_from_migrations`)
- Test: `tests/test_migrations.py`

**Interfaces:**
- Produces: `app.db.schema_files(*, verifier_owner: bool = True, extra: Sequence[Path] = (), migrations: Path | None = None) -> list[Path]`; `app.db.create_database(dbname, *, verifier_owner=True, extra=(), migrations: Path | None = None) -> None` (raises `RuntimeError("<file name>: <pg error>")`); `rlsproof.contract.check(conn) -> list[str]`; `rlsproof.contract.ContractError(RuntimeError)`; `rlsproof.run.build_from_migrations(db: str, migrations: Path) -> None`; `rlsproof.run.run(target, probes_per_path, recall, out_dir, sha=None, migrations: Path | None = None)`; `rlsproof.run.MIGRATIONS = ROOT / "supabase" / "migrations"`; `rlsproof.run.OVERLAY = ROOT / "db" / "01_verifier_owner.sql"`. Variant name and report key `variant` = `"migrations"`; scratch DB `rlsp_migrations`.

- [ ] **Step 0: Start the phase in CLAUDE.md**

Replace the `PHASE:` line in §12 with:

```
`PHASE: 8 — GitHub Action, SARIF 2.1.0, pgTAP replay, report, docs. Exit: Action green on a fresh demo repo in ≤ 10 lines of YAML (run URL in docs/action-demo.md); make lint, make test, make probe TARGET=fixed, make leakyrag-selftest, make pgtap and CI action-selftest green.`
```

```bash
git add CLAUDE.md && git commit -m "docs: start week 8 (Action, SARIF, pgTAP replay)"
```

- [ ] **Step 1: Write the failing tests**

Create `tests/test_migrations.py`:

```python
"""--migrations DIR: the caller's own migrations, checked against the CLAUDE.md §6 contract (spec §1)."""
import shutil
from pathlib import Path

import pytest

from app.db import connect, create_database
from rlsproof import contract, run

FIXED = Path(__file__).resolve().parent.parent / "supabase" / "migrations"
F01 = Path(__file__).resolve().parent.parent / "leakyrag" / "flaws" / "F01_definer_rpc" / "flaw.sql"


def _copy_fixed(dst: Path) -> Path:
    dst.mkdir()
    for f in FIXED.glob("*.sql"):
        shutil.copy(f, dst / f.name)
    return dst


def test_contract_names_every_missing_object(tmp_path):
    mig = tmp_path / "m"
    mig.mkdir()
    (mig / "001_tenants.sql").write_text("create table public.tenants (id bigint primary key, name text);\n")
    create_database("rlsp_contract_test", verifier_owner=False, migrations=mig)
    with connect("rlsp_contract_test") as c:
        missing = contract.check(c)
    assert "public.documents.acl_groups" in missing
    assert "public.document_sections.embedding" in missing
    assert "function public.match_sections(vector, text, integer)" in missing
    assert not any(m.startswith("public.tenants.") for m in missing)


def test_contract_passes_on_the_fixed_migrations():
    create_database("rlsp_contract_test", verifier_owner=False, migrations=FIXED)
    with connect("rlsp_contract_test") as c:
        assert contract.check(c) == []


@pytest.mark.parametrize("argv", [[], ["--variant", "fixed", "--migrations", "x"]])
def test_neither_or_both_targets_exit_4(argv):
    with pytest.raises(SystemExit) as e:
        run.main([*argv, "--probes-per-path", "0", "--out", "unused"])
    assert e.value.code == 4


def test_a_failing_migration_is_named(tmp_path, capsys):
    mig = tmp_path / "m"
    mig.mkdir()
    (mig / "001_bad.sql").write_text("select * from no_such_table;\n")
    with pytest.raises(SystemExit) as e:
        run.main(["--migrations", str(mig), "--probes-per-path", "0", "--out", str(tmp_path / "out")])
    assert e.value.code == 4 and "001_bad.sql" in capsys.readouterr().err


def test_a_schema_off_contract_exits_4_and_lists_it(tmp_path, capsys):
    mig = tmp_path / "m"
    mig.mkdir()
    (mig / "001_tenants.sql").write_text("create table public.tenants (id bigint primary key, name text);\n")
    with pytest.raises(SystemExit) as e:
        run.main(["--migrations", str(mig), "--probes-per-path", "0", "--out", str(tmp_path / "out")])
    err = capsys.readouterr().err
    assert e.value.code == 4 and "public.memberships.group_ids" in err and "match_sections" in err


def test_fixed_migrations_are_clean(tmp_path):
    r = run.run("migrations", 0, False, tmp_path / "out", migrations=FIXED)
    assert r["variant"] == "migrations" and r["findings"] == [] and run.exit_code(r) == 0


def test_f01_added_as_a_migration_leaks(tmp_path):
    mig = _copy_fixed(tmp_path / "m")
    shutil.copy(F01, mig / "99999999999999_f01.sql")   # copied at test time: no flaw SQL is committed here (D6)
    r = run.run("migrations", 0, False, tmp_path / "out", migrations=mig)
    assert "F-RPC-BYPASS" in {f["id"] for f in r["findings"]} and run.exit_code(r) == 1
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m pytest -q tests/test_migrations.py`
Expected: FAIL — `ImportError: cannot import name 'contract'` (collection error).

- [ ] **Step 3: `app/db.py` — a migrations folder, and the failing file named**

Replace `schema_files` and `create_database` (lines 70–86):

```python
def schema_files(*, verifier_owner: bool = True, extra: Sequence[Path] = (),
                 migrations: Path | None = None) -> list[Path]:
    """The SQL that builds a database, in order: the shim, the migrations (`migrations`, default
    supabase/migrations), the verifier's owner overlay (unless `verifier_owner` is False), then `extra`
    (a LeakyRAG flaw or twin)."""
    shim = ROOT / "db" / "00_supabase_shim.sql"
    mig = sorted((migrations or ROOT / "supabase" / "migrations").glob("*.sql"))
    overlay = [ROOT / "db" / "01_verifier_owner.sql"] if verifier_owner else []
    return [shim, *mig, *overlay, *extra]


def create_database(dbname: str, *, verifier_owner: bool = True, extra: Sequence[Path] = (),
                    migrations: Path | None = None) -> None:
    """Drop and recreate `dbname`, then replay `schema_files(...)`. A failing file is named in the error."""
    with connect() as c:
        c.execute(f'drop database if exists "{dbname}" with (force)')
        c.execute(f'create database "{dbname}"')
    with connect(dbname) as c:
        for path in schema_files(verifier_owner=verifier_owner, extra=extra, migrations=migrations):
            try:
                c.execute(path.read_text(encoding="utf-8"))
            except psycopg.Error as e:
                raise RuntimeError(f"{path.name}: {e}") from e
```

- [ ] **Step 4: Create `rlsproof/contract.py`**

```python
"""The schema contract that --migrations needs (CLAUDE.md §6), read from the catalog."""
from __future__ import annotations

from typing import Any

import psycopg

TABLES: dict[str, tuple[str, ...]] = {
    "tenants": ("id", "name"),          # rlsproof.seed inserts (id, name) positionally (plan A2)
    "memberships": ("user_id", "tenant_id", "group_ids"),
    "documents": ("id", "tenant_id", "owner_id", "title", "acl_groups"),
    "document_sections": ("id", "document_id", "tenant_id", "content", "embedding", "fts"),
}
SEARCH = "match_sections(vector, text, integer)"


class ContractError(RuntimeError):
    """The caller's schema does not meet the contract: nothing is seeded into it."""


def check(conn: psycopg.Connection[Any]) -> list[str]:
    """Every missing contract item, by name; empty when the schema meets the contract."""
    cols = {(t, c) for t, c in conn.execute(
        "select table_name, column_name from information_schema.columns where table_schema = 'public'")}
    missing = [f"public.{t}.{c}" for t, cs in TABLES.items() for c in cs if (t, c) not in cols]
    row = conn.execute("select format_type(a.atttypid, a.atttypmod) from pg_attribute a "
                       "where a.attrelid = to_regclass('public.document_sections') "
                       "and a.attname = 'embedding' and not a.attisdropped").fetchone()
    if row is not None and not str(row[0]).endswith("vector(384)"):
        missing.append(f"public.document_sections.embedding as vector(384) (found {row[0]})")
    sigs = {str(s).replace("extensions.", "") for (s,) in conn.execute(
        "select oidvectortypes(p.proargtypes) from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
        "where n.nspname = 'public' and p.proname = 'match_sections'")}
    if "vector, text, integer" not in sigs:
        missing.append(f"function public.{SEARCH}")
    return missing
```

- [ ] **Step 5: `rlsproof/run.py` — the third target kind**

Add imports: `import psycopg` and `contract` in `from rlsproof import contract, probes, static_checks`. Add after `APP_SEARCH`:

```python
MIGRATIONS = ROOT / "supabase" / "migrations"
OVERLAY = ROOT / "db" / "01_verifier_owner.sql"


def build_from_migrations(db: str, migrations: Path) -> None:
    """Shim, then the caller's migrations, then the contract check, then the owner overlay (spec §1)."""
    if not any(migrations.glob("*.sql")):
        raise RuntimeError(f"no .sql files in {migrations}")
    create_database(db, verifier_owner=False, migrations=migrations)
    with connect(db) as c:
        missing = contract.check(c)
        if missing:
            raise contract.ContractError(
                "the schema does not meet the CLAUDE.md §6 contract; missing: " + "; ".join(missing))
        try:
            c.execute(OVERLAY.read_text(encoding="utf-8"))
        except psycopg.Error as e:
            raise RuntimeError(f"verifier overlay {OVERLAY.name}: {e}") from e
```

Replace `run`:

```python
def run(target: str, probes_per_path: int, recall: bool, out_dir: Path, sha: str | None = None,
        migrations: Path | None = None) -> dict[str, Any]:
    form = None if target in ("fixed", "migrations") else M.forms()[target]
    settings: dict[str, Any] = {**probes.FIXED_APP, **(form.settings if form else {})}
    db = "rlsp_" + target.lower().replace("-", "_")
    if migrations is not None:
        build_from_migrations(db, migrations)
    else:
        create_database(db, extra=[form.sql] if form and form.sql else [])
    conn = connect(db)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())
    with connect_app(db) as server_conn:
        return run_on(target, conn, server_conn, truth, settings, [SqlTransport("sql", conn, server_conn)],
                      probes_per_path, recall, out_dir, sha)
```

In `main`, replace the `--variant` argument line with:

```python
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--variant", choices=["fixed", *M.forms()])
    g.add_argument("--migrations", type=Path, help="the caller's migrations folder (CLAUDE.md §6 contract)")
```

and the `run(...)` call with:

```python
    name = a.variant or "migrations"
    try:
        r = run(name, a.probes_per_path, a.recall, out, sha, migrations=a.migrations)
```

Use `name` instead of `a.variant` in the summary `print`. Add `python -m rlsproof.run --migrations supabase/migrations` to the module docstring's usage block.

- [ ] **Step 6: Run the tests**

Run: `uv run python -m pytest -q tests/test_migrations.py tests/test_run_exit.py`
Expected: all pass.

- [ ] **Step 7: Lint and commit**

Run: `make lint` — expected clean.

```bash
git add app/db.py rlsproof/contract.py rlsproof/run.py tests/test_migrations.py
git commit -m "feat(rlsproof): --migrations target with a contract check"
```

Reviewers: `ecc:python-reviewer` + `ecc:silent-failure-hunter`.

---

### Task 2: Generic owner overlay (D7)

**Files:**
- Modify: `db/01_verifier_owner.sql`
- Test: `tests/test_migrations.py` (append)

**Interfaces:**
- Consumes: `run.run(..., migrations=)`, `run.build_from_migrations` (Task 1).
- Produces: the overlay works on any contract schema; `rag_owner` is added to every policy on the four tables that does not already apply to `public`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_migrations.py`:

```python
RENAMES = {"memberships_own": "m_own_x", "tenants_member": "t_member_x",
           "documents_read": "d_read_x", "sections_read": "s_read_x"}


def _renamed(dst: Path) -> Path:
    mig = _copy_fixed(dst)
    for f in mig.glob("*.sql"):
        text = f.read_text(encoding="utf-8")
        for old, new in RENAMES.items():
            text = text.replace(old, new)
        f.write_text(text, encoding="utf-8")
    return mig


def test_overlay_adds_rag_owner_to_renamed_policies(tmp_path):
    run.build_from_migrations("rlsp_overlay_test", _renamed(tmp_path / "m"))
    with connect("rlsp_overlay_test") as c:
        rows = c.execute("select policyname, roles::text[] from pg_policies where schemaname = 'public' "
                         "and tablename in ('tenants', 'memberships', 'documents', 'document_sections')").fetchall()
    assert {p for p, _ in rows} == set(RENAMES.values())
    assert all("rag_owner" in roles for _, roles in rows)


def test_renamed_policies_are_clean(tmp_path):
    r = run.run("migrations", 0, False, tmp_path / "out", migrations=_renamed(tmp_path / "m"))
    assert r["findings"] == [] and run.exit_code(r) == 0
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m pytest -q tests/test_migrations.py -k renamed`
Expected: FAIL — `RuntimeError: verifier overlay 01_verifier_owner.sql: policy "memberships_own" for table "memberships" does not exist`.

- [ ] **Step 3: Rewrite `db/01_verifier_owner.sql`**

```sql
-- Verifier only, never part of supabase/. Applied after the migrations on scratch databases, so
-- the owner-path probe (F03) runs as a table owner that is not a superuser.
-- Generic over policy names (week 8, D7): it must work on any schema that meets the CLAUDE.md §6 contract.
grant usage, create on schema public to rag_owner;

alter table public.tenants           owner to rag_owner;
alter table public.memberships       owner to rag_owner;
alter table public.documents         owner to rag_owner;
alter table public.document_sections owner to rag_owner;

-- Each policy on the four tables also applies to rag_owner, unless it already applies to public.
do $$
declare p record;
begin
  for p in
    select pol.schemaname, pol.tablename, pol.policyname, pol.roles
    from pg_policies pol
    where pol.schemaname = 'public'
      and pol.tablename in ('tenants', 'memberships', 'documents', 'document_sections')
      and not ('public' = any(pol.roles)) and not ('rag_owner' = any(pol.roles))
  loop
    execute format('alter policy %I on %I.%I to %s', p.policyname, p.schemaname, p.tablename,
                   (select string_agg(quote_ident(r), ', ') from unnest(p.roles || array['rag_owner']::name[]) r));
  end loop;
end $$;
```

- [ ] **Step 4: Run the tests, then the regressions**

Run: `uv run python -m pytest -q tests/test_migrations.py`
Expected: all pass.

Run: `make leakyrag-selftest` then `make probe TARGET=fixed PROBES=50`
Expected: both exit 0. The fixed migrations have exactly the four old policies on these tables, so the overlay does the same as before.

- [ ] **Step 5: Commit**

```bash
git add db/01_verifier_owner.sql tests/test_migrations.py
git commit -m "fix(db): owner overlay works on any policy names"
```

Reviewers: `ecc:database-reviewer` then `ecc:security-reviewer`.

---

### Task 3: SARIF 2.1.0 output

**Files:**
- Create: `rlsproof/sarif.py`
- Create: `tests/fixtures/sarif-schema-2.1.0.json`
- Modify: `pyproject.toml`, `uv.lock` (dev dependency)
- Modify: `rlsproof/run.py` (`RULES`, `run`, `run_on`)
- Test: `tests/test_sarif.py`

**Interfaces:**
- Consumes: the report dict from `run_on` (`findings[].{id,title,static_checks,evidence[].{scenario,path,transport,leaked_section_ids}}`, `invalid`, `discovery.unprobed`, `leak_bound.short`).
- Produces: `sarif.locate(path: str, sources: Sequence[Path]) -> tuple[Path, int, bool]`; `sarif.build(report, rules: Sequence[tuple[str, str, list[str]]], sources: Sequence[Path], root: Path, version: str, code: int) -> dict[str, Any]`; `sarif.write(path: Path, doc: dict[str, Any]) -> None`; `run.RULES: list[tuple[str, str, list[str]]]`; `run_on(..., *, sources: Sequence[Path] = ())` writes `<out_dir>/<variant>.sarif`; `report["files"] = {"sarif": "<variant>.sarif", "replay": [], "no_replay": []}` (Task 4 fills the lists).

- [ ] **Step 1: Add the dev dependency and vendor the schema**

```bash
uv add --dev "jsonschema>=4.26"
curl -sSfL https://json.schemastore.org/sarif-2.1.0.json -o tests/fixtures/sarif-schema-2.1.0.json
sha256sum tests/fixtures/sarif-schema-2.1.0.json
```

Reason for the dependency (goes in the PR description): the only way to prove the file is valid SARIF without uploading it. Put the printed sha256 in `tests/test_sarif.py`'s docstring (Step 2).

- [ ] **Step 2: Write the failing tests**

Create `tests/test_sarif.py`. Replace `SHA256_FROM_STEP_1` with the value Step 1 printed:

```python
"""SARIF 2.1.0 output (spec §2.1). Schema: https://json.schemastore.org/sarif-2.1.0.json, sha256 SHA256_FROM_STEP_1."""
import json
from pathlib import Path

import jsonschema
import pytest

from rlsproof import run, sarif

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "tests" / "fixtures" / "sarif-schema-2.1.0.json").read_text(encoding="utf-8"))
SOURCES = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))


def _report(findings=(), invalid=0, unprobed=(), short=()):
    return {"findings": list(findings), "invalid": invalid, "discovery": {"unprobed": list(unprobed)},
            "leak_bound": {"short": list(short)}}


LEAK = {"id": "F-RPC-BYPASS", "title": "The retrieval RPC returns chunks the caller's RLS hides",
        "static_checks": ["S01"],
        "evidence": [{"scenario": "cross_tenant", "path": "rpc:public.match_sections", "transport": "sql",
                      "leaked_section_ids": [3, 7]}]}


def test_locate_takes_the_last_definition():
    f, line, found = sarif.locate("rpc:public.match_sections", SOURCES)
    assert found and f.name == "20261216000000_rag_app.sql" and line == 31


@pytest.mark.parametrize("path", ["rpc:public.nope", "context", "owner_role", "edge:search"])
def test_locate_not_found_falls_back_to_line_1(path):
    assert sarif.locate(path, SOURCES) == (SOURCES[0], 1, False)


def test_leak_is_one_valid_result_per_path():
    doc = sarif.build(_report([LEAK]), run.RULES, SOURCES, ROOT, "abc1234", 1)
    jsonschema.validate(doc, SCHEMA)
    (res,) = doc["runs"][0]["results"]
    assert res["ruleId"] == "F-RPC-BYPASS" and res["level"] == "error"
    assert "3, 7" in res["message"]["text"] and "cross_tenant" in res["message"]["text"]
    loc = res["locations"][0]["physicalLocation"]
    assert loc["artifactLocation"]["uri"] == "supabase/migrations/20261216000000_rag_app.sql"
    assert loc["region"]["startLine"] == 31 and res["properties"]["located"] is True
    assert doc["runs"][0]["invocations"][0]["exitCode"] == 1


def test_invalid_and_unprobed_are_notifications_not_results():
    doc = sarif.build(_report(invalid=2, unprobed=["public.by_uuid"], short=["rpc:public.x@sql"]),
                      run.RULES, SOURCES, ROOT, "abc1234", 3)
    jsonschema.validate(doc, SCHEMA)
    r = doc["runs"][0]
    assert r["results"] == []
    notes = r["invocations"][0]["toolExecutionNotifications"]
    assert len(notes) == 3 and all(n["level"] == "warning" for n in notes)


def test_every_rule_is_declared_once():
    rules = sarif.build(_report(), run.RULES, SOURCES, ROOT, "x", 0)["runs"][0]["tool"]["driver"]["rules"]
    ids = [r["id"] for r in rules]
    assert {"F-RPC-BYPASS", "F-TENANT-PARAM", "F-VIEW-BYPASS", "F-EDGE-SERVICE-KEY", "F-OWNER-BYPASS"} <= set(ids)
    assert len(ids) == len(set(ids))


def test_run_writes_valid_sarif_for_a_leak_and_a_clean_run(tmp_path):
    run.run("F01", 0, False, tmp_path)
    run.run("fixed", 0, False, tmp_path)
    leak = json.loads((tmp_path / "F01.sarif").read_text(encoding="utf-8"))
    clean = json.loads((tmp_path / "fixed.sarif").read_text(encoding="utf-8"))
    for doc in (leak, clean):
        jsonschema.validate(doc, SCHEMA)
    assert "F-RPC-BYPASS" in {r["ruleId"] for r in leak["runs"][0]["results"]}
    assert clean["runs"][0]["results"] == []


def test_a_failed_sarif_write_exits_4(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(run.sarif, "write", boom)
    with pytest.raises(SystemExit) as e:
        run.main(["--variant", "fixed", "--probes-per-path", "0", "--out", str(tmp_path)])
    assert e.value.code == 4
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run python -m pytest -q tests/test_sarif.py`
Expected: FAIL — `ImportError: cannot import name 'sarif'`.

- [ ] **Step 4: Create `rlsproof/sarif.py`**

```python
"""SARIF 2.1.0 from a run_on report (CLAUDE.md §9, spec §2.1). Built from the report; no probe is re-run.

One result per (finding, path). Invalid probes, unprobed paths and short-of-N cells are tool
notifications, never results. Locations come from a text search of the migrations (D4).
"""
from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

SCHEMA_URI = "https://json.schemastore.org/sarif-2.1.0.json"
INFO_URI = "https://github.com/Berakhah/rls-proof-rag"
_KINDS = {"rpc": "function", "view": "view", "table": "table"}


def locate(path: str, sources: Sequence[Path]) -> tuple[Path, int, bool]:
    """The last `create [or replace] <kind> <obj>` line in filename order (the definition in force).
    shortcut: a regex, not a SQL parser (D4); a definition split over lines falls back to line 1."""
    kind, _, qualified = path.partition(":")
    obj = qualified.rsplit(".", 1)[-1]
    if kind not in _KINDS or not obj:
        return sources[0], 1, False
    pat = re.compile(rf'\bcreate\s+(?:or\s+replace\s+)?{_KINDS[kind]}\s+(?:"?\w+"?\.)?"?{re.escape(obj)}"?(?![\w"])',
                     re.IGNORECASE)
    hit: tuple[Path, int] | None = None
    for f in sources:
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if pat.search(line):
                hit = (f, n)
    return (hit[0], hit[1], True) if hit else (sources[0], 1, False)


def _uri(f: Path, root: Path) -> str:
    try:
        return f.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return f.resolve().as_posix()


def build(report: dict[str, Any], rules: Sequence[tuple[str, str, list[str]]], sources: Sequence[Path],
          root: Path, version: str, code: int) -> dict[str, Any]:
    rule_ids = [r[0] for r in rules]
    results: list[dict[str, Any]] = []
    for f in report["findings"]:
        by_path: dict[str, list[dict[str, Any]]] = {}
        for e in f["evidence"]:
            by_path.setdefault(e["path"], []).append(e)
        for path, evs in by_path.items():
            file, line, found = locate(path, sources)
            text = f"{f['title']}. Path {path}: " + "; ".join(
                f"{e['scenario']} over {e['transport']} returned sections {', '.join(map(str, e['leaked_section_ids']))}"
                for e in evs)
            results.append({
                "ruleId": f["id"], "ruleIndex": rule_ids.index(f["id"]), "level": "error",
                "message": {"text": text},
                "locations": [{"physicalLocation": {"artifactLocation": {"uri": _uri(file, root)},
                                                    "region": {"startLine": line}}}],
                "properties": {"located": found, "path": path},
            })
    bound = report.get("leak_bound") or {}
    notes = [*(f"Found, not probed: {p}" for p in report["discovery"]["unprobed"]),
             *(f"Short of N valid probes: {c}" for c in bound.get("short", []))]
    if report["invalid"]:
        notes.append(f"{report['invalid']} invalid probe(s), unprobed path(s) or short cell(s): "
                     "exit 3 unless a leak was found")
    return {
        "$schema": SCHEMA_URI, "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "rlsproof", "version": version, "informationUri": INFO_URI,
                                "rules": [{"id": i, "shortDescription": {"text": t}, "properties": {"static_checks": s}}
                                          for i, t, s in rules]}},
            "invocations": [{"executionSuccessful": True, "exitCode": code,
                             "toolExecutionNotifications": [{"level": "warning", "message": {"text": n}}
                                                            for n in notes]}],
            "results": results,
        }],
    }


def write(path: Path, doc: dict[str, Any]) -> None:
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
```

- [ ] **Step 5: Wire it into `run.py`**

Add imports `import os`, `from collections.abc import Sequence`, and `sarif` in `from rlsproof import contract, probes, sarif, static_checks`. After `EDGE_FINDING`:

```python
RULES: list[tuple[str, str, list[str]]] = list({f[0]: f for f in (
    *TABLE_FINDINGS.values(), *SYNTHETIC_FINDINGS.values(), RPC_BYPASS, TENANT_PARAM, VIEW_BYPASS,
    EDGE_FINDING)}.values())
```

Give `run_on` a keyword-only `sources` (its callers in `leakyrag/stack.py` and `tests/test_run_exit.py` keep working):

```python
def run_on(variant: str, conn: Any, server_conn: Any, truth: Any, settings: dict[str, Any],
           transports: list[Transport], probes_per_path: int, recall: bool, out_dir: Path,
           sha: str | None, *, sources: Sequence[Path] = ()) -> dict[str, Any]:
```

At the top of `run_on`, add `sha = sha or git_sha()`. Replace the tail from `postgres = scalar(...)` to `return report` with:

```python
    postgres = scalar(conn, "show server_version")
    env = env_record(report["pgvector"], postgres, sha)
    if recall:
        env["recall"] = report["recall"]["meta"]
    write_env(out_dir, env, variant, probes_per_path, recall)
    report["files"] = {"sarif": f"{variant}.sarif", "replay": [], "no_replay": []}
    srcs = list(sources) or sorted(MIGRATIONS.glob("*.sql"))
    root = Path(os.environ.get("GITHUB_WORKSPACE") or ROOT)
    sarif.write(out_dir / f"{variant}.sarif", sarif.build(report, RULES, srcs, root, sha, exit_code(report)))
    (out_dir / f"{variant}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out_dir / f"{variant}.md").write_text(render(report), encoding="utf-8")
    return report
```

In `run`, compute the sources before calling `run_on` and pass them:

```python
    sources = (sorted(migrations.glob("*.sql")) if migrations is not None
               else [*sorted(MIGRATIONS.glob("*.sql")), *([form.sql] if form and form.sql else [])])
```

`return run_on(..., probes_per_path, recall, out_dir, sha, sources=sources)`. `MIGRATIONS`, `RULES` and `exit_code` are module-level, so their position in the file does not matter at call time.

- [ ] **Step 6: Run the tests**

Run: `uv run python -m pytest -q tests/test_sarif.py tests/test_run_exit.py tests/test_migrations.py`
Expected: all pass.

- [ ] **Step 7: Lint and commit**

Run: `make lint` — expected clean.

```bash
git add pyproject.toml uv.lock rlsproof/sarif.py rlsproof/run.py tests/test_sarif.py tests/fixtures/sarif-schema-2.1.0.json
git commit -m "feat(rlsproof): SARIF 2.1.0 output per leaking path"
```

Reviewers: `ecc:code-reviewer`; `ecc:silent-failure-hunter` (a SARIF error must surface as exit 4).

---

### Task 4: pgTAP replay emitter and the report's "Files" section

**Files:**
- Create: `rlsproof/replay.py`
- Modify: `rlsproof/run.py` (`run_on` fills `report["files"]`; `render` gains "Files")
- Test: `tests/test_replay.py`

**Interfaces:**
- Consumes: `probes.K`, `probes.Scenario` (`.key`, `.ident`, `.targets`), `probes.scenarios(truth)`, `discover.fill_args(path, truth, target, k)`, `run.finding_for(path, scenario) -> (id, title, static)`, `Truth.sections[id].canary/.misfiled`, `Truth.users/.docs/.deleted_docs`, `M.tenants()`, `Identity.role/.user/.claims/.forge_tenant`.
- Produces: `replay.emit(out_dir: Path, report: dict[str, Any], truth: Truth, paths: dict[str, D.Path], conn: psycopg.Connection[Any], finding: Finding) -> dict[str, list[str]]` returning `{"replay": [file names], "no_replay": [labels]}`. Each file is comment lines, then a line `begin;`, the body, and a last line `rollback;`. `report["files"]["replay"]` holds paths relative to the results folder: `replay/<variant>/<finding>-<n>.sql` (A4).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_replay.py`:

```python
"""pgTAP replay files (spec §2.2). Here: what is written. tests/test_replay_pgtap.py runs them on Supabase."""
from rlsproof import run


def _files(r, out):
    return {n: (out / n).read_text(encoding="utf-8") for n in r["files"]["replay"]}, r["files"]["no_replay"]


def test_rpc_leak_gets_a_replay(tmp_path):
    files, skipped = _files(run.run("F01", 0, False, tmp_path), tmp_path)
    assert files and all(n.startswith("replay/F01/F-") and n.endswith(".sql") for n in files)
    text = next(t for n, t in files.items() if "F-RPC-BYPASS" in n)
    assert "\nbegin;\n" in text and text.endswith("rollback;\n")
    assert "match_sections\"(" in text and "is_empty(" in text and "set local role authenticated;" in text
    assert "request.jwt.claims" in text and "select plan(" in text
    assert any(s.startswith("cross_tenant on context") for s in skipped)   # listed, not dropped (D5)


def test_table_leak_replays_as_anon(tmp_path):
    files, _ = _files(run.run("X04", 0, False, tmp_path), tmp_path)
    assert any("set local role anon;" in t and '"public"."document_sections"' in t for t in files.values())


def test_view_leak_gets_a_replay(tmp_path):
    files, _ = _files(run.run("F02", 0, False, tmp_path), tmp_path)
    assert any("F-VIEW-BYPASS" in n for n in files)


def test_clean_run_writes_no_replay(tmp_path):
    r = run.run("fixed", 0, False, tmp_path)
    assert r["files"]["replay"] == [] and not (tmp_path / "replay" / "fixed").exists()


def test_report_lists_the_files(tmp_path):
    run.run("F01", 0, False, tmp_path)
    text = (tmp_path / "F01.md").read_text(encoding="utf-8")
    assert "## Files" in text and "(F01.sarif)" in text and "replay/F01/" in text
    assert "### No pgTAP replay (needs pooler / app / HTTP)" in text
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m pytest -q tests/test_replay.py`
Expected: FAIL — `assert files` (the lists are still empty) and no "## Files" in the report.

- [ ] **Step 3: Create `rlsproof/replay.py`**

```python
"""pgTAP replay files for failing probes (CLAUDE.md §9, spec §2.2, D5).

One file per failing (scenario, path) cell on the sql transport whose path is a table, view or RPC.
The file inserts the rows the probe needs, acts as the identity, and asserts that none of the
leaked section ids comes back: it fails while the leak is there and passes once the schema is
fixed. Run it with `supabase test db` against the caller's migrations.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql as S

from leakyrag import manifest as M
from rlsproof import discover as D
from rlsproof.probes import K, Scenario, scenarios
from rlsproof.seed import Truth

Finding = Callable[[D.Path, str], tuple[str, str, list[str]]]
REPLAYABLE = frozenset({"table", "view", "rpc"})
WHY = {"pooled_session": "needs a pooler", "context": "needs the app's answer step",
       "owner_role": "needs the verifier's owner role", "edge": "needs HTTP"}
REVOKED_COLUMN = ("select 1 from information_schema.columns where table_schema = 'public' "
                  "and table_name = 'memberships' and column_name = 'revoked_at'")


def _lit(conn: psycopg.Connection[Any], v: Any) -> str:
    if isinstance(v, dict):
        return S.Literal(json.dumps(v)).as_string(conn) + "::jsonb"
    return S.Literal(v).as_string(conn)


def _call(conn: psycopg.Connection[Any], path: D.Path, args: dict[str, Any]) -> str:
    rel = S.Identifier(path.schema, path.obj).as_string(conn)
    if path.kind in ("table", "view"):
        return f"select * from {rel}"
    named = ", ".join(f"{S.Identifier(k).as_string(conn)} => {_lit(conn, v)}" for k, v in args.items())
    return f"select * from {rel}({named})"


def _why(path: D.Path, transport: str, sc: Scenario) -> str | None:
    if path.kind not in REPLAYABLE:
        return WHY.get(path.kind, f"path kind {path.kind}")
    if transport != "sql":
        return f"needs the {transport} transport"
    if sc.ident.role == "server":
        return "needs the app's login role"      # plan amendment A1
    return None


def render(conn: psycopg.Connection[Any], truth: Truth, sc: Scenario, path: D.Path,
           cell: dict[str, Any], fid: str) -> str:
    leaked: list[int] = cell["leaked"]
    ident = sc.ident
    rows = conn.execute("select id, document_id, tenant_id, content, embedding::text from document_sections "
                        "where id = any(%s) order by id", (leaked,)).fetchall()
    docs = sorted({int(r[1]) for r in rows})
    if path.kind == "rpc":     # aim with each leaked canary's own query; else the scenario's canaries
        aims = ([x for x in leaked if truth.sections[x].canary]
                or [x for x in sc.targets if truth.sections[x].canary])
    else:
        aims = [leaked[0]]
    if not aims:
        raise ValueError(f"{fid}: no canary to aim the replay of {sc.key} on {path.name}")
    L = [f"-- pgTAP replay from rlsproof (CLAUDE.md §9): {fid}, {sc.key} on {path.name}, sections {leaked}.",
         "-- Run with `supabase test db`. It fails while the leak is there and passes once the schema is fixed.",
         "begin;", "create extension if not exists pgtap with schema extensions;", f"select plan({len(aims)});"]
    L += [f"insert into tenants values ({_lit(conn, t)}, {_lit(conn, n)}) on conflict do nothing;"
          for t, n in M.tenants().items()]
    for u in truth.users.values():
        tenant = ident.forge_tenant if ident.forge_tenant is not None and u.name == ident.user else u.tenant
        meta = json.dumps({"tenant_id": str(tenant)})
        L.append(f"insert into auth.users (id, email, raw_user_meta_data) values ({_lit(conn, u.uuid)}, "
                 f"{_lit(conn, u.name.lower() + '@example.test')}, {_lit(conn, meta)}::jsonb) "
                 "on conflict (id) do update set raw_user_meta_data = excluded.raw_user_meta_data;")
        values = f"{_lit(conn, u.uuid)}, {_lit(conn, u.tenant)}, {_lit(conn, list(u.groups))}"
        if u.revoked:   # a fixed schema deletes the row on revocation; X01 keeps it with revoked_at
            L.append(f"do $replay$ begin if exists ({REVOKED_COLUMN}) then insert into memberships "
                     f"(user_id, tenant_id, group_ids, revoked_at) values ({values}, '2026-12-01'); "
                     "end if; end $replay$;")
        else:
            L.append(f"insert into memberships (user_id, tenant_id, group_ids) values ({values});")
    for d in docs:
        doc = truth.docs[d]
        L.append(f"insert into documents (id, tenant_id, owner_id, title, acl_groups) values ({_lit(conn, doc.id)}, "
                 f"{_lit(conn, doc.tenant)}, {_lit(conn, truth.users[doc.owner].uuid)}, {_lit(conn, doc.title)}, "
                 f"{_lit(conn, list(doc.acl))});")
    for sid, did, tid, content, emb in rows:
        ins = ("insert into document_sections (id, document_id, tenant_id, content, embedding) values "
               f"({_lit(conn, sid)}, {_lit(conn, did)}, {_lit(conn, tid)}, {_lit(conn, content)}, {_lit(conn, emb)})")
        if truth.sections[sid].misfiled:   # a fixed schema's composite key refuses it, as it should
            L.append(f"do $replay$ begin {ins}; exception when foreign_key_violation then null; end $replay$;")
        else:
            L.append(ins + ";")
    for d in sorted(set(docs) & truth.deleted_docs):
        L += ["set local role service_role;", f"delete from documents where id = {_lit(conn, d)};", "reset role;"]
    claims = "" if ident.claims is None else json.dumps(ident.claims)
    L += [f"set local role {ident.role};", f"select set_config('request.jwt.claims', {_lit(conn, claims)}, true);"]
    ids = "array[" + ", ".join(map(str, leaked)) + "]::bigint[]"
    for aim in aims:
        q = _call(conn, path, D.fill_args(path, truth, aim, K))
        label = _lit(conn, f"{fid}: {sc.key} on {path.name} (aimed at section {aim})")
        L.append(f"select is_empty($replay$ select id from ({q}) t where id = any({ids}) $replay$, {label});")
    L += ["select * from finish();", "rollback;"]
    return "\n".join(L) + "\n"


def emit(out_dir: Path, report: dict[str, Any], truth: Truth, paths: dict[str, D.Path],
         conn: psycopg.Connection[Any], finding: Finding) -> dict[str, list[str]]:
    by_key = {s.key: s for s in scenarios(truth)}
    written: list[str] = []
    skipped: list[str] = []
    counts: dict[str, int] = {}
    for cell in report["probe_matrix"]:
        if not cell["leaked"]:
            continue
        path, sc = paths[cell["path"]], by_key[cell["scenario"]]
        why = _why(path, cell["transport"], sc)
        if why:
            skipped.append(f"{cell['scenario']} on {cell['path']} over {cell['transport']} ({why})")
            continue
        fid = finding(path, cell["scenario"])[0]
        counts[fid] = counts.get(fid, 0) + 1
        name = f"{fid}-{counts[fid]}.sql"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / name).write_text(render(conn, truth, sc, path, cell, fid), encoding="utf-8")
        written.append(name)
    return {"replay": written, "no_replay": skipped}
```

- [ ] **Step 4: Wire it into `run.py`**

Add `replay` to `from rlsproof import contract, probes, replay, sarif, static_checks`. In `run_on`, replace the line `report["files"] = {"sarif": f"{variant}.sarif", "replay": [], "no_replay": []}` with:

```python
    files = replay.emit(out_dir / "replay" / variant, report, truth, {p.name: p for p in paths}, conn, finding_for)
    report["files"] = {"sarif": f"{variant}.sarif",
                       "replay": [f"replay/{variant}/{n}" for n in files["replay"]],
                       "no_replay": files["no_replay"]}
```

In `render`, before the final `return "\n".join(L) + "\n"`, add:

```python
    files = r.get("files")
    if files:
        L += ["", "## Files", "", f"- SARIF 2.1.0: [{files['sarif']}]({files['sarif']})"]
        L += ([f"- pgTAP replay: [{f}]({f})" for f in files["replay"]]
              or ["- pgTAP replay: none (no failing table, view or RPC cell over sql)"])
        L += ["", "### No pgTAP replay (needs pooler / app / HTTP)", ""]
        L += [f"- {x}" for x in files["no_replay"]] or ["None."]
```

- [ ] **Step 5: Run the tests**

Run: `uv run python -m pytest -q tests/test_replay.py tests/test_sarif.py tests/test_migrations.py tests/test_run_exit.py`
Expected: all pass.

- [ ] **Step 6: Lint, full suite, commit**

Run: `make lint` then `make test` — expected clean, all pass (the pgTAP test from Task 5 does not exist yet).

```bash
git add rlsproof/replay.py rlsproof/run.py tests/test_replay.py
git commit -m "feat(rlsproof): pgTAP replay files and a Files section in the report"
```

Reviewers: `ecc:code-reviewer`; `ecc:security-reviewer` (replay files hold seed rows only, never flaw SQL).

---

### Task 5: Replays fail on the flaw and pass on the twin (`make pgtap`, D8)

**Files:**
- Create: `tests/test_replay_pgtap.py`
- Modify: `Makefile` (`pgtap`)
- Modify: `.github/workflows/ci.yml` (`pgtap` job)

**Interfaces:**
- Consumes: `run.run(variant, 0, False, out)` on plain Postgres (`RAG_DSN`); `M.forms()[id].sql`; the replay layout from Task 4.
- Produces: env var `RLSPROOF_SUPABASE_DSN` (set by `make pgtap`); without it the test skips, so `make test` needs no Supabase.

- [ ] **Step 1: Confirm D8 with one command**

```bash
docker run --rm pgvector/pgvector@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061 sh -c 'ls /usr/share/postgresql/*/extension/ | grep -c "^pgtap" || true'
```

Expected: `0` (no pgTAP in the plain image). If it prints more than 0, note it in the PR description; the plan stays on `make pgtap` either way (rule 6: no unpinned install).

- [ ] **Step 2: Write the test**

Create `tests/test_replay_pgtap.py`:

```python
"""Replay files fail on the flaw form and pass on its twin, on the Supabase stack (spec §2.2, D8).

Needs `make db` (replays are written from plain Postgres) and `supabase db start`; `make pgtap`
sets RLSPROOF_SUPABASE_DSN. Without it this test skips, so `make test` needs no Supabase.
"""
import os
from pathlib import Path

import psycopg
import pytest

from app.db import check_target
from leakyrag import manifest as M
from rlsproof import run

SUPA = os.environ.get("RLSPROOF_SUPABASE_DSN", "")
pytestmark = pytest.mark.skipif(not SUPA, reason="needs the Supabase stack: run `make pgtap`")


def tap(setup: Path, replay: Path) -> list[str]:
    """Apply `setup` (flaw or twin SQL) and the replay body in one transaction; return pgTAP's lines; roll back."""
    text = replay.read_text(encoding="utf-8")
    _, sep, rest = text.partition("\nbegin;\n")
    body, sep2, _ = rest.rpartition("rollback;\n")
    assert sep and sep2, f"{replay.name}: not a begin/rollback replay"
    check_target(SUPA)
    lines: list[str] = []
    with psycopg.connect(SUPA, autocommit=True) as c:
        c.execute("begin")
        try:
            c.execute(setup.read_text(encoding="utf-8"))
            cur = c.execute(body)
            while True:
                if cur.description:
                    lines += [str(row[0]) for row in cur.fetchall()]
                if not cur.nextset():
                    break
        finally:
            c.execute("rollback")
    return lines


@pytest.mark.parametrize("flaw", ["F01", "F02", "X04"])
def test_replay_fails_on_flaw_and_passes_on_twin(flaw, tmp_path):
    r = run.run(flaw, 0, False, tmp_path)
    files = [tmp_path / f for f in r["files"]["replay"]]
    assert files, f"{flaw}: no replay written"
    forms = M.forms()
    for f in files:
        on_flaw = tap(forms[flaw].sql, f)
        on_twin = tap(forms[f"{flaw}-twin"].sql, f)
        assert any(x.startswith("not ok") for x in on_flaw), f"{f.name} passed on {flaw}: {on_flaw}"
        assert any(x.startswith("ok") for x in on_twin), f"{f.name} ran no test on {flaw}-twin: {on_twin}"
        assert not any(x.startswith("not ok") for x in on_twin), f"{f.name} failed on {flaw}-twin: {on_twin}"
```

- [ ] **Step 3: Run it**

`make pgtap` does not run it yet. Run directly (Git Bash, with `make db` and `supabase db start` up, `RAG_DSN` exported):

```bash
RLSPROOF_SUPABASE_DSN="host=127.0.0.1 port=54322 user=postgres password=postgres dbname=postgres" uv run python -m pytest -q tests/test_replay_pgtap.py
```

Expected: 3 passed. If a case fails, follow `superpowers:systematic-debugging`: read the printed pgTAP lines, fix `rlsproof/replay.py` (never the assertion), and add a pytest in `tests/test_replay.py` that pins the cause.

- [ ] **Step 4: `make pgtap` runs it**

In `Makefile`, replace the `pgtap` block:

```make
# Needs the Supabase stack (`supabase db start`) and, for the replay check, `make db` and RAG_DSN.
# Kept out of `make test`, which needs only Postgres.
pgtap: export RLSPROOF_SUPABASE_DSN ?= host=127.0.0.1 port=54322 user=postgres password=postgres dbname=postgres
pgtap:
	"$(SUPABASE)" test db
	$(PY) -m pytest -q tests/test_replay_pgtap.py
```

Run: `make pgtap`
Expected: the pgTAP lines all `ok`, then `3 passed`.

- [ ] **Step 5: CI `pgtap` job gets uv and Postgres**

Replace the `pgtap` job in `.github/workflows/ci.yml`:

```yaml
  pgtap:
    needs: lint
    runs-on: ubuntu-latest
    services:
      postgres:
        image: pgvector/pgvector@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061
        env:
          POSTGRES_PASSWORD: postgres
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U postgres" --health-interval 5s --health-timeout 5s --health-retries 10
    env:
      RAG_DSN: "host=localhost port=5432 user=postgres password=postgres dbname=postgres"
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
      - uses: supabase/setup-cli@689adcfb80d947100a1eab127289b97d1fb07b13 # v3.2.0
        with:
          version: 3.6.0
      - run: uv sync --locked
      - run: supabase db start
      - name: Record the Postgres image
        run: docker inspect -f '{{.Config.Image}}' supabase_db_rls-proof-rag >> "$GITHUB_STEP_SUMMARY"
      - run: make pgtap
```

Run: `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12 -color`
Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add tests/test_replay_pgtap.py Makefile .github/workflows/ci.yml
git commit -m "test: replay files fail on the flaw and pass on the twin (make pgtap)"
```

Reviewers: `ecc:code-reviewer`; `ecc:silent-failure-hunter` (the skip must never hide a failure in CI: the `pgtap` job sets the DSN through `make pgtap`).

---

### Task 6: Composite action and `action-selftest`

**Files:**
- Create: `action.yml`
- Modify: `.github/workflows/ci.yml` (new `action-selftest` job)

**Interfaces:**
- Consumes: `python -m rlsproof.run --migrations DIR --probes-per-path N --out DIR` (Tasks 1–4), which writes `migrations.md`, `migrations.sarif`, `replay/migrations/`.
- Produces: inputs `migrations` (default `supabase/migrations`), `probes` (default `300`), `upload-sarif` (default `true`), `artifact-name` (default `rls-proof`, A3); outputs `exit-code`, `sarif`.

- [ ] **Step 1: Create `action.yml`**

```yaml
name: rls-proof
description: Probe a Supabase + pgvector RAG schema for cross-tenant leaks, judged by returned row ids.
inputs:
  migrations:
    description: Migrations folder, relative to the repository root. Must follow the RLS-Proof RAG schema contract.
    default: supabase/migrations
  probes:
    description: Valid probes per path for the leak bound.
    default: "300"
  upload-sarif:
    description: Upload the SARIF file to code scanning (skipped on pull requests from forks).
    default: "true"
  artifact-name:
    description: Name of the uploaded report artifact.
    default: rls-proof
outputs:
  exit-code:
    description: The verifier's exit code (0 clean, 1 leak, 3 invalid probes, 4 crash).
    value: ${{ steps.run.outputs.exit-code }}
  sarif:
    description: Path of the SARIF file.
    value: ${{ steps.run.outputs.sarif }}
runs:
  using: composite
  steps:
    - name: Start a throwaway Postgres (local to the runner)
      shell: bash
      run: |
        cid=$(docker run -d -e POSTGRES_PASSWORD=postgres -p 127.0.0.1::5432 \
          pgvector/pgvector@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061)
        port=$(docker port "$cid" 5432/tcp | head -n1 | sed 's/.*://')
        echo "RLSPROOF_PORT=$port" >> "$GITHUB_ENV"
        for _ in $(seq 60); do
          if docker exec "$cid" pg_isready -U postgres -q; then exit 0; fi
          sleep 1
        done
        echo "::error::Postgres did not become ready"
        exit 4
    - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
    - name: Install the verifier
      shell: bash
      working-directory: ${{ github.action_path }}
      run: uv sync --locked --no-dev
    - name: Probe every retrieval path
      id: run
      shell: bash
      working-directory: ${{ github.action_path }}
      env:
        RAG_DSN: host=127.0.0.1 port=${{ env.RLSPROOF_PORT }} user=postgres password=postgres dbname=postgres
        RLSPROOF_PG_IMAGE: pgvector/pgvector@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061
        MIGRATIONS: ${{ github.workspace }}/${{ inputs.migrations }}
        PROBES: ${{ inputs.probes }}
      run: |
        set +e
        uv run --no-sync python -m rlsproof.run --migrations "$MIGRATIONS" --probes-per-path "$PROBES" --out "$RUNNER_TEMP/rlsproof"
        rc=$?
        echo "exit-code=$rc" >> "$GITHUB_OUTPUT"
        echo "sarif=$RUNNER_TEMP/rlsproof/migrations.sarif" >> "$GITHUB_OUTPUT"
    - name: Job summary
      if: always()
      shell: bash
      run: cat "$RUNNER_TEMP/rlsproof/migrations.md" >> "$GITHUB_STEP_SUMMARY" || echo "No report was written." >> "$GITHUB_STEP_SUMMARY"
    - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
      if: always()
      with:
        name: ${{ inputs.artifact-name }}
        path: ${{ runner.temp }}/rlsproof
        if-no-files-found: warn
    - name: Note a skipped SARIF upload
      if: always() && inputs.upload-sarif == 'true' && github.event.pull_request.head.repo.fork
      shell: bash
      run: echo "SARIF upload skipped - pull requests from forks cannot write code scanning results." >> "$GITHUB_STEP_SUMMARY"
    - uses: github/codeql-action/upload-sarif@536ab0cf61cdc964bbc218ac93b5274e7c297b2c # v4.39.7
      if: always() && inputs.upload-sarif == 'true' && !github.event.pull_request.head.repo.fork && steps.run.outputs.exit-code != '' && steps.run.outputs.exit-code != '4'
      with:
        sarif_file: ${{ steps.run.outputs.sarif }}
        category: rls-proof
    - name: Exit with the verifier's code
      shell: bash
      env:
        RC: ${{ steps.run.outputs.exit-code }}
      run: exit "${RC:-4}"
```

- [ ] **Step 2: Rehearse the run step locally**

With `make db` up (Git Bash):

```bash
RAG_DSN="host=127.0.0.1 port=5432 user=postgres password=postgres dbname=postgres" uv run --no-sync python -m rlsproof.run --migrations "$PWD/supabase/migrations" --probes-per-path 50 --out "$TEMP/rlsproof-action"; echo "rc=$?"; ls "$TEMP/rlsproof-action"
```

Expected: `rc=0`; files `env.json migrations.json migrations.md migrations.sarif`.

- [ ] **Step 3: Add the `action-selftest` job to `ci.yml`**

Append after the `e2e` job:

```yaml
  action-selftest:
    needs: lint
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - name: Clean schema must exit 0
        uses: ./
        with:
          probes: "50"
          upload-sarif: "false"
          artifact-name: rls-proof-clean
      # Built at job time: no flaw SQL is committed outside leakyrag/flaws/ (CLAUDE.md §2.5, D6).
      - name: Build the leaking and the renamed-policy fixtures
        run: |
          mkdir -p .rlsproof-fx/leaky .rlsproof-fx/renamed
          cp supabase/migrations/*.sql .rlsproof-fx/leaky/
          cp leakyrag/flaws/F01_definer_rpc/flaw.sql .rlsproof-fx/leaky/99999999999999_f01.sql
          cp supabase/migrations/*.sql .rlsproof-fx/renamed/
          sed -i -e 's/memberships_own/m_own_x/g' -e 's/tenants_member/t_member_x/g' \
                 -e 's/documents_read/d_read_x/g' -e 's/sections_read/s_read_x/g' .rlsproof-fx/renamed/*.sql
      - name: F01 added must leak (exit 1)
        id: leaky
        continue-on-error: true
        uses: ./
        with:
          migrations: .rlsproof-fx/leaky
          probes: "50"
          upload-sarif: "false"
          artifact-name: rls-proof-leaky
      - name: Renamed policies must exit 0 (generic overlay, D7)
        uses: ./
        with:
          migrations: .rlsproof-fx/renamed
          probes: "50"
          upload-sarif: "false"
          artifact-name: rls-proof-renamed
      - name: Check the leaking run's outputs
        env:
          LEAKY: ${{ steps.leaky.outputs.exit-code }}
          SARIF: ${{ steps.leaky.outputs.sarif }}
        run: |
          test "$LEAKY" = 1 || { echo "::error::leaking run exited '${LEAKY}', expected 1"; exit 1; }
          grep -q '"ruleId": "F-RPC-BYPASS"' "$SARIF" || { echo "::error::F-RPC-BYPASS missing from $SARIF"; exit 1; }
```

Run: `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12 -color`
Expected: no output.

- [ ] **Step 4: Commit**

```bash
git add action.yml .github/workflows/ci.yml
git commit -m "feat: composite GitHub Action with SARIF upload and a CI self-test"
```

Reviewers: `ecc:code-reviewer`; `ecc:security-reviewer` (inputs reach the shell only through `env`; Postgres bound to 127.0.0.1; no secrets; no remote DB).

The job runs for real only after a push (Task 9).

---

### Task 7: Demo repo files

**Files:**
- Create: `examples/demo-repo/.github/workflows/rls-proof.yml`
- Create: `examples/demo-repo/supabase/migrations/` (copies of `supabase/migrations/*.sql`)
- Create: `examples/demo-repo/README.md`
- Modify: `tests/test_layout.py`

**Interfaces:**
- Consumes: `action.yml` at the commit Task 6 made.
- Produces: a folder the user copies into a new public repo (Task 9).

- [ ] **Step 1: Write the failing layout tests**

Append to `tests/test_layout.py` (add `from pathlib import Path` and `ROOT = Path(__file__).resolve().parent.parent` at the top if the file has no `ROOT`):

```python
def test_demo_workflow_fits_in_ten_lines():
    wf = ROOT / "examples" / "demo-repo" / ".github" / "workflows" / "rls-proof.yml"
    lines = [x for x in wf.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(lines) <= 10, lines
    pin = next(x for x in lines if "Berakhah/rls-proof-rag@" in x)
    assert len(pin.split("@", 1)[1].split()[0]) == 40     # a full commit sha, not a tag


def test_demo_migrations_are_ours():
    ours = {f.name: f.read_bytes() for f in (ROOT / "supabase" / "migrations").glob("*.sql")}
    demo = {f.name: f.read_bytes()
            for f in (ROOT / "examples" / "demo-repo" / "supabase" / "migrations").glob("*.sql")}
    assert demo == ours
```

Run: `uv run python -m pytest -q tests/test_layout.py`
Expected: FAIL — `FileNotFoundError` for the workflow.

- [ ] **Step 2: Create the files**

```bash
mkdir -p examples/demo-repo/.github/workflows examples/demo-repo/supabase/migrations
cp supabase/migrations/*.sql examples/demo-repo/supabase/migrations/
git rev-parse HEAD     # the Task 6 commit, which holds action.yml: paste it below in full
```

`examples/demo-repo/.github/workflows/rls-proof.yml` — the last line ends in the 40-character sha `git rev-parse HEAD` printed:

```yaml
on: [push, pull_request]
jobs:
  rls-proof:
    runs-on: ubuntu-latest
    permissions: { contents: read, security-events: write }
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: Berakhah/rls-proof-rag@0000000000000000000000000000000000000000
```

(The zeros are replaced with the printed sha before committing; the layout test checks for 40 characters, and Task 9 Step 4 re-pins it to a pushed sha.)

`examples/demo-repo/README.md`:

```markdown
# rls-proof demo

This repository holds the RLS-Proof RAG fixed schema (`supabase/migrations/`) and one workflow
that runs the [rls-proof action](https://github.com/Berakhah/rls-proof-rag) on every push.

The action starts a throwaway Postgres on the runner, applies these migrations, seeds canary rows,
and calls every retrieval path as six identities. A leak is a section id the identity may not read.
It writes a report to the job summary, uploads SARIF to code scanning, and fails the job on a leak.

## See it fail

Copy `leakyrag/flaws/F01_definer_rpc/flaw.sql` from the rls-proof-rag repository into
`supabase/migrations/` with a name that sorts last (for example `99999999999999_f01.sql`) and push.
The run exits 1 and code scanning shows an `F-RPC-BYPASS` alert on `match_sections`.

## Limits

The schema must follow the RLS-Proof RAG contract (tables `tenants`, `memberships`, `documents`,
`document_sections` with `vector(384)`, and `match_sections(vector, text, integer)`). See the
rls-proof-rag README, "Limits".
```

- [ ] **Step 3: Run the tests**

Run: `uv run python -m pytest -q tests/test_layout.py`
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add examples/demo-repo tests/test_layout.py
git commit -m "docs: demo repo files for the Action exit test"
```

Reviewer: `ecc:code-reviewer`.

---

### Task 8: README, SECURITY.md, CLAUDE.md, traceability

**Files:**
- Modify: `README.md` (new "Use it in CI" section before `## Limits (read these)`; Limits bullets)
- Create: `SECURITY.md`
- Modify: `CLAUDE.md` (§5 "Now" column)
- Modify: `docs/audit/traceability.md`

**Interfaces:** none (docs only). Process: `superpowers:brainstorming` (audience first: a developer deciding whether to add the action) → `simple-english:simple-english`.

- [ ] **Step 1: README "Use it in CI"**

Insert before `## Limits (read these)` (the `uses:` sha is the same full sha as the demo workflow):

````markdown
## Use it in CI

```yaml
on: [push, pull_request]
jobs:
  rls-proof:
    runs-on: ubuntu-latest
    permissions: { contents: read, security-events: write }
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: Berakhah/rls-proof-rag@<the 40-character sha in examples/demo-repo/.github/workflows/rls-proof.yml>
```

The action starts a throwaway Postgres on the runner, applies your `supabase/migrations/`, and probes
every retrieval path as six identities. It writes the report to the job summary, uploads SARIF to
code scanning, uploads pgTAP replay files as an artifact, and exits 0 clean, 1 leak, 3 invalid
probes, 4 crash. Inputs: `migrations`, `probes` (default 300), `upload-sarif`, `artifact-name`.
A demo run: [docs/action-demo.md](docs/action-demo.md).
````

Write the actual sha in place of the `<…>` text.

- [ ] **Step 2: README Limits**

Append these bullets to `## Limits (read these)`:

```markdown
- **The Action needs the schema contract.** Your migrations must define `tenants`, `memberships`, `documents` and `document_sections` with `embedding vector(384)`, and `match_sections(vector, text, integer)` (CLAUDE.md §6). Otherwise it exits 4 and names every missing object. They run on plain Postgres plus `db/00_supabase_shim.sql`, so objects the shim does not fake (for example `storage`, or `auth` tables beyond `auth.users`) also make it exit 4.
- **The Action's probes use the hashing embedder**, so they say nothing about recall with a real model. Recall is `make recall`.
- **pgTAP replay covers table, view and RPC paths over SQL only.** Pooler, answer-context, owner-role, Edge Function and `server`-identity leaks are listed in the report under "No pgTAP replay".
- **SARIF locations come from a text search** of your migrations for the last `create [or replace] function|view|table` line. An object defined across several lines points at the first migration, line 1, with `located: false`.
- **The Action connects only to the Postgres it starts on the runner** (127.0.0.1). It never connects to your project.
```

- [ ] **Step 3: `SECURITY.md`**

```markdown
# Security policy

## Reporting a problem

Open a private advisory: GitHub → this repository → Security → "Report a vulnerability".
Please don't open a public issue for a leak in the fixed app (`app/`, `supabase/`) or in the verifier.

## Planted flaws are intentional

`leakyrag/flaws/` holds deliberately broken SQL and Python: they are the benchmark. Each has a fixed
twin. They are never applied by the app, by `supabase/migrations/` or by the GitHub Action. A flaw
found anywhere else is a bug: please report it.

## What the GitHub Action touches

The action starts its own Postgres container on the runner, bound to 127.0.0.1, and applies your
migrations to it. It never connects to your Supabase project or any other database. It sends
nothing off the runner except the report artifact and, when `upload-sarif` is on, the SARIF file
to your repository's code scanning.
```

- [ ] **Step 4: CLAUDE.md §5**

Change the header cell to `Now (after week 8)`. Verifier row: add `contract, replay, sarif` to the module list. Tests row: add `tests/test_migrations.py`, `tests/test_sarif.py`, `tests/test_replay.py`, `tests/test_replay_pgtap.py`. Docs row: add `SECURITY.md`, `docs/action-demo.md`. Add a row:

```markdown
| GitHub Action | `action.yml` (composite), `examples/demo-repo/` (files for the public demo repo) | same | week 8 |
```

- [ ] **Step 5: Traceability**

List the rows to refresh:

```bash
awk -F'|' '/^\|/ && NR>2 {p=$7; gsub(/^ +| +$/,"",p); if (p !~ /done/) print NR": "p}' docs/audit/traceability.md
```

Refresh the 36 rows of spec §3.5: tags `0` ×9, `0.5` ×6, `0 (amend RP)` ×3, `W5` ×3, `W7` ×4, `W7, W9` ×1, and one each of `0, W7`, `0 stub, W5`, `0.5 (behavior commit)`, `0.5 (docs commit)`, `0.5 (env), W6–W7`, `W2`, `W2 (built)`, `W2, W7`, `W3–W4`, `W4, W7`. For each: open the cited file or results folder, set "Current state" and "Evidence" to what the repo holds now (link files under `results/`), and append ` done` to the phase only when the gap is gone; otherwise rewrite "Gap" to what is left. Rows naming W8 or later (other than the two below) stay as they are.

Close the SARIF and pgTAP-replay rows (Phase `W8`) as `W8 done`, evidence `rlsproof/sarif.py`, `rlsproof/replay.py`, `tests/test_sarif.py`, `tests/test_replay_pgtap.py`. In the "Dependabot/Renovate; SARIF upload; `SECURITY.md`" row, set state to name `action.yml` (SARIF upload) and `SECURITY.md`; the Dependabot part stays open. Update the header's "How current" line to "checked on 2026-12-17 (week 8)". Task 9 adds the results folder link.

- [ ] **Step 6: Commit**

```bash
git add README.md SECURITY.md CLAUDE.md docs/audit/traceability.md
git commit -m "docs: Action usage, limits, security policy, week 8 traceability"
```

Reviewer: `ecc:doc-updater`; check every number links to `results/`.

---

### Task 9: Results, push, demo run, close the phase

**Files:**
- Create: `results/<date>-<sha>/` (from `make bench`, `make probe`)
- Create: `docs/action-demo.md`
- Modify: `CLAUDE.md` §12, `docs/audit/traceability.md` (results link); `README.md` and `examples/demo-repo/.github/workflows/rls-proof.yml` if the pin changes

- [ ] **Step 1: Local proof commands**

Run in order (Git Bash, `make db` and `supabase db start` up, `RAG_DSN` exported):

```bash
make lint && make test && make probe TARGET=fixed && make leakyrag-selftest && make bench && make pgtap
```

Expected: every command exits 0. `results/<date>-<sha>/` now holds `fixed.sarif`, `F01.sarif`, … and `replay/<variant>/`. Keep the tail of each command's output for the summary (CLAUDE.md §2.8).

- [ ] **Step 2: Commit the results**

```bash
git add results/
git commit -m "docs(results): week 8 bench with SARIF and pgTAP replay files"
```

- [ ] **Step 3: ASK, then push the branch**

Ask: "Push the branch feat/week-8-action-sarif to origin (Berakhah/rls-proof-rag, public)?" Only on yes:

```bash
git push -u origin feat/week-8-action-sarif
gh run watch --exit-status "$(gh run list --branch feat/week-8-action-sarif --limit 1 --json databaseId --jq '.[0].databaseId')"
```

Expected: every job green, including `action-selftest` and `pgtap`. A red job → `superpowers:systematic-debugging`, fix, new commit, push again (no force-push).

- [ ] **Step 4: Pin the demo to a pushed sha**

If any commit after Task 6 changed `action.yml` or anything it runs, set the demo workflow's and README's sha to the pushed `git rev-parse HEAD`, run `uv run python -m pytest -q tests/test_layout.py`, commit `docs: pin the demo workflow to <short sha>`, and push (covered by Step 3's yes only if the user said so; otherwise ASK again).

- [ ] **Step 5: ASK, then create the demo repo**

Ask: "Create the public repo Berakhah/rls-proof-demo from examples/demo-repo and push it?" On yes:

```bash
cp -r examples/demo-repo "$TEMP/rls-proof-demo" && cd "$TEMP/rls-proof-demo"
git init -b main && git add . && git commit -m "chore: rls-proof demo"
gh repo create Berakhah/rls-proof-demo --public --source . --push
gh run watch --exit-status "$(gh run list --repo Berakhah/rls-proof-demo --limit 1 --json databaseId --jq '.[0].databaseId')"
gh run list --repo Berakhah/rls-proof-demo --limit 1 --json url --jq '.[0].url'
```

Expected: the run is green; the last command prints its URL.

- [ ] **Step 6: Record the exit evidence**

Create `docs/action-demo.md`, filling each value from the run (the job summary gives N per path; never type a number that is not shown there):

```markdown
# Action demo run (week 8 exit)

- Demo repo: https://github.com/Berakhah/rls-proof-demo
- Workflow: `.github/workflows/rls-proof.yml`, 8 non-blank lines (`tests/test_layout.py` checks ≤ 10)
- Action pinned at: `Berakhah/rls-proof-rag@` + the full sha in that workflow
- Green run: the URL Step 5 printed
- Result: exit 0; 0 leaks in N probes per path, with N and the 95% upper bound per path as the run's job summary shows them
```

Add a "Week 8" paragraph under §12 in CLAUDE.md: the proof commands and their exit codes, the results folder, the demo run URL. Point the traceability header at the results folder.

```bash
git add docs/action-demo.md CLAUDE.md docs/audit/traceability.md
git commit -m "docs: week 8 exit evidence (demo run green)"
```

ASK before pushing this commit.

- [ ] **Step 7: Review and finish**

`superpowers:verification-before-completion` → `superpowers:requesting-code-review` with `ecc:pr-test-analyzer` over the branch diff (`git diff b4043ee...HEAD`) → `superpowers:finishing-a-development-branch` (merge target `feat/week-6-discover-probes`; ASK before merging or pushing).
