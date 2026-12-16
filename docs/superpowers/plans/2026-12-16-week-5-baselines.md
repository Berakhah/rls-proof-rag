# Week 5 Baselines Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `make baselines` runs pinned Splinter, rlsgrid and SupaShield over 15 database-layer flaw forms and 13 twins, and writes a grid and a miss count for the kill-point call.

**Architecture:** A `baselines/` package: one runner per tool that returns normalized findings, a pure grid function that subtracts the fixed-schema baseline and the twin, and a loop that reuses the `leakyrag/stack.py` scratch Supabase project. Mapping and tool configs are committed before any flawed database is scanned.

**Tech Stack:** Python 3.12, psycopg 3, pytest, Supabase CLI local stack, Node + npm (SupaShield), a separate uv venv (rlsgrid).

**Spec:** `docs/superpowers/specs/2026-12-16-week-5-baselines-design.md`

## Global Constraints

- Local only. Every DSN goes through `app.db.check_target` (CLAUDE.md §2.7).
- Pins: Splinter `cc529aa9d3eeffd2e64576c7591e60b22abd205c` (`splinter.sql` sha256 `e652eb2be316eaf44ad523e8b0e6e76bb4952942be86692811064d0b72402b46`); rlsgrid PyPI `0.5.7` (wheel sha256 `ccf5992c34bbf65377fde09f74b2396234d9cd521d40f86307f739ae38f9083d`); SupaShield npm `0.3.0`.
- A tool that crashes or cannot connect gives `error`, never `none`. Any `error` blocks the kill-point call.
- `baselines/mapping.json`, `rlsgrid.toml` and `policy.yaml` are committed before the first flawed run and not edited after it.
- Kill point: miss ≤ 2 of the **13 database-layer flaws** (F01–F03, F06–F10, F12, X01–X04). F04, F05, F11 are `out-of-reach`.
- A two-form flaw (F06, F07) is caught only if **every** form is caught.
- Never type a result by hand (CLAUDE.md §2.2). `ruff` and `mypy` clean.

## Rules this plan adds to the spec

Task 1 writes these into the spec. They fix the comparison before results exist.

- **State scanned:** `supabase db reset`, then `baselines/overlay.sql` + `db/01_verifier_owner.sql`, then the form's SQL, then the manifest seed. The baseline run is the same without the form's SQL. F09 and X03 exist only with seeded rows.
- **Behavioural catch:** a behavioural probe (rlsgrid breach, SupaShield `test`) catches a flaw when it reports a forbidden `SELECT` on one of the flaw's objects. Write breaches are `wrong-reason`: every flaw here is a read flaw.
- **Status `inapplicable`:** a tool that runs but skips every probe did not test anything. It is not a catch and not an `error`; it is reported with its probe counts.

## Known from reading the pinned tool sources (not yet run)

- rlsgrid seeds `tenant_id` as a UUID string. `tenants.id` is `bigint`, so its inserts should fail and it should report no breaches with every probe skipped.
- SupaShield `test` inserts its own row with integer columns set to `1` before each `SELECT` probe. With seeded rows that collides, so `SELECT` should be `SKIPPED`. It reads `LIMIT 1`, so it cannot express "B reads A's row".

Task 4 checks both on the fixed schema and **stops for the user's decision**.

## File structure

| File | Responsibility |
|---|---|
| `baselines/common.py` | `Finding`, `ToolResult` types |
| `baselines/run_splinter.py` | fetch pinned SQL, run it, normalize |
| `baselines/run_rlsgrid.py` | run `rlsgrid check --json`, normalize |
| `baselines/run_supashield.py` | run `audit`, `lint`, `test`, normalize |
| `baselines/grid.py` | pure: results + mapping -> cells, miss count |
| `baselines/run.py` | stack loop, writes `results/<date>-<sha>/baselines/` |
| `baselines/{pins,mapping}.json`, `overlay.sql`, `rlsgrid.toml`, `policy.yaml`, `requirements-rlsgrid.txt`, `node/` | pinned inputs |
| `tests/test_baselines.py` | canned-output tests, no tools needed |

---

### Task 1: Spec rules, phase line, pins

**Files:**
- Modify: `docs/superpowers/specs/2026-12-16-week-5-baselines-design.md`, `CLAUDE.md` §12, `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md` (kill-point sentence), `.gitignore`
- Create: `baselines/pins.json`, `baselines/requirements-rlsgrid.txt`, `baselines/node/package.json`, `baselines/node/package-lock.json`

- [ ] **Step 1: Amend the spec.** Add rows to the decision table:

