# Week 9: verify-results, limits, write-up, charts, recall agreement — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `make verify-results` recomputes every results table from its raw rows, re-renders the docs from their sources and checks every `results/` link; `docs/writeup.md` and `docs/limits.md` get every result number from a placeholder; the recall agreement exit is retried once with pre-registered 5-build means.

**Architecture:** One new module `rlsproof/verify.py` (checks + renderer + CLI) and one `rlsproof/charts.py` (SVG strings). Both reuse the writers' own functions (`recall.summarize`, `probes.bound`, `recall_agree.calibrate`, `run._pct`) so a recompute cannot drift from the writer. `rlsproof/recall_agree.py` gains `--builds B`. Docs are written as `docs/<name>.src.md` and rendered.

**Tech Stack:** Python 3.12 stdlib + numpy (already locked), pytest, ruff, `mypy --strict` on `rlsproof/`.

**Spec:** `docs/superpowers/specs/2026-12-17-week-9-writeup-verify-design.md`

## Global Constraints

- No new dependency (spec D4, D6). No database and no LLM in `verify` (D6).
- Exit codes (CLAUDE.md §9): `verify check` 0 clean, 1 drift, 4 crash or unreadable input. `recall_agree` keeps 0 agree, 1 disagree, 4 unreadable.
- A folder or file that cannot be recomputed is reported `not checkable: <reason>` and counted; never counted as passed.
- Never type a result by hand in `docs/writeup.src.md` or `docs/limits.src.md` (rule 2). Counts the repo defines (12 flaws, 6 identities, 10 lines of YAML) may be typed.
- Never write "leak-proof", "secure" or "guaranteed". Use "0 leaks in N probes; 95% upper bound X% for this probe set".
- Agreement (D5): B = 5; tolerance `max(4 · SD / √B, 1 / (10 · queries))`; the rule and tolerance are committed before the fresh runs; if the fresh pair disagrees the exit stays NOT MET, no third rule change.
- Rule 7: recall runs only against the local `make db` Postgres on `RAG_DSN`.
- Windows: set `RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"`; start Docker Desktop before `make db`.
- Commits: conventional messages, as the user only (no co-author line). One concern per commit.

## File map

| File | Responsibility |
|---|---|
| `rlsproof/verify.py` (new) | `Report`; `check_recall`, `check_bound`, `check_tolerance`, `check_links`, `check_docs`; placeholder renderer; CLI `check` / `render` |
| `rlsproof/charts.py` (new) | `recall_chart(cells, source) -> str`, `coverage_chart(rows, source) -> str` (SVG) |
| `rlsproof/recall_agree.py` | `--builds B` for `calibrate` and `compare`; `builds` column; `builds.txt` |
| `tests/test_verify.py` (new) | checks and renderer on temp folders |
| `tests/test_charts.py` (new) | SVG structure |
| `tests/test_recall_agree.py` | pooled calibrate, grouped compare |
| `Makefile` | `verify-results` target |
| `.github/workflows/ci.yml` | job `verify-results` |
| `.gitattributes` | `eol=lf` for rendered docs and charts |
| `docs/writeup.src.md`, `docs/writeup.md`, `docs/limits.src.md`, `docs/limits.md`, `docs/charts/*.svg` (new) | docs |
| `docs/methodology.md` §5, `README.md` Limits, `CLAUDE.md` §4/§5/§12, `docs/audit/traceability.md` | updates |

Order: Tasks 1–7 are code (TDD). Task 8 must be committed (and pushed) before Task 9 starts any build. Tasks 10–11 need Task 9's result. Task 12 closes the week.

---

### Task 1: `verify.py` skeleton and `check_recall` (recall.csv vs recall.jsonl)

**Files:**
- Create: `rlsproof/verify.py`
- Test: `tests/test_verify.py`

**Interfaces:**
- Consumes: `rlsproof.recall.read_csv(path) -> list[dict]`, `rlsproof.recall.summarize(rows, tenant_rows, index_used, seed, resamples) -> list[dict]`, `rlsproof.recall.write_csv(path, cells)`, `rlsproof.recall.query_row(...)`.
- Produces: `Report` dataclass (`checked`, `drift`, `not_checkable`: `list[str]`); `check_recall(folder: Path, rep: Report) -> None`; `_close(a, b) -> bool`; `_rel(p: Path) -> str`; `ROOT: Path`.

- [ ] **Step 1: Write the failing tests**

```python
"""make verify-results: tables recomputed from raw rows, docs re-rendered, results/ links resolved (week 9 spec §1)."""
import json
from pathlib import Path

import pytest

from rlsproof import recall as R
from rlsproof import verify as V


def _q(tenant, setting, qid, hits):
    truth = list(range(10))
    return R.query_row(tenant, setting, qid, truth[:hits] + [100 + i for i in range(10 - hits)], truth, [1.0, 2.0])


def _recall_folder(tmp_path: Path) -> Path:
    rows = [_q("tiny", s, i, h) for s in ("ef40", "iterative") for i, h in enumerate((10, 9, 10, 7))]
    (tmp_path / "recall.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (tmp_path / "env.json").write_text(json.dumps(
        {"recall": {"bootstrap_seed": 2026, "bootstrap_resamples": 200}}), encoding="utf-8")
    cells = R.summarize(rows, {"tiny": 197}, {("tiny", "ef40"): False, ("tiny", "iterative"): False}, 2026, 200)
    R.write_csv(tmp_path / "recall.csv", cells)
    return tmp_path


def test_recall_csv_matching_its_raw_rows_passes(tmp_path):
    rep = V.Report()
    V.check_recall(_recall_folder(tmp_path), rep)
    assert rep.drift == [] and rep.not_checkable == [] and len(rep.checked) == 1


def test_one_changed_cell_is_drift_and_names_the_cell(tmp_path):
    f = _recall_folder(tmp_path)
    text = (f / "recall.csv").read_text(encoding="utf-8").replace("0.9", "0.8", 1)
    (f / "recall.csv").write_text(text, encoding="utf-8")
    rep = V.Report()
    V.check_recall(f, rep)
    assert rep.drift and "tiny/" in rep.drift[0]


def test_recall_csv_without_raw_rows_is_not_checkable_not_passed(tmp_path):
    f = _recall_folder(tmp_path)
    (f / "recall.jsonl").unlink()
    rep = V.Report()
    V.check_recall(f, rep)
    assert rep.checked == [] and "no recall.jsonl" in rep.not_checkable[0]


def test_env_without_bootstrap_seed_is_not_checkable(tmp_path):
    f = _recall_folder(tmp_path)
    (f / "env.json").write_text("{}", encoding="utf-8")
    rep = V.Report()
    V.check_recall(f, rep)
    assert rep.checked == [] and "bootstrap" in rep.not_checkable[0]
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_verify.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'rlsproof.verify'`.

- [ ] **Step 3: Implement**

```python
"""make verify-results: recompute results tables from raw rows, re-render docs, check results/ links.

python -m rlsproof.verify check    # exit 0 clean, 1 drift, 4 unreadable input (CLAUDE.md §9)
python -m rlsproof.verify render   # write docs/*.md from docs/*.src.md, and docs/charts/*.svg

Recomputes with the writers' own functions, so a check cannot disagree with how a file was written.
A file that cannot be recomputed is reported as not checkable, never as passed.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rlsproof.recall import read_csv, summarize

ROOT = Path(__file__).resolve().parent.parent
TOL = 1e-12   # same functions, same seed: anything above float noise is drift


@dataclass
class Report:
    checked: list[str] = field(default_factory=list)
    drift: list[str] = field(default_factory=list)
    not_checkable: list[str] = field(default_factory=list)


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return math.isclose(float(a), float(b), rel_tol=TOL, abs_tol=TOL)
    return bool(a == b)


def _rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return p.as_posix()


def check_recall(folder: Path, rep: Report) -> None:
    """recall.csv against summarize(recall.jsonl). rows and index_used are run metadata, read from the csv."""
    csv_path = folder / "recall.csv"
    if not csv_path.exists():
        return
    name = _rel(csv_path)
    raw = folder / "recall.jsonl"
    if not raw.exists():
        rep.not_checkable.append(f"{name}: no recall.jsonl")
        return
    env = json.loads((folder / "env.json").read_text(encoding="utf-8")).get("recall", {})
    if "bootstrap_seed" not in env or "bootstrap_resamples" not in env:
        rep.not_checkable.append(f"{name}: env.json has no recall bootstrap seed and resamples")
        return
    committed = {(c["tenant"], c["setting"]): c for c in read_csv(csv_path)}
    rows = [json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines() if line.strip()]
    tenant_rows = {t: int(c["rows"]) for (t, _), c in committed.items()}
    index_used = {k: c["index_used"] == "yes" for k, c in committed.items()}
    fresh = {(c["tenant"], c["setting"]): c for c in
             summarize(rows, tenant_rows, index_used, int(env["bootstrap_seed"]), int(env["bootstrap_resamples"]))}
    for t, s in sorted(fresh.keys() ^ committed.keys()):
        rep.drift.append(f"{name}: {t}/{s} in only one of recall.csv and recall.jsonl")
    for t, s in sorted(fresh.keys() & committed.keys()):
        for col, v in fresh[(t, s)].items():
            if not _close(v, committed[(t, s)][col]):
                rep.drift.append(f"{name}: {t}/{s} {col} {committed[(t, s)][col]!r} != recomputed {v!r}")
    rep.checked.append(name)
```