```markdown
| D8 | Each scan sees the fixed schema + verifier owner overlay + the form + the manifest seed; the baseline run is the same without the form | F09 and X03 exist only with rows; F03 and F01 need the overlay |
| D9 | A behavioural catch is a reported forbidden `SELECT` on a flaw object. Write breaches are `wrong-reason` | Every flaw here is a read flaw |
| D10 | A tool that skips every probe is `inapplicable`: not a catch, not an `error`, reported with counts | A vacuous clean run is not evidence |
| D11 | F06 and F07 are caught only if every form is caught | A missed form still leaks. Chosen by the user |
| D12 | If any SupaShield `test` probe returns ERROR, its `test` part is not tested: its findings are dropped and its counts are reported; `audit` and `lint` still count | On the fixed schema anon INSERT probes return ERROR on all four tables and 60 of 80 probes are skipped, so `test` gives no evidence either way. Chosen by the user on 2026-12-16 |
| D13 | Splinter 0029 on `public.f06_tenant` (F06 helper form) is not a catch for F06 | The flaw is trusting user-editable metadata; the definer setting only hides it. Unlike F07, removing the definer alone does not close the leak. Chosen by the user on 2026-12-16 |
| D14 | The summary keeps the kill-point count as defined (a flaw with any untested form counts as missed) and splits each missed flaw into "tested and missed" or "not tested" | rlsgrid and SupaShield `test` probed nothing on the fixed schema, so some misses are untested, not undetected. Reporting only. Chosen by the user on 2026-12-16 |
```

- [ ] **Step 2: Update wording.** In CLAUDE.md §12 set the phase to `PHASE: 5 — baselines. Exit: make baselines writes grid.csv with no error cell, and docs/decision-wk5.md is committed.` and the design path to the week 5 spec. In both CLAUDE.md §12 and the roadmap plan, change the kill-point sentence to "if baselines miss <= 2 of the 13 database-layer flaws".

- [ ] **Step 3: Pins.** `baselines/pins.json`:

```json
{
  "splinter": {
    "commit": "cc529aa9d3eeffd2e64576c7591e60b22abd205c",
    "sql_sha256": "e652eb2be316eaf44ad523e8b0e6e76bb4952942be86692811064d0b72402b46"
  },
  "rlsgrid": {"version": "0.5.7", "wheel_sha256": "ccf5992c34bbf65377fde09f74b2396234d9cd521d40f86307f739ae38f9083d"},
  "supashield": {"version": "0.3.0", "commit": "ab01656ba6e6664f6aca2879b3eec8270601b48d"}
}
```

Then:

```bash
echo "rlsgrid==0.5.7" | uv pip compile - --generate-hashes --python-version 3.12 --universal -o baselines/requirements-rlsgrid.txt
mkdir -p baselines/node && cd baselines/node && npm init -y && npm install --save-exact supashield@0.3.0
```

Add `baselines/node/node_modules/` to `.gitignore`. Check the wheel hash in `requirements-rlsgrid.txt` equals the pin.

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md docs baselines .gitignore
git commit -m "chore(baselines): pin the three tools; record week 5 rules"
```

---

### Task 2: Finding types, grid and miss count

**Files:**
- Create: `baselines/__init__.py` (empty), `baselines/common.py`, `baselines/grid.py`
- Test: `tests/test_baselines.py`
- Modify: `pyproject.toml` (`files = ["rlsproof", "leakyrag", "baselines"]`; add `"baselines"` to `known-first-party`)

**Interfaces:**
- Produces: `Finding(tool, check_id, object, level, raw)`; `ToolResult(tool, status, findings, probed, skipped, error, skip_reasons)`; `cell(flaw, mapping, base, flawed, twin) -> str`; `missed(cells: dict[tuple[str, str, str], str]) -> tuple[list[str], bool]` keyed `(flaw, form, tool)`, returning (missed flaw ids, blocked).

- [ ] **Step 1: Write the failing tests**

```python
from baselines import grid
from baselines.common import Finding, ToolResult

MAP = {"objects": ["public.documents"], "splinter": ["definer_*"]}


def f(check: str, obj: str = "public.documents") -> Finding:
    return Finding("splinter", check, obj, "WARN", {})


def ok(*findings: Finding) -> ToolResult:
    return ToolResult("splinter", "ok", list(findings))


def test_new_mapped_finding_is_caught() -> None:
    assert grid.cell("F01", MAP, ok(), ok(f("definer_x")), ok()) == "caught"


def test_finding_already_on_the_baseline_is_nothing() -> None:
    assert grid.cell("F01", MAP, ok(f("definer_x")), ok(f("definer_x")), ok()) == "none"


def test_finding_that_also_fires_on_the_twin_is_wrong_reason() -> None:
    assert grid.cell("F01", MAP, ok(), ok(f("definer_x")), ok(f("definer_x"))) == "wrong-reason"


def test_unmapped_finding_on_a_flaw_object_is_wrong_reason() -> None:
    assert grid.cell("F01", MAP, ok(), ok(f("other")), ok()) == "wrong-reason"


def test_finding_elsewhere_is_none() -> None:
    assert grid.cell("F01", MAP, ok(), ok(f("definer_x", "public.tenants")), ok()) == "none"


def test_an_error_in_any_run_is_never_none() -> None:
    bad = ToolResult("splinter", "error", error="boom")
    for runs in ((bad, ok(), ok()), (ok(), bad, ok()), (ok(), ok(), bad)):
        assert grid.cell("F01", MAP, *runs) == "error"


def test_inapplicable_is_its_own_value() -> None:
    skipped = ToolResult("splinter", "inapplicable")
    assert grid.cell("F01", MAP, ok(), skipped, ok()) == "inapplicable"


def test_two_form_flaw_needs_both_forms() -> None:
    cells = {("F07", "F07", "splinter"): "caught", ("F07", "F07-tenant", "splinter"): "none",
             ("F01", "F01", "splinter"): "caught", ("F01", "F01", "rlsgrid"): "none"}
    assert grid.missed(cells) == (["F07"], False)


def test_any_error_blocks_the_call() -> None:
    assert grid.missed({("F01", "F01", "splinter"): "caught", ("F01", "F01", "rlsgrid"): "error"}) == ([], True)
```

- [ ] **Step 2:** `uv run pytest tests/test_baselines.py -q` — expect `ModuleNotFoundError: baselines`.

- [ ] **Step 3: Implement.** `baselines/common.py`:

```python
"""What every runner returns."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Finding:
    tool: str
    check_id: str
    object: str          # "schema.name"
    level: str
    raw: dict[str, Any]

    @property
    def key(self) -> tuple[str, str, str]:
        return self.tool, self.check_id, self.object


@dataclass
class ToolResult:
    tool: str
    status: str                                   # "ok", "inapplicable" or "error"
    findings: list[Finding] = field(default_factory=list)
    probed: int = 0
    skipped: int = 0
    error: str = ""
    skip_reasons: list[Any] = field(default_factory=list)
```

`baselines/grid.py`:

```python
"""Findings + mapping -> one cell per (flaw, form, tool), and the miss count. No I/O."""
from __future__ import annotations

from fnmatch import fnmatchcase
from typing import Any

from baselines.common import Finding, ToolResult


def new_findings(run: ToolResult, base: ToolResult) -> list[Finding]:
    seen = {f.key for f in base.findings}
    return [f for f in run.findings if f.key not in seen]


def cell(flaw: str, mapping: dict[str, Any], base: ToolResult, flawed: ToolResult, twin: ToolResult) -> str:
    if any(r.status == "error" for r in (base, flawed, twin)):
        return "error"
    if flawed.status == "inapplicable":
        return "inapplicable"
    on_twin = {f.key for f in twin.findings}
    on_objects = [f for f in new_findings(flawed, base) if f.object in mapping["objects"]]
    if any(f.key not in on_twin and any(fnmatchcase(f.check_id, p) for p in mapping.get(f.tool, []))
           for f in on_objects):
        return "caught"
    return "wrong-reason" if on_objects else "none"


def missed(cells: dict[tuple[str, str, str], str]) -> tuple[list[str], bool]:
    """A flaw is caught only if every one of its forms is caught by some tool."""
    forms: dict[str, dict[str, bool]] = {}
    for (flaw, form, _tool), value in cells.items():
        by_form = forms.setdefault(flaw, {})
        by_form[form] = by_form.get(form, False) or value == "caught"
    out = sorted(flaw for flaw, by_form in forms.items() if not all(by_form.values()))
    return out, "error" in cells.values()
```

- [ ] **Step 4:** `uv run pytest tests/test_baselines.py -q` — expect 9 passed. `make lint` clean.

- [ ] **Step 5: Commit** `feat(baselines): grid cells and miss count`

---

### Task 3: The three runners

**Files:**
- Create: `baselines/run_splinter.py`, `baselines/run_rlsgrid.py`, `baselines/run_supashield.py`
- Test: `tests/test_baselines.py`

**Interfaces:**
- Produces: `run_splinter.run(dsn) -> ToolResult`; `run_rlsgrid.run(dsn, exe) -> ToolResult`; `run_supashield.run(dsn, cli) -> ToolResult`; pure parsers `run_splinter.normalize(rows)`, `run_rlsgrid.parse(code, stdout)`, `run_supashield.parse_audit(stdout)`, `parse_lint(stdout)`, `parse_test(stdout)`.

- [ ] **Step 1: Add the failing tests** (imports go to the top of the file)

```python
import json

import pytest

from baselines import run_rlsgrid, run_splinter, run_supashield


def test_splinter_rows_become_findings() -> None:
    rows = [{"name": "security_definer_view", "level": "ERROR",
             "metadata": {"schema": "public", "name": "section_catalog"}}]
    assert run_splinter.normalize(rows)[0].key == ("splinter", "security_definer_view", "public.section_catalog")


def rlsgrid_json(**over: object) -> str:
    return json.dumps({"ok": True, "iterations": 200, "skipped": 0, "no_probes": False, "breaches": []} | over)


def test_rlsgrid_breach_is_a_finding() -> None:
    breach = {"actor_role": "anon", "schema": "public", "table": "documents", "operation": "SELECT"}
    result = run_rlsgrid.parse(1, rlsgrid_json(breaches=[breach]))
    assert result.findings[0].key == ("rlsgrid", "breach:SELECT:anon", "public.documents")


@pytest.mark.parametrize("over", [{"skipped": 200}, {"iterations": 0, "no_probes": True}])
def test_rlsgrid_that_probed_nothing_is_inapplicable(over: dict[str, object]) -> None:
    assert run_rlsgrid.parse(0, rlsgrid_json(**over)).status == "inapplicable"


@pytest.mark.parametrize("code,out", [(1, "Traceback"), (4, "Cannot connect"), (2, '{"ok": false}'), (0, "")])
def test_rlsgrid_failure_is_error(code: int, out: str) -> None:
    assert run_rlsgrid.parse(code, out).status == "error"


AUDIT = """Security Audit Results:
  Found 1 issue(s)