- [ ] **Step 4: Run tests, then lint**

Run: `uv run pytest tests/test_verify.py -v` → 4 passed. Then `make lint` → exit 0.

- [ ] **Step 5: Check against the real study** (evidence only, nothing to commit)

Run: `uv run python -c "from pathlib import Path; from rlsproof import verify as V; r=V.Report(); V.check_recall(Path('results/2026-12-17-69b2468'), r); print(r)"`
Expected: `checked` has one entry, `drift == []`. If drift appears, stop and use `superpowers:systematic-debugging`: either the writer changed after the run (then that folder becomes `not checkable` with the reason) or the committed file is wrong. Do not loosen `TOL`.

- [ ] **Step 6: Commit**

```bash
git add rlsproof/verify.py tests/test_verify.py
git commit -m "feat(verify): recompute recall.csv from recall.jsonl"
```

---

### Task 2: `check_bound` (leak bound per cell and its Markdown table)

**Files:**
- Modify: `rlsproof/verify.py`
- Test: `tests/test_verify.py`

**Interfaces:**
- Consumes: `rlsproof.probes.bound(leaks: int, n: int) -> dict` (the writer's rule; `n = clean + leak`, `rlsproof/probes.py:353`), `rlsproof.run._pct(x: float) -> str`, `Report`, `_close`, `_rel`.
- Produces: `check_bound(json_path: Path, rep: Report) -> None`; `_md_table(md: str, header_has: str) -> list[dict[str, str]]`.

Rules: a report JSON is a `*.json` with a sibling `*.md` and a top-level `"variant"` key (Task 4 selects them). No `leak_bound.per_cell` → not checkable. For each `per_cell` entry `path@transport`: `n == clean + leak`; `upper_95` equals `bound(leak, n)["upper_95"]`; the Markdown row with that path and transport shows `N`, `leaks` and `95% upper bound` equal to `n`, `leak` and `_pct(upper)` (or `n/a`). A missing row is drift.

- [ ] **Step 1: Write the failing tests**

```python
def _bound_folder(tmp_path: Path, upper: float | None = None, md_bound: str | None = None) -> Path:
    from rlsproof.probes import bound
    from rlsproof.run import _pct
    b = bound(0, 300)
    cell = {"clean": 300, "leak": 0, "denied": 1, "invalid": 0, "gone": 2, "sent": 303, "short": False,
            "state": "probed", **b}
    if upper is not None:
        cell["upper_95"] = upper
    (tmp_path / "fixed.json").write_text(json.dumps(
        {"variant": "fixed", "leak_bound": {"probes_per_path": 300, "per_cell": {"rpc:public.match_sections@sql": cell}}}),
        encoding="utf-8")
    shown = md_bound or _pct(b["upper_95"])
    (tmp_path / "fixed.md").write_text(
        "| path | transport | state | sent | N | clean | leaks | denied | invalid | gone | 95% upper bound |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|\n"
        f"| rpc:public.match_sections | sql | probed | 303 | 300 | 300 | 0 | 1 | 0 | 2 | {shown} |\n", encoding="utf-8")
    return tmp_path / "fixed.json"


def test_bound_matching_json_and_table_passes(tmp_path):
    rep = V.Report()
    V.check_bound(_bound_folder(tmp_path), rep)
    assert rep.drift == [] and len(rep.checked) == 1


def test_bound_in_json_that_does_not_follow_the_rule_is_drift(tmp_path):
    rep = V.Report()
    V.check_bound(_bound_folder(tmp_path, upper=0.003), rep)
    assert any("upper_95" in d for d in rep.drift)


def test_bound_shown_in_markdown_that_differs_is_drift(tmp_path):
    rep = V.Report()
    V.check_bound(_bound_folder(tmp_path, md_bound="0.50%"), rep)
    assert any("95% upper bound" in d for d in rep.drift)


def test_report_without_per_cell_is_not_checkable(tmp_path):
    (tmp_path / "fixed.json").write_text(json.dumps({"variant": "fixed", "leak_bound": {}}), encoding="utf-8")
    (tmp_path / "fixed.md").write_text("", encoding="utf-8")
    rep = V.Report()
    V.check_bound(tmp_path / "fixed.json", rep)
    assert rep.checked == [] and "per_cell" in rep.not_checkable[0]
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_verify.py -k bound -v` → FAIL, `AttributeError: module 'rlsproof.verify' has no attribute 'check_bound'`.

- [ ] **Step 3: Implement** (add `from rlsproof.probes import bound` and `from rlsproof.run import _pct` to the imports)

```python
def _md_table(md: str, header_has: str) -> list[dict[str, str]]:
    """Rows of the first Markdown table whose header line contains header_has."""
    lines = md.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("|") and header_has in line:
            head = [c.strip() for c in line.strip().strip("|").split("|")]
            out = []
            for row in lines[i + 2:]:
                if not row.startswith("|"):
                    break
                out.append(dict(zip(head, (c.strip() for c in row.strip().strip("|").split("|")), strict=False)))
            return out
    return []


def check_bound(json_path: Path, rep: Report) -> None:
    name = _rel(json_path)
    md_name = name.removesuffix(".json") + ".md"
    report = json.loads(json_path.read_text(encoding="utf-8"))
    per_cell = (report.get("leak_bound") or {}).get("per_cell")
    if per_cell is None:
        rep.not_checkable.append(f"{name}: no leak_bound.per_cell (written before week 3)")
        return
    rows = {(r.get("path"), r.get("transport")): r
            for r in _md_table(json_path.with_suffix(".md").read_text(encoding="utf-8"), "95% upper bound")}
    for key, v in per_cell.items():
        path, transport = key.rsplit("@", 1)
        n, leak = v["n"], v["leak"]
        if n != v["clean"] + leak:
            rep.drift.append(f"{name}: {key} n {n} != clean {v['clean']} + leak {leak}")
        want = bound(leak, n)["upper_95"]
        if (want is None) != (v["upper_95"] is None) or (want is not None and not _close(want, v["upper_95"])):
            rep.drift.append(f"{name}: {key} upper_95 {v['upper_95']!r} != recomputed {want!r}")
        row = rows.get((path, transport))
        if row is None:
            rep.drift.append(f"{md_name}: no table row for {key}")
            continue
        shown = "n/a" if want is None else _pct(want)
        for col, val in (("N", str(n)), ("leaks", str(leak)), ("95% upper bound", shown)):
            if row.get(col) != val:
                rep.drift.append(f"{md_name}: {key} {col} {row.get(col)!r} != {val!r}")
    rep.checked.append(name)
```

- [ ] **Step 4: Run tests and lint**

Run: `uv run pytest tests/test_verify.py -v` → all pass. `make lint` → exit 0.

- [ ] **Step 5: Check one leaking and two clean real reports**

Run: `uv run python -c "from pathlib import Path; from rlsproof import verify as V; r=V.Report(); [V.check_bound(Path(f'results/2026-12-17-b8a2fb2/{v}.json'), r) for v in ('fixed','F01','F01-twin')]; print(r)"`
Expected: 3 checked, `drift == []`.

- [ ] **Step 6: Commit**

```bash
git add rlsproof/verify.py tests/test_verify.py
git commit -m "feat(verify): recompute leak bounds and their report tables"
```

---

### Task 3: `check_tolerance` (calibration `tolerance.csv` and `gate.csv`)

**Files:**
- Modify: `rlsproof/verify.py`, `rlsproof/recall_agree.py` (signature only)
- Test: `tests/test_verify.py`

**Interfaces:**
- Consumes: `rlsproof.recall_agree.calibrate(runs, builds=1) -> list[dict]`, `gate_counts(runs) -> list[dict]`, `write_tolerance`, `write_gate`; `rlsproof.recall.read_csv`, `R.CSV_FIELDS`.
- Produces: `check_tolerance(tol_path: Path, rep: Report) -> None`, `_build_dirs(tol_path: Path) -> list[Path]`, `_compare_rows(name, committed, fresh, key_cols, rep) -> None`.

Build list: if `builds.txt` sits next to `tolerance.csv` (Task 7 writes it), the builds are its lines (repo-relative paths). Otherwise they are the `runN` folders next to it, sorted by N. Only the columns in the committed file are compared (week 7a files have no `builds` column).

- [ ] **Step 1: Write the failing tests**

```python
from rlsproof import recall_agree as A


def _cal_folder(tmp_path: Path) -> Path:
    cal = tmp_path / "calibration"
    for i, mean in enumerate((0.95, 0.96, 0.97), start=1):
        d = cal / f"run{i}"
        d.mkdir(parents=True)
        R.write_csv(d / "recall.csv", [{**dict.fromkeys(R.CSV_FIELDS, 0.0), "tenant": "tiny", "rows": 197,
                    "setting": "iterative", "queries": 200, "mean_recall": mean, "full_lo": 0.95,
                    "index_used": "", "gated": "yes"}])
    runs = [R.read_csv(cal / f"run{i}" / "recall.csv") for i in (1, 2, 3)]
    A.write_tolerance(cal / "tolerance.csv", A.calibrate(runs))
    A.write_gate(cal / "gate.csv", A.gate_counts(runs))
    return cal / "tolerance.csv"


def test_tolerance_matching_its_runs_passes(tmp_path):
    rep = V.Report()
    V.check_tolerance(_cal_folder(tmp_path), rep)
    assert rep.drift == [] and len(rep.checked) == 2      # tolerance.csv and gate.csv


def test_edited_tolerance_is_drift(tmp_path):
    tol = _cal_folder(tmp_path)
    head, row = tol.read_text(encoding="utf-8").splitlines()
    cols = row.split(",")
    cols[head.split(",").index("tolerance")] = "0.5"
    tol.write_text(head + "\n" + ",".join(cols) + "\n", encoding="utf-8")
    rep = V.Report()
    V.check_tolerance(tol, rep)
    assert any("tolerance" in d for d in rep.drift)


def test_edited_gate_count_is_drift(tmp_path):
    tol = _cal_folder(tmp_path)
    (tol.parent / "gate.csv").write_text("tenant,builds,passes\ntiny,3,0\n", encoding="utf-8")
    rep = V.Report()
    V.check_tolerance(tol, rep)
    assert any("gate.csv" in d for d in rep.drift)
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_verify.py -k "tolerance or gate" -v` → FAIL (`no attribute 'check_tolerance'`).

- [ ] **Step 3: Implement** (add `import csv`, `import re` and `from rlsproof import recall_agree` to the imports)

In `rlsproof/recall_agree.py`, only add the parameter (Task 7 uses it):

```python
def calibrate(runs: list[list[dict[str, Any]]], builds: int = 1) -> list[dict[str, Any]]:
```

In `rlsproof/verify.py`:

```python
def _build_dirs(tol_path: Path) -> list[Path]:
    listed = tol_path.parent / "builds.txt"
    if listed.exists():
        return [ROOT / line.strip() for line in listed.read_text(encoding="utf-8").splitlines() if line.strip()]
    runs = [d for d in tol_path.parent.iterdir() if d.is_dir() and re.fullmatch(r"run\d+", d.name)]
    return sorted(runs, key=lambda d: int(d.name[3:]))


def _compare_rows(name: str, committed: list[dict[str, str]], fresh: list[dict[str, Any]],
                  key_cols: tuple[str, ...], rep: Report) -> None:
    c = {tuple(r[k] for k in key_cols): r for r in committed}
    f = {tuple(str(r[k]) for k in key_cols): r for r in fresh}
    for k in sorted(c.keys() ^ f.keys()):
        rep.drift.append(f"{name}: {'/'.join(k)} in only one of the file and the recompute")
    for k in sorted(c.keys() & f.keys()):
        for col, val in c[k].items():
            want = f[k][col]
            ok = _close(float(val), float(want)) if isinstance(want, float) else str(want) == val
            if not ok:
                rep.drift.append(f"{name}: {'/'.join(k)} {col} {val!r} != recomputed {want!r}")


def check_tolerance(tol_path: Path, rep: Report) -> None:
    builds = _build_dirs(tol_path)
    missing = [b for b in builds if not (b / "recall.csv").exists()]
    if missing or not builds:
        rep.not_checkable.append(f"{_rel(tol_path)}: build folders missing: {[_rel(b) for b in missing] or 'none found'}")
        return
    runs = [read_csv(b / "recall.csv") for b in builds]
    with tol_path.open(newline="", encoding="utf-8") as fh:
        committed = list(csv.DictReader(fh))
    b_count = int(committed[0].get("builds") or 1) if committed else 1
    _compare_rows(_rel(tol_path), committed, recall_agree.calibrate(runs, b_count), ("tenant", "setting"), rep)
    rep.checked.append(_rel(tol_path))
    gate = tol_path.parent / "gate.csv"
    if gate.exists():
        with gate.open(newline="", encoding="utf-8") as fh:
            _compare_rows(_rel(gate), list(csv.DictReader(fh)), recall_agree.gate_counts(runs), ("tenant",), rep)
        rep.checked.append(_rel(gate))
```

- [ ] **Step 4: Run tests and lint**

Run: `uv run pytest tests/test_verify.py tests/test_recall_agree.py -v` → all pass. `make lint` → exit 0.

- [ ] **Step 5: Real calibrations**

Run: `uv run python -c "from pathlib import Path; from rlsproof import verify as V; r=V.Report(); [V.check_tolerance(Path(p), r) for p in ('results/2026-12-17-69b2468/calibration/tolerance.csv','results/2026-12-17-69b2468-attempt1/calibration/tolerance.csv')]; print(r)"`
Expected: 4 checked, no drift.

- [ ] **Step 6: Commit**

```bash
git add rlsproof/verify.py rlsproof/recall_agree.py tests/test_verify.py
git commit -m "feat(verify): recompute calibration tolerance and gate counts"
```

---

### Task 4: `check_links`, the `check` CLI, `make verify-results`, CI job

**Files:**
- Modify: `rlsproof/verify.py`, `Makefile` (the `verify-results` stub, currently lines 76-77), `.github/workflows/ci.yml` (new job after `lint`)
- Test: `tests/test_verify.py`

**Interfaces:**
- Produces: `check_links(doc: Path, rep: Report) -> None`; `check_all(root: Path = ROOT) -> Report`; `main(argv: list[str] | None = None) -> None` (exits 0/1/4); stubs `check_docs(root, rep)` and `render_all(root, write) -> dict[Path, str]` that Task 5 replaces.
- `check_all` walks every folder under `results/` except `legacy-v0.1`: `check_recall` on each; `check_bound` on each `*.json` that has a sibling `.md` and a top-level `"variant"`; `check_tolerance` on each `tolerance.csv`. `legacy-v0.1` is frozen: only `check_links` on its `README.md`. Then `check_links` on `README.md`, `SECURITY.md` and `docs/**/*.md` minus `docs/superpowers/` and `*.src.md`; then `check_docs`.

- [ ] **Step 1: Write the failing tests**

```python
def test_broken_results_link_is_drift(tmp_path):
    (tmp_path / "results" / "x").mkdir(parents=True)
    (tmp_path / "results" / "x" / "a.md").write_text("", encoding="utf-8")
    doc = tmp_path / "docs" / "d.md"
    doc.parent.mkdir()
    doc.write_text("[ok](../results/x/a.md) [bad](../results/x/b.md) [web](https://e.com/results/z)", encoding="utf-8")
    rep = V.Report()
    V.check_links(doc, rep)
    assert len(rep.drift) == 1 and "results/x/b.md" in rep.drift[0]


def test_main_exit_codes(monkeypatch):
    monkeypatch.setattr(V, "check_all", lambda root=V.ROOT: V.Report(checked=["a"]))
    with pytest.raises(SystemExit) as e:
        V.main(["check"])
    assert e.value.code == 0
    monkeypatch.setattr(V, "check_all", lambda root=V.ROOT: V.Report(drift=["x"]))
    with pytest.raises(SystemExit) as e:
        V.main(["check"])
    assert e.value.code == 1

    def boom(root=V.ROOT):
        raise ValueError("malformed")
    monkeypatch.setattr(V, "check_all", boom)
    with pytest.raises(SystemExit) as e:
        V.main(["check"])
    assert e.value.code == 4


def test_unknown_command_exits_4():
    with pytest.raises(SystemExit) as e:
        V.main(["nope"])
    assert e.value.code == 4
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_verify.py -k "link or exit" -v` → FAIL.

- [ ] **Step 3: Implement** (add `import argparse`, `import sys`)

```python
LINK = re.compile(r"\]\(([^)\s]*results/[^)\s]*)\)")


def check_links(doc: Path, rep: Report) -> None:
    for target in LINK.findall(doc.read_text(encoding="utf-8")):
        if "://" in target:
            continue
        if not (doc.parent / target.split("#", 1)[0]).resolve().exists():
            rep.drift.append(f"{_rel(doc)}: link to {target} does not resolve")
    rep.checked.append(_rel(doc))


def check_docs(root: Path, rep: Report) -> None:
    """Rendered docs and charts against their sources (Task 5)."""


def render_all(root: Path, write: bool) -> dict[Path, str]:
    """Rendered docs and charts (Task 5)."""
    return {}


def _docs(root: Path) -> list[Path]:
    docs = [root / "README.md", root / "SECURITY.md"]
    docs += [p for p in sorted((root / "docs").rglob("*.md"))
             if "superpowers" not in p.parts and not p.name.endswith(".src.md")]
    return [d for d in docs if d.exists()]


def _is_report(j: Path) -> bool:
    if not j.with_suffix(".md").exists():
        return False
    data = json.loads(j.read_text(encoding="utf-8"))
    return isinstance(data, dict) and "variant" in data


def check_all(root: Path = ROOT) -> Report:
    rep = Report()
    results = root / "results"
    for folder in sorted(p for p in results.rglob("*") if p.is_dir() and "legacy-v0.1" not in p.parts):
        check_recall(folder, rep)
        for j in sorted(folder.glob("*.json")):
            if _is_report(j):
                check_bound(j, rep)
        if (folder / "tolerance.csv").exists():
            check_tolerance(folder / "tolerance.csv", rep)
    check_links(results / "legacy-v0.1" / "README.md", rep)
    for d in _docs(root):
        check_links(d, rep)
    check_docs(root, rep)
    return rep


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("cmd", choices=["check", "render"])
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        sys.exit(4 if e.code else 0)
    try:
        if args.cmd == "render":
            for path in render_all(ROOT, write=True):
                print(_rel(path))
            sys.exit(0)
        rep = check_all()
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001 - unreadable input is never "clean"
        print(f"verify-results: cannot check: {e}", file=sys.stderr)
        sys.exit(4)
    for line in rep.not_checkable:
        print(f"not checkable: {line}")
    for line in rep.drift:
        print(f"DRIFT {line}")
    print(f"checked {len(rep.checked)}, drift {len(rep.drift)}, not checkable {len(rep.not_checkable)}")
    sys.exit(1 if rep.drift else 0)


if __name__ == "__main__":
    main()
```

`Makefile` (replace the stub):

```make
# Recompute results tables from raw rows, re-render docs, check results/ links. No database, no LLM.
verify-results:
	$(PY) -m rlsproof.verify check
```

`.github/workflows/ci.yml`, new job after `lint` (same pinned actions as `lint`):

```yaml
  verify-results:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
      - run: uv sync --locked
      - run: make verify-results
```

- [ ] **Step 4: Run tests and lint**

Run: `uv run pytest tests/test_verify.py -v` → all pass; `make lint` → exit 0 (actionlint runs in CI only).

- [ ] **Step 5: Run on the real repo**

Run: `make verify-results; echo "exit $?"`
Expected: `not checkable` lines (at least the 23 folders without `per_cell`), then the summary line, exit 0. Every `DRIFT` line is a real finding: fix what is wrong, never the check. A broken link in README or docs is fixed by pointing it at the file that exists. A drifting results file is **never** edited by hand: re-run its command, or record the folder as not checkable with the reason and tell the user. Paste the summary line into the task report.

- [ ] **Step 6: Commit**

```bash
git add rlsproof/verify.py tests/test_verify.py Makefile .github/workflows/ci.yml
git commit -m "feat(verify): make verify-results checks results and links; CI job"
```

Commit link fixes separately: `git commit -m "docs: fix results links found by verify-results"`.

---

### Task 5: placeholder renderer, `render` CLI, `check_docs`

**Files:**
- Modify: `rlsproof/verify.py`
- Create: `.gitattributes` (or modify if it exists)
- Test: `tests/test_verify.py`

**Interfaces:**
- Produces: `resolve(root: Path, path: str, selector: str, column: str) -> Any`; `render_text(src: str, out_path: Path, root: Path) -> str`; `render_all(root: Path, write: bool) -> dict[Path, str]` (output path → content, docs and charts); `render_charts(root: Path) -> dict[Path, str]` (stub until Task 6); `check_docs(root: Path, rep: Report) -> None`.
- Placeholder: `{{<path> | <selector> | <column> | <format>[ !nolink]}}`. CSV: selector `k=v k=v`, exactly one row. JSON: selector is a dotted path, numeric parts index lists, column empty (Task 10 adds a bracket form). Format is a Python format spec (`.1%`, `d`, `.2f`) or empty for `str(value)`; CSV strings are converted with `float()` (or `int()` for `d`).
- Sources rendered: every `docs/*.src.md` → `docs/<name>.md`.

- [ ] **Step 1: Write the failing tests**

```python
def _root(tmp_path: Path) -> Path:
    (tmp_path / "results" / "r").mkdir(parents=True)
    (tmp_path / "results" / "r" / "recall.csv").write_text(
        "tenant,setting,full_rate\nlarge,iterative,0.935\nlarge,ef40,0.5\nsmall,ef40,0.5\n", encoding="utf-8")
    (tmp_path / "results" / "r" / "fixed.json").write_text(
        json.dumps({"leak_bound": {"probes_per_path": 300, "per_cell": [{"n": 7}]}}), encoding="utf-8")
    (tmp_path / "docs").mkdir()
    return tmp_path


def test_csv_placeholder_renders_value_and_relative_link(tmp_path):
    root = _root(tmp_path)
    out = V.render_text("Full: {{results/r/recall.csv | tenant=large setting=iterative | full_rate | .1%}}.",
                        root / "docs" / "w.md", root)
    assert out == "Full: [93.5%](../results/r/recall.csv)."


def test_json_placeholder_and_nolink(tmp_path):
    root = _root(tmp_path)
    out = V.render_text("{{results/r/fixed.json | leak_bound.per_cell.0.n | | d !nolink}}", root / "docs" / "w.md", root)
    assert out == "7"


@pytest.mark.parametrize("sel", ["tenant=tiny", "setting=ef40"])
def test_selector_matching_zero_or_two_rows_is_an_error(tmp_path, sel):
    root = _root(tmp_path)
    with pytest.raises(ValueError, match="row"):
        V.render_text(f"{{{{results/r/recall.csv | {sel} | full_rate | .1%}}}}", root / "docs" / "w.md", root)


def test_placeholder_with_wrong_field_count_is_an_error(tmp_path):
    root = _root(tmp_path)
    with pytest.raises(ValueError, match="4 fields"):
        V.render_text("{{results/r/recall.csv | tenant=large}}", root / "docs" / "w.md", root)


def test_hand_edited_rendered_doc_is_drift(tmp_path):
    root = _root(tmp_path)
    (root / "docs" / "w.src.md").write_text(
        "{{results/r/recall.csv | tenant=large setting=iterative | full_rate | .1%}}", encoding="utf-8")
    V.render_all(root, write=True)
    rep = V.Report()
    V.check_docs(root, rep)
    assert rep.drift == []
    (root / "docs" / "w.md").write_text("[99.0%](../results/r/recall.csv)", encoding="utf-8")
    rep = V.Report()
    V.check_docs(root, rep)
    assert rep.drift and "docs/w.md" in rep.drift[0]
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_verify.py -k "placeholder or selector or rendered" -v` → FAIL.

- [ ] **Step 3: Implement** (replace the Task 4 stubs of `check_docs` and `render_all`; add `import os`)

```python
PLACEHOLDER = re.compile(r"\{\{(.+?)\}\}")


def resolve(root: Path, path: str, selector: str, column: str) -> Any:
    src = root / path
    if src.suffix == ".csv":
        want = dict(part.split("=", 1) for part in selector.split())
        with src.open(newline="", encoding="utf-8") as fh:
            rows = [r for r in csv.DictReader(fh) if all(r.get(k) == v for k, v in want.items())]
        if len(rows) != 1:
            raise ValueError(f"{path} | {selector}: matches {len(rows)} rows, needs exactly 1 row")
        if column not in rows[0]:
            raise ValueError(f"{path}: no column {column!r}")
        return rows[0][column]
    value: Any = json.loads(src.read_text(encoding="utf-8"))
    for part in selector.split("."):
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def _fmt(value: Any, spec: str) -> str:
    if not spec:
        return str(value)
    if isinstance(value, str) and spec[-1] in "%fegd":
        value = int(value) if spec[-1] == "d" else float(value)
    return format(value, spec)


def render_text(src: str, out_path: Path, root: Path) -> str:
    def one(m: re.Match[str]) -> str:
        parts = [p.strip() for p in m.group(1).split("|")]
        if len(parts) != 4:
            raise ValueError(f"placeholder needs 4 fields: {m.group(0)}")
        path, selector, column, spec = parts
        nolink = spec.endswith("!nolink")
        spec = spec.removesuffix("!nolink").strip()
        text = _fmt(resolve(root, path, selector, column), spec)
        if nolink:
            return text
        return f"[{text}]({Path(os.path.relpath(root / path, out_path.parent)).as_posix()})"
    return PLACEHOLDER.sub(one, src)


def render_charts(root: Path) -> dict[Path, str]:
    """Charts (Task 6)."""
    return {}


def render_all(root: Path, write: bool) -> dict[Path, str]:
    out: dict[Path, str] = {}
    for src in sorted((root / "docs").glob("*.src.md")):
        target = src.with_name(src.name.removesuffix(".src.md") + ".md")
        out[target] = render_text(src.read_text(encoding="utf-8"), target, root)
    out.update(render_charts(root))
    if write:
        for path, text in out.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    return out


def check_docs(root: Path, rep: Report) -> None:
    for path, text in render_all(root, write=False).items():
        on_disk = path.read_bytes().decode("utf-8") if path.exists() else None
        if on_disk != text:
            rep.drift.append(f"{_rel(path)}: differs from its source; run python -m rlsproof.verify render")
        rep.checked.append(_rel(path))
```

`.gitattributes` lines (rendered files are written with `\n`; a CRLF checkout would otherwise be drift):

```
docs/*.md text eol=lf
docs/charts/*.svg text eol=lf
```

- [ ] **Step 4: Run tests and lint**

Run: `uv run pytest tests/test_verify.py -v` → all pass. `make lint` → exit 0. `make verify-results` → exit 0 (no `.src.md` yet).

- [ ] **Step 5: Commit**

```bash
git add rlsproof/verify.py tests/test_verify.py .gitattributes
git commit -m "feat(verify): render docs from results placeholders and check them"
```

---

### Task 6: charts (`rlsproof/charts.py`)

**Files:**
- Create: `rlsproof/charts.py`, `tests/test_charts.py`, `docs/charts/recall-full-rate.svg`, `docs/charts/baseline-coverage.svg` (rendered)
- Modify: `rlsproof/verify.py` (`render_charts`)

**Interfaces:**
- Consumes: `rlsproof.recall.read_csv`, `rlsproof.recall.GATE_FLOOR`.
- Produces: `recall_chart(cells: list[dict[str, Any]], source: str) -> str`; `coverage_chart(rows: list[dict[str, str]], source: str) -> str`; `render_charts(root)` returns `{root/"docs/charts/recall-full-rate.svg": …, root/"docs/charts/baseline-coverage.svg": …}`, or `{}` when the sources are absent (temp roots in tests).
- Sources (fixed): `results/2026-12-17-69b2468/recall.csv` (week 7a run A) and `results/2026-12-16-e9fd7ff/baselines/grid.csv` (columns `flaw,form,tool,cell`).

Before writing code, load the `dataviz` skill (Skill tool) and take its palette and mark rules. The code uses neutral placeholders `#4C6EF5` (bars), `#868E96` (whiskers, axis), `#E03131` (gate line); replace them with the skill's validated values. List the `cell` values first and give each its own fill and a legend:

```bash
uv run python -c "import csv;print(sorted({r['cell'] for r in csv.DictReader(open('results/2026-12-16-e9fd7ff/baselines/grid.csv'))}))"
```

- [ ] **Step 1: Write the failing tests**

```python
"""Charts for the write-up are plain SVG built from results files (week 9 spec §2, D4)."""
import xml.etree.ElementTree as ET

from rlsproof import charts as C
from rlsproof import verify as V

NS = "{http://www.w3.org/2000/svg}"


def _cell(t, s, full, lo, hi):
    return {"tenant": t, "setting": s, "full_rate": full, "full_lo": lo, "full_hi": hi}


def test_recall_chart_is_valid_svg_with_title_desc_source_and_one_bar_per_cell():
    cells = [_cell("tiny", "ef40", 0.0, 0.0, 0.02), _cell("tiny", "iterative", 0.7, 0.63, 0.76)]
    svg = C.recall_chart(cells, "results/x/recall.csv")
    root = ET.fromstring(svg)
    assert root.find(f"{NS}title") is not None and root.find(f"{NS}desc") is not None
    assert "results/x/recall.csv" in svg
    assert len(root.findall(f".//{NS}rect[@class='bar']")) == 2
    assert 'class="gate"' in svg


def test_recall_chart_is_deterministic():
    cells = [_cell("tiny", "iterative", 0.7, 0.63, 0.76)]
    assert C.recall_chart(cells, "s") == C.recall_chart(cells, "s")


def test_coverage_chart_has_one_mark_per_flaw_and_tool():
    rows = [{"flaw": "F01", "form": "F01", "tool": "splinter", "cell": "caught"},
            {"flaw": "F01", "form": "F01", "tool": "rlsgrid", "cell": "inapplicable"}]
    root = ET.fromstring(C.coverage_chart(rows, "results/y/grid.csv"))
    assert len(root.findall(f".//{NS}rect[@class='mark']")) == 2


def test_charts_skipped_when_sources_absent(tmp_path):
    assert V.render_charts(tmp_path) == {}
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_charts.py -v` → FAIL (`No module named 'rlsproof.charts'`).

- [ ] **Step 3: Implement**

```python
"""SVG charts for docs/writeup.md, built from results files (week 9 spec §2). No plotting dependency."""
from __future__ import annotations

from html import escape
from typing import Any

from rlsproof.recall import GATE_FLOOR

BAR, MUTED, GATE = "#4C6EF5", "#868E96", "#E03131"   # replace with the dataviz palette
CELL_FILL = {"caught": BAR, "none": "#FFFFFF", "inapplicable": "#E9ECEF"}   # one entry per grid.csv cell value


def _svg(w: int, h: int, title: str, desc: str, source: str, body: list[str]) -> str:
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
        'font-family="system-ui, sans-serif" font-size="12">',
        f"<title>{escape(title)}</title>", f"<desc>{escape(desc)}</desc>",
        f"<!-- source: {escape(source)} -->", *body, "</svg>", ""])


def _x(v: float, left: int, width: int) -> float:
    return left + float(v) * width


def recall_chart(cells: list[dict[str, Any]], source: str) -> str:
    """Full-recall rate per tenant and setting, Wilson 95% whiskers, the gate floor as a dashed line."""
    cells = sorted(cells, key=lambda c: (c["tenant"], c["setting"]))
    left, top, bar_h, gap, width = 170, 20, 14, 6, 360
    h = top + len(cells) * (bar_h + gap) + 30
    body: list[str] = []
    for i, c in enumerate(cells):
        y = top + i * (bar_h + gap)
        mid = y + bar_h / 2
        body += [
            f'<text x="{left - 6}" y="{y + bar_h - 3}" text-anchor="end">{escape(c["tenant"])} / {escape(c["setting"])}</text>',
            f'<rect class="bar" x="{left}" y="{y}" width="{_x(c["full_rate"], left, width) - left:.1f}" '
            f'height="{bar_h}" fill="{BAR}"/>',
            f'<line class="ci" x1="{_x(c["full_lo"], left, width):.1f}" x2="{_x(c["full_hi"], left, width):.1f}" '
            f'y1="{mid}" y2="{mid}" stroke="{MUTED}" stroke-width="2"/>']
    gx = _x(GATE_FLOOR, left, width)
    body += [f'<line class="gate" x1="{gx:.1f}" x2="{gx:.1f}" y1="{top - 6}" y2="{h - 24}" stroke="{GATE}" '
             'stroke-dasharray="4 3"/>',
             f'<text x="{gx:.1f}" y="{h - 10}" text-anchor="middle" fill="{GATE}">gate {GATE_FLOOR:.2f}</text>',
             f'<text x="{left}" y="{h - 10}" fill="{MUTED}">0</text>',
             f'<text x="{left + width}" y="{h - 10}" text-anchor="end" fill="{MUTED}">1</text>']
    return _svg(left + width + 20, h, "Full recall@10 per tenant and setting",
                "Share of queries per cell whose true top 10 were all returned, with Wilson 95% intervals. "
                f"The dashed line is the CI gate floor {GATE_FLOOR}.", source, body)


def coverage_chart(rows: list[dict[str, str]], source: str) -> str:
    """One square per (flaw form, tool): caught, not caught, or the tool could not run that check."""
    forms = sorted({r["form"] for r in rows})
    tools = sorted({r["tool"] for r in rows})
    left, top, size, step = 90, 40, 18, 58
    body = [f'<text x="{left + j * step + size / 2}" y="{top - 10}" text-anchor="middle">{escape(t)}</text>'
            for j, t in enumerate(tools)]
    for r in rows:
        i, j = forms.index(r["form"]), tools.index(r["tool"])
        body.append(f'<rect class="mark" x="{left + j * step}" y="{top + i * (size + 4)}" width="{size}" height="{size}" '
                    f'fill="{CELL_FILL.get(r["cell"], "#FFFFFF")}" stroke="{MUTED}"><title>{escape(r["form"])} / '
                    f'{escape(r["tool"])}: {escape(r["cell"])}</title></rect>')
    body += [f'<text x="{left - 6}" y="{top + i * (size + 4) + size - 4}" text-anchor="end">{escape(f)}</text>'
             for i, f in enumerate(forms)]
    h = top + len(forms) * (size + 4) + 20
    return _svg(left + len(tools) * step + 20, h, "Baseline tools per planted flaw",
                "Filled: the tool reported a mapped finding. Empty: it did not. Grey: the tool could not run that "
                "check on this schema.", source, body)
```

In `rlsproof/verify.py`, replace the `render_charts` stub:

```python
RECALL_SRC = "results/2026-12-17-69b2468/recall.csv"
COVERAGE_SRC = "results/2026-12-16-e9fd7ff/baselines/grid.csv"


def render_charts(root: Path) -> dict[Path, str]:
    from rlsproof.charts import coverage_chart, recall_chart
    if not (root / RECALL_SRC).exists() or not (root / COVERAGE_SRC).exists():
        return {}
    cells = [c for c in read_csv(root / RECALL_SRC) if c["tenant"] != "all"]
    with (root / COVERAGE_SRC).open(newline="", encoding="utf-8") as fh:
        grid = list(csv.DictReader(fh))
    charts = root / "docs" / "charts"
    return {charts / "recall-full-rate.svg": recall_chart(cells, RECALL_SRC),
            charts / "baseline-coverage.svg": coverage_chart(grid, COVERAGE_SRC)}
```

- [ ] **Step 4: Run tests, render, look at the charts**

Run: `uv run pytest tests/test_charts.py tests/test_verify.py -v` → pass. `uv run python -m rlsproof.verify render` → prints the two SVG paths. Open both in a browser: labels readable, nothing clipped, legend present. `make lint` and `make verify-results` → exit 0.

- [ ] **Step 5: Commit**

```bash
git add rlsproof/charts.py rlsproof/verify.py tests/test_charts.py docs/charts/
git commit -m "feat(verify): recall and baseline coverage charts from results files"
```

---

### Task 7: `recall_agree --builds B` (pooled calibration, grouped compare)

**Files:**
- Modify: `rlsproof/recall_agree.py`
- Test: `tests/test_recall_agree.py`, `tests/test_verify.py`

**Interfaces:**
- `calibrate(runs, builds: int = 1)`: tolerance `max(SD_FACTOR * sd / math.sqrt(builds), 1 / (10 * q))`; rows gain `"builds": builds`. `TOL_FIELDS` gains `"builds"` at the end.
- `read_tolerance` returns `(tolerance, queries, runs, builds)` with `builds = int(row.get("builds") or 1)`. Update every unpack: `compare` (`tol, q, _, _ = …`), `gate_lines` (`for (t, s), (_, _, runs, _) in …`), and the tests' `TOL` dict (4-tuples ending in `1`).
- `mean_of_builds(builds: list[list[dict]]) -> list[dict]`: one cell per (tenant, setting) with `mean_recall` = fmean of the build means, `queries` (must be equal), `gated`, and `full_lo` = min over builds (display only). Raises `ValueError` if the builds' cell sets differ.
- `_builds_of(run: Path, b: int) -> list[list[dict]]`: reads `run/build*/recall.csv`; a count other than `b` raises `ValueError`.
- CLI: both subcommands get `--builds` (int, default 1). `calibrate --builds B --out tol.csv <build dirs…>` also writes `builds.txt` (repo-relative posix paths, one per line) next to `tol.csv`. `compare --builds B --tolerance tol.csv RUN_A RUN_B`: B > 1 means each run is a folder of `buildN/` folders; a tolerance row whose `builds` ≠ B raises; the gate is printed per run with `gate_counts` (`gate tiny: A passes 0/5 builds, B passes 1/5 builds`), not with `gate_lines`. `--builds 1` keeps today's behaviour exactly.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_recall_agree.py`; change `TOL` to 4-tuples)

```python
def test_pooled_tolerance_shrinks_with_sqrt_builds():
    runs = [[_c("tiny", "ef40", m)] for m in (0.90, 0.92, 0.94, 0.96)]
    one, five = A.calibrate(runs)[0], A.calibrate(runs, builds=5)[0]
    assert five["builds"] == 5
    assert math.isclose(five["tolerance"], one["tolerance"] / math.sqrt(5))


def test_pooled_tolerance_keeps_the_one_hit_floor():
    runs = [[_c("tiny", "ef40", 0.9)] for _ in range(4)]
    assert A.calibrate(runs, builds=5)[0]["tolerance"] == 1 / (10 * 200)


def test_mean_of_builds():
    builds = [[_c("tiny", "ef40", m)] for m in (0.90, 0.95, 1.0)]
    (cell,) = A.mean_of_builds(builds)
    assert math.isclose(cell["mean_recall"], 0.95) and cell["queries"] == 200


def test_mean_of_builds_rejects_different_cells():
    with pytest.raises(ValueError, match="cell"):
        A.mean_of_builds([[_c("tiny", "ef40", 0.9)], [_c("tiny", "ef200", 0.9)]])


def _write_run(root, name, n, mean=0.9):
    for i in range(1, n + 1):
        d = root / name / f"build{i}"
        d.mkdir(parents=True)
        R.write_csv(d / "recall.csv", [{**dict.fromkeys(R.CSV_FIELDS, 0.0), "tenant": "tiny", "rows": 1,
                    "setting": "iterative", "queries": 200, "mean_recall": mean, "full_lo": 0.95,
                    "index_used": "", "gated": "yes"}])


def _tol5(tmp_path):
    tol = tmp_path / "tolerance.csv"
    A.write_tolerance(tol, [{"tenant": "tiny", "setting": "iterative", "runs": 20, "queries": 200,
                             "mean_of_means": 0.9, "sd": 0.01, "tolerance": 0.02, "builds": 5}])
    return tol


def test_compare_builds_agree_exits_0(tmp_path):
    _write_run(tmp_path, "A", 5, 0.90)
    _write_run(tmp_path, "B", 5, 0.91)
    with pytest.raises(SystemExit) as e:
        A.main(["compare", "--builds", "5", "--tolerance", str(_tol5(tmp_path)), str(tmp_path / "A"), str(tmp_path / "B")])
    assert e.value.code == 0


def test_compare_with_wrong_build_count_exits_4(tmp_path):
    _write_run(tmp_path, "A", 5)
    _write_run(tmp_path, "B", 4)
    with pytest.raises(SystemExit) as e:
        A.main(["compare", "--builds", "5", "--tolerance", str(_tol5(tmp_path)), str(tmp_path / "A"), str(tmp_path / "B")])
    assert e.value.code == 4


def test_compare_with_tolerance_for_other_b_exits_4(tmp_path):
    _write_run(tmp_path, "A", 3)
    _write_run(tmp_path, "B", 3)
    with pytest.raises(SystemExit) as e:
        A.main(["compare", "--builds", "3", "--tolerance", str(_tol5(tmp_path)), str(tmp_path / "A"), str(tmp_path / "B")])
    assert e.value.code == 4
```

Append to `tests/test_verify.py`:

```python
def test_pooled_tolerance_from_builds_txt(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "ROOT", tmp_path)
    tol = _cal_folder(tmp_path)
    builds = [tol.parent / f"run{i}" for i in (1, 2, 3)]
    pooled = tmp_path / "agree"
    pooled.mkdir()
    (pooled / "builds.txt").write_text("".join(b.relative_to(tmp_path).as_posix() + "\n" for b in builds),
                                       encoding="utf-8")
    runs = [R.read_csv(b / "recall.csv") for b in builds]
    A.write_tolerance(pooled / "tolerance.csv", A.calibrate(runs, builds=5))
    rep = V.Report()
    V.check_tolerance(pooled / "tolerance.csv", rep)
    assert rep.drift == []
    text = (pooled / "tolerance.csv").read_text(encoding="utf-8").replace(",5\n", ",1\n")
    (pooled / "tolerance.csv").write_text(text, encoding="utf-8")
    rep = V.Report()
    V.check_tolerance(pooled / "tolerance.csv", rep)
    assert rep.drift
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_recall_agree.py tests/test_verify.py -v` → new tests FAIL.

- [ ] **Step 3: Implement** (in `rlsproof/recall_agree.py`)

```python
TOL_FIELDS = ["tenant", "setting", "runs", "queries", "mean_of_means", "sd", "tolerance", "builds"]

# in calibrate, the appended row becomes:
        out.append({"tenant": t, "setting": s, "runs": len(runs), "queries": q,
                    "mean_of_means": statistics.fmean(means), "sd": sd,
                    "tolerance": max(SD_FACTOR * sd / math.sqrt(builds), 1 / (10 * q)), "builds": builds})


def mean_of_builds(builds: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """A run of B builds: each cell's mean recall@10 is the mean of its B build means (week 9 spec §4)."""
    idx = [_index(b, f"build {i + 1}") for i, b in enumerate(builds)]
    if any(set(i) != set(idx[0]) for i in idx):
        raise ValueError("builds do not have the same cell set")
    out = []
    for key in sorted(idx[0]):
        cells = [i[key] for i in idx]
        if len({c["queries"] for c in cells}) != 1:
            raise ValueError(f"{key[0]}/{key[1]}: queries differ between builds")
        out.append({"tenant": key[0], "setting": key[1], "queries": cells[0]["queries"],
                    "gated": cells[0]["gated"], "mean_recall": statistics.fmean(c["mean_recall"] for c in cells),
                    "full_lo": min(c["full_lo"] for c in cells)})
    return out


def _builds_of(run: Path, b: int) -> list[list[dict[str, Any]]]:
    dirs = sorted((d for d in run.iterdir() if d.is_dir() and d.name.startswith("build")), key=lambda d: d.name)
    if len(dirs) != b:
        raise ValueError(f"{run}: {len(dirs)} build folders, --builds says {b}")
    return [read_csv(d / "recall.csv") for d in dirs]
```

`read_tolerance`: `out[key] = (tol, int(row["queries"]), int(row["runs"]), int(row.get("builds") or 1))` and the return type `dict[Key, tuple[float, int, int, int]]`; update `compare` and `gate_lines` signatures and unpacks to match.

`_parser`: add `cal.add_argument("--builds", type=int, default=1)` and `cmp_.add_argument("--builds", type=int, default=1)`.

`main`, `calibrate` branch: `rows = calibrate(runs, args.builds)`; when `args.builds > 1` also write `builds.txt`:

```python
            if args.builds > 1:
                root = Path(__file__).resolve().parent.parent
                (args.out.parent / "builds.txt").write_text(
                    "".join(d.resolve().relative_to(root).as_posix() + "\n" for d in args.runs), encoding="utf-8")
```

`main`, compare branch:

```python
        tolerance = read_tolerance(args.tolerance)
        if args.builds > 1:
            wrong = sorted({b for *_, b in tolerance.values()} - {args.builds})
            if wrong:
                raise ValueError(f"tolerance file is for builds={wrong}, --builds is {args.builds}")
            ba, bb = _builds_of(args.run_a, args.builds), _builds_of(args.run_b, args.builds)
            problems = compare(mean_of_builds(ba), mean_of_builds(bb), tolerance)
            ga, gb = gate_counts(ba), gate_counts(bb)
            for x, y in zip(ga, gb, strict=True):
                print(f"gate {x['tenant']}: A passes {x['passes']}/{x['builds']} builds, "
                      f"B passes {y['passes']}/{y['builds']} builds")
        else:
            run_a, run_b = read_csv(args.run_a / "recall.csv"), read_csv(args.run_b / "recall.csv")
            problems = compare(run_a, run_b, tolerance)
            for line in gate_lines(run_a, run_b, read_gate(args.tolerance.parent / "gate.csv"), tolerance):
                print(line)
```

Update the module docstring with both new forms (`calibrate --builds B`, `compare --builds B`) and the √B rule.

- [ ] **Step 4: Run tests and lint**

Run: `uv run pytest tests/test_recall_agree.py tests/test_verify.py tests/test_recall.py -v` → all pass. `make lint` → exit 0. `make verify-results` → exit 0 (week 7a `tolerance.csv` files have no `builds` column; only committed columns are compared).

- [ ] **Step 5: Commit**

```bash
git add rlsproof/recall_agree.py tests/test_recall_agree.py tests/test_verify.py
git commit -m "feat(recall): agreement over the mean of B builds (--builds)"
```

---

### Task 8: pre-registration (pooled tolerance + methodology §5), before any fresh build

**Files:**
- Create: `results/2026-12-17-<sha>-agree/{tolerance.csv,gate.csv,builds.txt}` (`<sha>` = short HEAD at this step; the folder is reused in Task 9)
- Modify: `docs/methodology.md` §5

- [ ] **Step 1: List the candidate builds with their pins**

```bash
for f in $(find results -name recall.jsonl | sort); do d=$(dirname $f); uv run python -c "
import json,sys;d=sys.argv[1];e=json.load(open(d+'/env.json'));r=e.get('recall',{})
print(d, e.get('git_sha'), r.get('corpus_sha256','-')[:12], r.get('vectors_sha256','-')[:12], e.get('pgvector'), e.get('postgres_image','-')[-12:], r.get('queries_per_tenant'))" $d; done
git log --oneline c6c68e6..HEAD -- rlsproof/recall.py rlsproof/recall_corpus.py rlsproof/stats.py
```

Expected (checked 2026-12-17 during planning): 23 builds, all corpus `6ac4267e…`, vectors `4c435bcc…`, 200 queries per tenant; no commits to those three files since c6c68e6. Pool a build only if corpus, vectors, pgvector, Postgres image and queries all match the majority. Any build left out goes into methodology §5 with its reason.

- [ ] **Step 2: Calibrate**

```bash
OUT=results/2026-12-17-$(git rev-parse --short HEAD)-agree
mkdir -p $OUT
uv run python -m rlsproof.recall_agree calibrate --builds 5 --out $OUT/tolerance.csv <pooled build dirs from Step 1>
```

Expected: `tolerance.csv` (16 cells, `runs` = number pooled, `builds` = 5), `gate.csv`, `builds.txt`; exit 0.

- [ ] **Step 3: Rewrite methodology §5** (keep the history list; add the new rule above "To check"):

- The rule: B = 5, the formula, why √B (the difference of two 5-build means has SD `SD · √(2/B)`), why the pool includes runD (the heavy tail is counted, not hidden), the pooled build list ([builds.txt](link)), [tolerance.csv](link), the fresh run folders `runE` and `runF`, and the commitment: "If runE and runF disagree, the week 7a exit stays NOT MET. The rule is not changed again."
- History item 5: "Week 9 redesign, pre-registered in commit <this commit>."
- New "To check" block:

```
make recall OUT=results/<folder>/runE/build1   # build1 to build5, then runF the same way
uv run python -m rlsproof.recall_agree compare --builds 5 --tolerance results/<folder>/tolerance.csv \
    results/<folder>/runE results/<folder>/runF
```

Methodology is not rendered; link each number to its file by hand, as §5 already does.

- [ ] **Step 4: Verify and commit (this commit is the pre-registration)**

Run: `make verify-results` → exit 0 (the new `tolerance.csv` is recomputed from `builds.txt`). `make test` → exit 0.

```bash
git add results/2026-12-17-*-agree docs/methodology.md
git commit -m "docs(recall): pre-register 5-build agreement rule and pooled tolerance"
```

Ask the user, then `git push -u origin docs/week-9-plan`: the pushed commit timestamps the pre-registration before any fresh build exists.

---

### Task 9: the fresh agreement pair (10 builds) and the result

**Files:**
- Create: `results/<folder>/runE/build1..5/`, `results/<folder>/runF/build1..5/`, `results/<folder>/compare.txt`
- Modify: `docs/methodology.md` §5, `CLAUDE.md` §12, `docs/audit/traceability.md` (row E5)

- [ ] **Step 1: Start the database and time one build**

```bash
make db
export RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"
time make recall OUT=results/<folder>/runE/build1
```

`make recall` exits 2 when the recall gate fails (known, methodology §5); that is not a build failure. Any other non-zero exit stops the task. Tell the user how long one build took and the estimate for the other 9.

- [ ] **Step 2: The other 9 builds** (run in the background, one after another; commit nothing in between so `git_dirty` stays false)

```bash
for i in 2 3 4 5; do make recall OUT=results/<folder>/runE/build$i; done
for i in 1 2 3 4 5; do make recall OUT=results/<folder>/runF/build$i; done
```

Then check every new `env.json`: `git_dirty: false`, and the same corpus and vectors hashes as the pooled builds.

- [ ] **Step 3: Compare**

```bash
uv run python -m rlsproof.recall_agree compare --builds 5 --tolerance results/<folder>/tolerance.csv \
    results/<folder>/runE results/<folder>/runF > results/<folder>/compare.txt; echo "exit $?"
cat results/<folder>/compare.txt
```

Exit 0 = MET, 1 = NOT MET (cells listed), 4 = fix the input; never reinterpret the result.

- [ ] **Step 4: Record the result, whatever it is**

- methodology §5: history item 6 with the result and links to `compare.txt`, `runE`, `runF`.
- CLAUDE.md §12, week 7a paragraph: replace "Agreement is to be redesigned in a later week…" with the week 9 result and its link.
- traceability row E5: status (MET or NOT MET), evidence links, week W9.
- `make verify-results` → exit 0 (every new `recall.csv` is recomputed from its `recall.jsonl`).

- [ ] **Step 5: Commit**

```bash
git add results/<folder> docs/methodology.md CLAUDE.md docs/audit/traceability.md
git commit -m "results(recall): pre-registered 5-build agreement pair, <met|not met>"
```

---

### Task 10: `docs/limits.src.md` → `docs/limits.md`; README Limits shortened

**Files:**
- Create: `docs/limits.src.md`, `docs/limits.md` (rendered)
- Modify: `README.md` (section "Limits (read these)"), `rlsproof/verify.py` (bracket selector), `tests/test_verify.py`

Before writing, load `simple-english:simple-english` and apply it. Audience: engineers who ship Supabase + pgvector RAG apps (spec D3).

- [ ] **Step 1: Bracket selector for JSON keys with `.` or `@`** (TDD)

```python
def test_json_selector_with_bracketed_key(tmp_path):
    (tmp_path / "r.json").write_text(json.dumps({"per_cell": {"rpc:a.b@sql": {"n": 300}}}), encoding="utf-8")
    assert V.resolve(tmp_path, "r.json", "per_cell[rpc:a.b@sql].n", "") == 300
```

Run it (FAIL), then change the JSON branch of `resolve`:

```python
    for bracket, plain in re.findall(r"\[([^\]]+)\]|([^.\[\]]+)", selector):
        part = bracket or plain
        value = value[int(part)] if isinstance(value, list) else value[part]
```

Run `uv run pytest tests/test_verify.py -v` → pass. Commit: `git commit -m "feat(verify): bracketed JSON keys in placeholders"`.

- [ ] **Step 2: Gather every limit with its source** in a scratch list (not committed): every README "Limits (read these)" bullet; `docs/methodology.md` §5 latency limits and §6; `results/2026-12-16-a6031fc/stack/stack.md`; CLAUDE.md §12 (the `server` context probe checks row ids only; Supavisor pool sizes); `docs/action-demo.md` (`git_sha: nogit`); the traceability "limits" column; the Task 9 agreement result.

- [ ] **Step 3: Write `docs/limits.src.md`**, grouped under: *What is tested where* (shim vs stack, transports, pool sizes), *What the numbers mean* (a bound for this probe set, not proof; N per path; denied and gone probes not in N), *Recall* (one corpus and model, the gate failing on the shipped setting, the agreement result, latency is client wall time), *The Action* (schema contract, hashing embedder, SARIF locations by text search, replay coverage, gaming, superuser in the container), *Scope* (no prompt injection, one Edge Function). Every result number is a placeholder, for example:

```
The fixed schema had 0 leaks in {{results/2026-12-17-b8a2fb2/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d}} valid probes on `match_sections` over direct SQL; 95% upper bound {{results/2026-12-17-b8a2fb2/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].upper_95 | | .2% !nolink}} for this probe set.
```

- [ ] **Step 4: Render and check**

Run: `uv run python -m rlsproof.verify render && make verify-results` → exit 0.

- [ ] **Step 5: Shorten README Limits** to one line per limit plus "Details and sources: [docs/limits.md](docs/limits.md)". Keep the Action-safety bullets (timeout, `persist-credentials`, forks, CODEOWNERS, superuser on self-hosted runners) in full: users act on them. `make verify-results` → exit 0.

- [ ] **Step 6: Commit**

```bash
git add docs/limits.src.md docs/limits.md README.md
git commit -m "docs: limits page rendered from results; README links it"
```

---

### Task 11: `docs/writeup.src.md` → `docs/writeup.md`

**Files:**
- Create: `docs/writeup.src.md`, `docs/writeup.md` (rendered)
- Modify: `README.md` (one link to the write-up near the top)

Load `ecc:article-writing` and `simple-english:simple-english` first. Audience: engineers who ship Supabase + pgvector RAG apps.

- [ ] **Step 1: Outline** `docs/writeup.src.md` with the 8 spec §3 sections as `##` headings, each with notes naming the results files it cites:
  1. The problem — `docs/flaws.md`.
  2. Where it leaks — F01–F12 by path; per-flaw reports in `results/2026-12-17-b8a2fb2/` (`F01.json` … `F12.json`, `leak_bound.per_cell`).
  3. What three tools caught — `results/2026-12-16-e9fd7ff/baselines/coverage.csv` and `grid.csv`, chart `charts/baseline-coverage.svg`, caveats from `docs/decision-wk5.md`.
  4. How the verifier judges — rule 1 and the §9 exit codes (no results numbers).
  5. Fixed app — `results/2026-12-17-b8a2fb2/fixed.json` (direct SQL) and `results/2026-12-17-73902bf/stack/tx/fixed.json` (edge, context); the rule-2 sentence.
  6. Recall — `results/2026-12-17-69b2468/recall.csv`, `calibration/gate.csv`, Task 9 `compare.txt`, chart `charts/recall-full-rate.svg`.
  7. Check your own app — the 10-line YAML from `examples/demo-repo/.github/workflows/rls-proof.yml` (copied as code) and `results/2026-12-17-3906895-demo/migrations.md`.
  8. Limits — 3–5 bullets and a link to `limits.md`.

- [ ] **Step 2: Write the prose**, every result as a placeholder. Charts as `![Full recall per tenant and setting](charts/recall-full-rate.svg)` with a source line under each, e.g. `Source: [recall.csv](../results/2026-12-17-69b2468/recall.csv), {{results/2026-12-17-69b2468/recall.csv | tenant=tiny setting=iterative | queries | d !nolink}} queries per cell.` About 1,500–2,000 words.

- [ ] **Step 3: Render, check, read the rendered doc**

Run: `uv run python -m rlsproof.verify render && make verify-results` → exit 0. Then list numbers outside links:

```bash
grep -nE "[0-9]+(\.[0-9]+)?%|\bN ?= ?[0-9]" docs/writeup.md docs/limits.md | grep -v "](../results/"
```

Every hit must be a repo-defined count or a `!nolink` value in a sentence that links its file; otherwise turn it into a placeholder.

- [ ] **Step 4: Commit**

```bash
git add docs/writeup.src.md docs/writeup.md README.md
git commit -m "docs: write-up rendered from results"
```

---

### Task 12: reviews, bookkeeping, exit

**Files:**
- Modify: `CLAUDE.md` (§4 `make verify-results` "Works from" → "week 9 (built)"; §5 "Now" column: `rlsproof/` gains `verify`, `charts`; Docs gain `limits.md`, `writeup.md`, `charts/`; Tests gain `tests/test_verify.py`, `tests/test_charts.py`; §12 week 9 paragraph with results links), `docs/audit/traceability.md` (row `make verify-results` → built, W9 done), `tests/test_layout.py` if it lists §5 paths.

- [ ] **Step 1: Reviews** (CLAUDE.md §11). Dispatch `ecc:python-reviewer` and `ecc:silent-failure-hunter` on `rlsproof/verify.py`, `rlsproof/charts.py`, `rlsproof/recall_agree.py` (give them the code and the spec, not conclusions). Dispatch `ecc:doc-updater` on `docs/writeup.md` and `docs/limits.md`: "list every result number not rendered from a placeholder, and every claim without a results link". Answer each finding with `superpowers:receiving-code-review`: verify, then fix or reject with a reason. One commit per fix.

- [ ] **Step 2: Bookkeeping** edits listed above; `make test` → exit 0 (layout test).

- [ ] **Step 3: Exit commands** (`superpowers:verification-before-completion`)

```bash
make lint && make test && make probe TARGET=fixed && make verify-results; echo "exit $?"
```

Expected: exit 0. Paste the tail of each into the summary.

- [ ] **Step 4: Commit, push, PR, CI**

```bash
git add CLAUDE.md docs/audit/traceability.md tests/test_layout.py
git commit -m "docs: week 9 done; CLAUDE.md layout and phase notes"
git push
```

Ask the user before opening the PR. Wait for CI: every job green, including `verify-results`. Put the run URL into CLAUDE.md §12 in a last commit.