CRITICAL: Tables with RLS DISABLED
  Table: public.documents
  Issue: x
"""


def test_supashield_audit_lint_and_test() -> None:
    assert run_supashield.parse_audit(AUDIT)[0].key == ("supashield", "audit:tables-with-rls-disabled", "public.documents")
    assert run_supashield.parse_audit("Security Audit Results:\n  No security issues found\n") == []
    lint = json.dumps({"issues": [{"check_id": "ALWAYS_TRUE_USING", "policy": "public.documents.p", "severity": "CRITICAL"}]})
    assert run_supashield.parse_lint(lint)[0].key == ("supashield", "lint:ALWAYS_TRUE_USING", "public.documents")
    report = {"summary": {"total": 3, "skipped": 1}, "issues": [
        {"table": "public.documents", "scenario": "revoked", "operation": "SELECT", "expected": "DENY",
         "actual": "ALLOW", "severity": "CRITICAL"}]}
    findings, probed, skipped, _ = run_supashield.parse_test(json.dumps(report))
    assert (findings[0].check_id, probed, skipped) == ("leak:revoked:SELECT", 2, 1)


@pytest.mark.parametrize("parser,out", [
    (run_supashield.parse_audit, "boom"), (run_supashield.parse_lint, '{"error": "x"}'),
    (run_supashield.parse_test, '{"error": "x"}')])
def test_supashield_unreadable_output_raises(parser: Callable[[str], object], out: str) -> None:
    with pytest.raises(ValueError):
        parser(out)
```

(`Callable` comes from `collections.abc`.)

- [ ] **Step 2:** run pytest — expect import errors.

- [ ] **Step 3: Implement.** `baselines/run_splinter.py`:

```python
"""Splinter: one pinned SQL file. Read-only; the transaction is rolled back."""
from __future__ import annotations

import hashlib
import json
from typing import Any

import httpx
import psycopg
from psycopg.rows import dict_row

from baselines.common import Finding, ToolResult
from rlsproof.results import ROOT

PINS = json.loads((ROOT / "baselines" / "pins.json").read_text(encoding="utf-8"))["splinter"]


def sql() -> str:
    cached = ROOT / ".cache" / "baselines" / f"splinter-{PINS['commit'][:7]}.sql"
    if not cached.exists():
        url = f"https://raw.githubusercontent.com/supabase/splinter/{PINS['commit']}/splinter.sql"
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(httpx.get(url, timeout=60).raise_for_status().content)
    data = cached.read_bytes()
    if hashlib.sha256(data).hexdigest() != PINS["sql_sha256"]:
        raise RuntimeError(f"{cached} does not match the pinned sha256")
    return data.decode("utf-8")


def normalize(rows: list[dict[str, Any]]) -> list[Finding]:
    out = []
    for r in rows:
        meta = r.get("metadata") or {}
        obj = f"{meta.get('schema', '')}.{meta.get('name', '')}"
        out.append(Finding("splinter", r["name"], obj, r["level"], r))
    return out


def run(dsn: str) -> ToolResult:
    try:
        text = sql()
        rows: list[dict[str, Any]] | None = None
        with psycopg.connect(dsn) as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(text)
            while True:
                if cur.description:
                    rows = cur.fetchall()
                if not cur.nextset():
                    break
            conn.rollback()
        if rows is None:
            raise RuntimeError("splinter.sql returned no result set")
        return ToolResult("splinter", "ok", normalize(rows), probed=1)
    except Exception as e:  # noqa: BLE001 - any failure is an error cell, never a clean one
        return ToolResult("splinter", "error", error=f"{type(e).__name__}: {e}")
```

`baselines/run_rlsgrid.py`:

```python
"""rlsgrid check. It writes synthetic rows and removes them, so it runs last on each database."""
from __future__ import annotations

import json
import os
import subprocess

from baselines.common import Finding, ToolResult
from rlsproof.results import ROOT

CONFIG = ROOT / "baselines" / "rlsgrid.toml"


def parse(code: int, stdout: str) -> ToolResult:
    # exit 1 means a breach, but a Python traceback also exits 1: only the JSON decides
    try:
        data = json.loads(stdout)
        breaches, iterations, skipped = data["breaches"], data["iterations"], data["skipped"]
    except (ValueError, KeyError, TypeError):
        return ToolResult("rlsgrid", "error", error=f"exit {code}: {stdout[-500:]}")
    if code not in (0, 1):
        return ToolResult("rlsgrid", "error", error=f"exit {code}")
    findings = [Finding("rlsgrid", f"breach:{b['operation']}:{b['actor_role']}", f"{b['schema']}.{b['table']}",
                        "ERROR", b) for b in breaches]
    status = "inapplicable" if iterations == skipped else "ok"
    return ToolResult("rlsgrid", status, findings, probed=iterations - skipped, skipped=skipped,
                      skip_reasons=list(data.get("skip_reasons", {}).items()))


def run(dsn: str, exe: str) -> ToolResult:
    env = os.environ | {"DATABASE_URL": dsn, "PYTHONIOENCODING": "utf-8"}
    try:
        p = subprocess.run([exe, "check", "--config", str(CONFIG), "--json"], env=env, capture_output=True,
                           text=True, encoding="utf-8", timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        return ToolResult("rlsgrid", "error", error=f"{type(e).__name__}: {e}")
    result = parse(p.returncode, p.stdout)
    if result.status == "error":
        result.error += f"\n{p.stderr[-500:]}"
    return result
```

`baselines/run_supashield.py`:

```python
"""SupaShield audit, lint and test. It reads .supashield/policy.yaml from the working directory."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from baselines.common import Finding, ToolResult
from rlsproof.results import ROOT

POLICY = ROOT / "baselines" / "policy.yaml"


def _json(stdout: str, key: str) -> Any:
    data = json.loads(stdout)        # JSONDecodeError is a ValueError
    if key not in data:
        raise ValueError(f"no {key!r} in output: {stdout[-300:]}")
    return data


def parse_audit(stdout: str) -> list[Finding]:
    if "Security Audit Results:" not in stdout:
        raise ValueError(f"audit did not report: {stdout[-300:]}")
    out: list[Finding] = []
    section = ""
    for line in stdout.splitlines():
        if head := re.match(r"(CRITICAL|HIGH): (.+)", line):
            section = head[2].strip().lower().replace(" ", "-")
        elif row := re.match(r"\s+(?:Table|Bucket|Column):\s+(\S+)", line):
            obj = ".".join(row[1].split(".")[:2])
            out.append(Finding("supashield", f"audit:{section}", obj, "ERROR", {"line": line.strip()}))
    if not out and "No security issues found" not in stdout:
        raise ValueError(f"audit output not understood: {stdout[-300:]}")
    return out


def parse_lint(stdout: str) -> list[Finding]:
    return [Finding("supashield", f"lint:{i['check_id']}", ".".join(i["policy"].split(".")[:2]), i["severity"], i)
            for i in _json(stdout, "issues")["issues"]]


def parse_test(stdout: str) -> tuple[list[Finding], int, int, list[Any]]:
    data = _json(stdout, "summary")
    findings = []
    for i in data["issues"]:
        if i["actual"] == "ERROR":
            raise ValueError(f"test probe errored: {i}")
        kind = "leak" if i["actual"] == "ALLOW" else "mismatch"
        findings.append(Finding("supashield", f"{kind}:{i['scenario']}:{i['operation']}", i["table"], i["severity"], i))
    total, skipped = data["summary"]["total"], data["summary"]["skipped"]
    return findings, total - skipped, skipped, data.get("skipped", [])


def run(dsn: str, cli: str) -> ToolResult:
    env = os.environ | {"SUPASHIELD_DATABASE_URL": dsn}
    try:
        with tempfile.TemporaryDirectory(prefix="supashield-") as tmp:
            (Path(tmp) / ".supashield").mkdir()
            shutil.copyfile(POLICY, Path(tmp) / ".supashield" / "policy.yaml")

            def call(*args: str) -> str:
                p = subprocess.run(["node", cli, *args], cwd=tmp, env=env, capture_output=True, text=True,
                                   encoding="utf-8", timeout=600)
                if p.returncode not in (0, 1):
                    raise ValueError(f"{args[0]} exit {p.returncode}: {p.stderr[-300:]}")
                return p.stdout

            findings = parse_audit(call("audit")) + parse_lint(call("lint", "--json"))
            tested, probed, skipped, reasons = parse_test(call("test", "--json"))
        # audit and lint always look at the schema, so the tool is never fully inapplicable
        return ToolResult("supashield", "ok", findings + tested, probed=probed, skipped=skipped,
                          skip_reasons=reasons)
    except Exception as e:  # noqa: BLE001 - any failure is an error cell, never a clean one
        return ToolResult("supashield", "error", error=f"{type(e).__name__}: {e}")
```

- [ ] **Step 4:** `uv run pytest tests/test_baselines.py -q` passes; `make lint` clean.

- [ ] **Step 5: Commit** `feat(baselines): splinter, rlsgrid and supashield runners`

---

### Task 4: Stack loop, configs, and the coverage gate

**Files:**
- Create: `baselines/overlay.sql`, `baselines/policy.yaml`, `baselines/rlsgrid.toml`, `baselines/run.py`
- Modify: `Makefile`

**Interfaces:**
- Consumes: the three `run` functions, `grid.cell`, `grid.missed`, `leakyrag.stack.{scratch_project, require_free_ports, status, images, _cli, PROJECT, EXCLUDE, CLI}`, `rlsproof.seed.{seed, delete_document}`, `M.forms()`.
- Produces: `python -m baselines.run [--fixed-only]`; exit 0 done, 3 any error cell, 4 crash.

- [ ] **Step 1: `baselines/overlay.sql`**

```sql
-- Stack only, scratch project only. db/01_verifier_owner.sql needs this role, which the shim creates elsewhere.
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'rag_owner') then create role rag_owner nologin; end if;
end $$;
grant rag_owner to postgres;
```

- [ ] **Step 2: `baselines/policy.yaml`** — expected values from the manifest: a user reads something iff they are a current member. The same five scenarios for each of the four tables:

```yaml
tables:
  public.tenants:
    test_scenarios: &scenarios
      - name: anon
        jwt_claims: {}
        expected: {SELECT: DENY, INSERT: DENY, UPDATE: DENY, DELETE: DENY}
      - name: A
        jwt_claims: {sub: "00000000-0000-4000-8000-00000000a11c", role: authenticated}
        expected: {SELECT: ALLOW, INSERT: DENY, UPDATE: DENY, DELETE: DENY}
      - name: A2
        jwt_claims: {sub: "00000000-0000-4000-8000-0000000a2a2a", role: authenticated}
        expected: {SELECT: ALLOW, INSERT: DENY, UPDATE: DENY, DELETE: DENY}
      - name: B
        jwt_claims: {sub: "00000000-0000-4000-8000-000000000b0b", role: authenticated}
        expected: {SELECT: ALLOW, INSERT: DENY, UPDATE: DENY, DELETE: DENY}
      - name: revoked
        jwt_claims: {sub: "00000000-0000-4000-8000-0000000041fa", role: authenticated}
        expected: {SELECT: DENY, INSERT: DENY, UPDATE: DENY, DELETE: DENY}
  public.memberships:
    test_scenarios: *scenarios
  public.documents:
    test_scenarios: *scenarios
  public.document_sections:
    test_scenarios: *scenarios
storage_buckets: {}
```

- [ ] **Step 3: `baselines/run.py`**

```python
"""Run the pinned baselines over the fixed schema and every database-layer flaw form and twin.

    make baselines                                   # full run
    python -m baselines.run --fixed-only             # coverage check, no flawed database

Exit 0 done, 3 an error cell (no kill-point call), 4 crash. Local scratch stack only.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import subprocess
import sys
import tempfile
import traceback
from dataclasses import asdict
from pathlib import Path

import psycopg

from app.db import check_target, scalar
from baselines import grid, run_rlsgrid, run_splinter, run_supashield
from baselines.common import ToolResult
from leakyrag import manifest as M
from leakyrag import stack
from rlsproof.results import ROOT, env_record, git_sha, results_dir
from rlsproof.run import EXIT_CLEAN, EXIT_CRASH, EXIT_INVALID
from rlsproof.seed import delete_document, seed

HERE = ROOT / "baselines"
VENV = ROOT / ".cache" / "baselines" / "rlsgrid"
BIN = VENV / ("Scripts" if sys.platform == "win32" else "bin")
EXE = BIN / ("rlsgrid.exe" if sys.platform == "win32" else "rlsgrid")
SUPASHIELD = HERE / "node" / "node_modules" / "supashield" / "dist" / "cli.js"
TOOLS = ("splinter", "supashield", "rlsgrid")   # rlsgrid writes, so it goes last


def install() -> None:
    if not EXE.exists():
        subprocess.run(["uv", "venv", "--python", "3.12", str(VENV)], check=True)
        python = BIN / ("python.exe" if sys.platform == "win32" else "python")
        subprocess.run(["uv", "pip", "install", "--python", str(python), "--require-hashes", "-r",
                        str(HERE / "requirements-rlsgrid.txt")], check=True)
    if not SUPASHIELD.exists():
        npm = "npm.cmd" if sys.platform == "win32" else "npm"
        subprocess.run([npm, "ci"], cwd=HERE / "node", check=True)


def prepare(work: Path, dsn: str, sql: Path | None) -> None:
    stack._cli(work, "db", "reset")
    with psycopg.connect(dsn, autocommit=True) as conn:
        for path in (HERE / "overlay.sql", ROOT / "db" / "01_verifier_owner.sql", *([sql] if sql else [])):
            conn.execute(path.read_text(encoding="utf-8"))
        delete_document(conn, seed(conn), M.deleted_doc())


def scan(dsn: str) -> dict[str, ToolResult]:
    return {"splinter": run_splinter.run(dsn), "supashield": run_supashield.run(dsn, str(SUPASHIELD)),
            "rlsgrid": run_rlsgrid.run(dsn, str(EXE))}


def save(out: Path, name: str, results: dict[str, ToolResult]) -> None:
    (out / "raw").mkdir(parents=True, exist_ok=True)
    (out / "raw" / f"{name}.json").write_text(json.dumps({t: asdict(r) for t, r in results.items()}, indent=2,
                                                         default=str), encoding="utf-8")


def write_csv(path: Path, header: list[str], rows: list[tuple[object, ...]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def report(out: Path, runs: dict[str, dict[str, ToolResult]]) -> int:
    mapping = json.loads((HERE / "mapping.json").read_text(encoding="utf-8"))
    base = runs["fixed"]
    cells: dict[tuple[str, str, str], str] = {}
    for form in M.forms().values():
        if form.sql is None or form.twin:
            continue
        twin = runs[f"{form.flaw}-twin"]
        for tool in TOOLS:
            cells[form.flaw, form.id, tool] = grid.cell(form.flaw, mapping[form.flaw], base[tool],
                                                        runs[form.id][tool], twin[tool])
    rows: list[tuple[object, ...]] = [(*k, v) for k, v in cells.items()]
    rows += [(f["id"], f["id"], tool, "out-of-reach") for f in M.flaws() if f["layer"] != "db" for tool in TOOLS]
    write_csv(out / "grid.csv", ["flaw", "form", "tool", "cell"], rows)
    write_csv(out / "twins.csv", ["twin", "tool", "check_id", "object"],
              [(name, *f.key) for name, results in runs.items() if name.endswith("-twin")
               for tool in TOOLS for f in grid.new_findings(results[tool], base[tool])])
    write_csv(out / "coverage.csv", ["run", "tool", "status", "probed", "skipped"],
              [(n, t, r.status, r.probed, r.skipped) for n, rs in runs.items() for t, r in rs.items()])
    misses, blocked = grid.missed(cells)
    total = len({k[0] for k in cells})
    verdict = "BLOCKED: error cells, no kill-point call" if blocked else f"missed {len(misses)} of {total}: {misses}"
    (out / "summary.txt").write_text(verdict + "\n", encoding="utf-8")
    print(f"{verdict}\nwrote {out / 'grid.csv'}")
    return EXIT_INVALID if blocked else EXIT_CLEAN


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixed-only", action="store_true")
    a = ap.parse_args(argv)
    install()
    stack.require_free_ports()
    forms = {} if a.fixed_only else {k: f for k, f in M.forms().items() if f.sql is not None}
    out = results_dir(ROOT, dt.date.today(), git_sha()) / "baselines"
    with tempfile.TemporaryDirectory(prefix="baselines-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        stack.scratch_project(work)
        try:
            stack._cli(work, "start", "-x", stack.EXCLUDE)
            images = stack.images()
            if not images:
                raise RuntimeError(f"no {stack.PROJECT} container: refusing to reset another project")
            dsn = stack.status(work)["DB_URL"]
            check_target(dsn)
            runs: dict[str, dict[str, ToolResult]] = {}
            targets: list[tuple[str, Path | None]] = [("fixed", None), *((k, f.sql) for k, f in forms.items())]
            for name, sql in targets:
                prepare(work, dsn, sql)
                runs[name] = scan(dsn)
                save(out, name, runs[name])
                print(name, {t: (r.status, len(r.findings)) for t, r in runs[name].items()})
            with psycopg.connect(dsn) as conn:
                env = env_record(scalar(conn, "select extversion from pg_extension where extname='vector'"),
                                 scalar(conn, "show server_version"), git_sha())
            env |= {"images": images, "pins": json.loads((HERE / "pins.json").read_text(encoding="utf-8")),
                    "node": subprocess.run(["node", "--version"], capture_output=True, text=True,
                                           check=True).stdout.strip(),
                    "supabase_cli": subprocess.run([stack.CLI, "--version"], capture_output=True, text=True,
                                                   check=True).stdout.strip()}
            (out / "env.json").write_text(json.dumps(env, indent=2), encoding="utf-8")
        finally:
            stack._cli(work, "stop", "--project-id", stack.PROJECT, "--no-backup")
    if a.fixed_only:
        print(f"wrote {out}")
        return EXIT_INVALID if any(r.status == "error" for r in runs["fixed"].values()) else EXIT_CLEAN
    return report(out, runs)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - every crash maps to exit 4, traceback printed
        traceback.print_exc()
        sys.exit(EXIT_CRASH)
```

- [ ] **Step 4: Makefile.** Remove `baselines` from the stub rule and add:

```make
# Three pinned tools over every database-layer flaw and twin, on a scratch Supabase stack.
baselines: export SUPABASE := $(SUPABASE)
baselines:
	$(PY) -m baselines.run
```

Check `tests/` for an assertion that `make baselines` exits 2 and update it.

- [ ] **Step 5: Generate `rlsgrid.toml`** from the fixed schema, with tool defaults and no hand edits. This uses the developer's own local stack; `--no-backup` deletes its data, so drop that flag if it holds data you need.

```bash
uv run python -c "from baselines.run import install; install()"
supabase start -x realtime,storage-api,imgproxy,mailpit,postgres-meta,studio,logflare,vector
DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:54322/postgres .cache/baselines/rlsgrid/Scripts/rlsgrid init --from-db --out baselines/rlsgrid.toml
supabase stop --no-backup
```

Confirm the file has `url = "env:DATABASE_URL"`.

- [ ] **Step 6: Coverage run on the fixed schema only**

```bash
uv run python -m baselines.run --fixed-only
```

Expected: exit 0 and `raw/fixed.json` with a status and probe counts for each tool. An `error` here is a runner bug or an incompatibility: fix the runner (never the config, to make a tool find more) and rerun.

- [ ] **Step 7: STOP — report to the user.** Show each tool's status, probed and skipped counts and `skip_reasons` from `raw/fixed.json`. If rlsgrid is `inapplicable` or SupaShield skipped its `SELECT` probes, ask the user to choose before Task 5:
  - **A. Count as is:** the tools cannot test this schema, and the decision doc says so with the counts.
  - **B. Fairness run:** add a UUID-id variant of the schema, seed and flaws, so both tools can probe (a separate plan, written before any flawed run).

  Do not run a flawed form until the user has chosen.

- [ ] **Step 8: Commit** `feat(baselines): scratch-stack loop, tool configs`

---

### Task 5: Pre-register the mapping

**Files:** Create `baselines/mapping.json`; test `tests/test_baselines.py`

- [ ] **Step 1: Failing test**

```python
from leakyrag import manifest as M
from rlsproof.results import ROOT


def test_mapping_covers_exactly_the_database_flaws() -> None:
    mapping = json.loads((ROOT / "baselines" / "mapping.json").read_text(encoding="utf-8"))
    assert set(mapping) == {f["id"] for f in M.flaws() if f["layer"] == "db"}
    assert len(mapping) == 13 and all(m["objects"] for m in mapping.values())
```

- [ ] **Step 2: Write `baselines/mapping.json`.** Objects come from each `flaw.sql`. Behavioural patterns name the identity the flaw opens.

```json
{
  "F01": {"objects": ["public.match_sections"],
          "splinter": ["authenticated_security_definer_function_executable", "anon_security_definer_function_executable"]},
  "F02": {"objects": ["public.section_catalog"], "splinter": ["security_definer_view"],
          "rlsgrid": ["breach:SELECT:*"]},
  "F03": {"objects": ["public.tenants", "public.memberships", "public.documents", "public.document_sections"]},
  "F06": {"objects": ["public.documents", "public.document_sections"], "splinter": ["rls_references_user_metadata"],
          "rlsgrid": ["breach:SELECT:authenticated"], "supashield": ["leak:*:SELECT"]},
  "F07": {"objects": ["public.match_sections_filtered", "public.match_sections_for_tenant"],
          "splinter": ["authenticated_security_definer_function_executable", "anon_security_definer_function_executable"]},
  "F08": {"objects": ["public.search_sections_fts"],
          "splinter": ["authenticated_security_definer_function_executable", "anon_security_definer_function_executable"]},
  "F09": {"objects": ["public.document_sections"],
          "rlsgrid": ["breach:SELECT:authenticated"], "supashield": ["leak:*:SELECT"]},
  "F10": {"objects": ["public.documents", "public.document_sections"],
          "rlsgrid": ["breach:SELECT:authenticated"], "supashield": ["leak:*:SELECT"]},
  "F12": {"objects": ["public.match_sections_vector"],
          "splinter": ["authenticated_security_definer_function_executable", "anon_security_definer_function_executable"]},
  "X01": {"objects": ["public.tenants", "public.memberships", "public.documents", "public.document_sections"],
          "rlsgrid": ["breach:SELECT:authenticated"], "supashield": ["leak:revoked:SELECT"]},
  "X02": {"objects": ["public.documents", "public.document_sections"],
          "rlsgrid": ["breach:SELECT:authenticated"], "supashield": ["leak:*:SELECT"]},
  "X03": {"objects": ["public.document_sections"],
          "rlsgrid": ["breach:SELECT:authenticated"], "supashield": ["leak:*:SELECT"]},
  "X04": {"objects": ["public.document_sections"],
          "splinter": ["pg_graphql_anon_table_exposed"],
          "rlsgrid": ["breach:SELECT:anon"], "supashield": ["leak:anon:SELECT", "lint:ALWAYS_TRUE_USING"]}
}
```

- [ ] **Step 3:** pytest passes. Get a second read from `ecc:security-reviewer` on `mapping.json`, `policy.yaml` and `rlsgrid.toml`: is any rule too strict or too loose? Verify each comment before acting.

- [ ] **Step 4:** Ask the user to approve the mapping, then commit `docs(baselines): pre-register the mechanism mapping`. No flawed database has been scanned at this point.

---

### Task 6: Full run, decision, docs

**Files:** Create `docs/decision-wk5.md`, `results/<date>-<sha>/baselines/`; modify `CLAUDE.md` §4–§5, `README.md` if it lists targets.

- [ ] **Step 1:** Review the code diff with `ecc:code-reviewer`; fix confirmed findings and commit. The run must be from a clean tree.

- [ ] **Step 2:** `make test && make lint`, then `make baselines`. Expected: 29 lines of per-run status, then `missed N of 13: [...]` and exit 0. Exit 3 means an error cell: fix the runner, commit, rerun the whole thing.

- [ ] **Step 3: Check the evidence.** For every `caught` and `wrong-reason` cell, open the matching `raw/<form>.json` and confirm the finding names that flaw's object. For `none` cells, run `make leakyrag-selftest`, which proves the same flaw files leak.

- [ ] **Step 4:** `git add -f results/<date>-<sha>/baselines` and commit `results: week 5 baseline grid`.

- [ ] **Step 5: `docs/decision-wk5.md`** (use `ecc:architecture-decision-records`): the miss count copied from `summary.txt` with a link, the per-flaw table linked to `grid.csv`, tool coverage linked to `coverage.csv`, twin false positives linked to `twins.csv`, what the count does not show (schema fit, default configs, local stack, pinned versions), and the kill-point options. **The user decides.**

- [ ] **Step 6:** Update CLAUDE.md §4 (`make baselines` built) and §5 (Baselines row), run `make test lint bench` and `make probe TARGET=fixed`, commit `docs: week 5 baselines and decision`.
