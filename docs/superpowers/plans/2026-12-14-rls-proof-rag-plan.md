# RLS-Proof RAG Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Take the v0.1 prototype to the master plan's v1 (reference app, 12-flaw LeakyRAG, rlsproof verifier, three published results), starting with a rename-only restructure.

**Architecture:** Phase 0 renames `rag/`→`app/` and `harness/`→`rlsproof/`, moves outputs to `results/<date>-<sha>/` with an `env.json`, adds a Makefile, and switches flaw IDs to F/X. Behavior must not change. Weeks 1–10 follow the master plan. Each week gets its own detailed plan, written when the week starts.

**Tech Stack:** Python 3.12, psycopg 3, FastAPI, pytest, numpy, Postgres + pgvector (`pgvector/pgvector:pg17` in CI), GNU make. Supabase CLI from week 1.

**Spec:** `docs/superpowers/specs/2026-12-14-rls-proof-rag-roadmap-design.md`

## Global Constraints

- CLAUDE.md §2 rules apply to every task: decide by DB state, no unverified claims, invalid probes reported, fixed variant stays fixed, flaws only in the leaky variant, pin everything, local DB only, verify before done.
- Phase 0 changes names and paths only. The leaky run must raise the same findings and the fixed run must raise none, before and after.
- No new dependencies in Phase 0.
- Never write "leak-proof", "secure" or "guaranteed". Use "0 leaks in N probes; 95% upper bound X% for this probe set."
- Conventional commits, one concern per commit, each ending with the attribution line from the session.
- Tests need a Postgres with pgvector on `RAG_DSN`. Local recipe: `make db` (Docker Desktop must be running), then `export RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"`.

---

## Phase 0: Restructure (rename only)

Exit command: `make test && make bench && make probe TARGET=fixed`. All three must succeed (`bench` succeeds when the leaky run exits 1).

### File map

| File | Change | Responsibility |
|---|---|---|
| `rag/*` → `app/*` | `git mv` | RAG app (unchanged code) |
| `harness/*` → `rlsproof/*` | `git mv` | verifier (unchanged code) |
| `rlsproof/results.py` | create | results folder name + `env.json` record |
| `rlsproof/run.py` | modify | default output to `results/<date>-<sha>/`, write `env.json` |
| `reports/` → `results/legacy-v0.1/` | `git mv` | frozen v0.1 evidence |
| `tests/test_layout.py` | create | guards the new layout |
| `tests/test_results.py` | create | results folder + env record |
| `tests/test_rls_proof.py` | modify | imports, F/X flaw IDs |
| `Makefile` | create | command surface from CLAUDE.md §4 |
| `.github/workflows/ci.yml`, `README.md`, `docs/flaws.md` | modify | new paths, commands, IDs |

### Task 1: Rename packages `rag`→`app`, `harness`→`rlsproof`

**Files:**
- Create: `tests/test_layout.py`
- Move: `rag/` → `app/`, `harness/` → `rlsproof/`
- Modify: every `.py` that imports them, `tests/test_rls_proof.py`

**Interfaces:**
- Consumes: nothing.
- Produces: packages `app` (`app.db.connect`, `app.db.create_database`, `app.db.variant_settings`, `app.app.setup`, `app.app.app`, `app.corpus.DELETED_DOC`) and `rlsproof` (`rlsproof.run.run(variant, leak_probes, recall, out_dir) -> dict`, `rlsproof.seed.seed`, `rlsproof.seed.Truth`, `rlsproof.seed.Section`). The names and signatures are the same as before; only the package names change.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_layout.py
"""The repo layout CLAUDE.md §5 describes. Fails loudly if a rename is half done."""
import importlib.util


def test_new_packages_exist():
    for name in ("app", "app.db", "app.answer", "rlsproof", "rlsproof.run", "rlsproof.probes"):
        assert importlib.util.find_spec(name) is not None, name


def test_old_packages_are_gone():
    for name in ("rag", "harness"):
        assert importlib.util.find_spec(name) is None, f"{name}/ still importable"
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `python -m pytest tests/test_layout.py -v`
Expected: FAIL in both tests (`app.db` not found; `rag` still importable).

- [ ] **Step 3: Move the packages**

```bash
git mv rag app
git mv harness rlsproof
```

- [ ] **Step 4: Rewrite imports and module paths**

```bash
grep -rlE "\b(from|import) (rag|harness)\b|-m (rag|harness)\.|\b(rag|harness)\.(app|run|demo)\b" \
  --include=*.py --include=*.yml --include=*.md --include=*.ini . \
  | grep -v "^./docs/superpowers/" \
  | xargs sed -i -E \
      -e 's/\bfrom rag(\.| import)/from app\1/g'      -e 's/\bimport rag\b/import app/g' \
      -e 's/\bfrom harness(\.| import)/from rlsproof\1/g' -e 's/\bimport harness\b/import rlsproof/g' \
      -e 's/-m rag\./-m app./g'                         -e 's/-m harness\./-m rlsproof./g'
```

Then check the one aliased import by hand. `tests/test_rls_proof.py` has `from rag import app as A`. After the sed it reads `from app import app as A`, which is correct. Check:

Run: `grep -rnE "\brag\b|\bharness\b" --include=*.py .`
Expected: only prose hits (docstrings such as "the harness must catch…"), no import or `-m` hits. Leave prose alone.

- [ ] **Step 5: Run the layout test**

Run: `python -m pytest tests/test_layout.py -v`
Expected: PASS (2 passed).

- [ ] **Step 6: Run the full suite against Postgres**

Start Postgres if no container is running: `docker run -d --name rlsp-pg -e POSTGRES_PASSWORD=postgres -p 5432:5432 pgvector/pgvector:pg17` (Task 3 wraps this as `make db`). Set `RAG_DSN`, then run `python -m pytest -q`.
Expected: all tests pass, the same count as before the move plus 2.

- [ ] **Step 7: Commit**

```bash
git add -A app rlsproof rag harness tests README.md .github docs/flaws.md
git commit -m "refactor: rename rag->app and harness->rlsproof to match CLAUDE.md layout"
```

### Task 2: Results folder `results/<date>-<sha>/` with `env.json`

**Files:**
- Create: `rlsproof/results.py`, `tests/test_results.py`
- Modify: `rlsproof/run.py` (lines 1–7 docstring, 63–89 `run`, 162–172 `main`)
- Move: `reports/` → `results/legacy-v0.1/`

**Interfaces:**
- Consumes: `rlsproof.run.run` from Task 1.
- Produces:
  - `rlsproof.results.git_sha(root: Path = ROOT) -> str` gives the short SHA, or `"nogit"`.
  - `rlsproof.results.results_dir(root: Path, today: datetime.date, sha: str) -> Path` gives `root/"results"/f"{today:%Y-%m-%d}-{sha}"`.
  - `rlsproof.results.env_record(pgvector: str, postgres: str, sha: str) -> dict` returns the keys `git_sha, python, postgres, pgvector, packages, embedder, seeds`.
  - `rlsproof.results.SEEDS = {"leak_bound": 7, "recall": 1, "hash_embed": 0}`. These are the defaults already in `probes.leak_bound`, `recall.build` and `embed.hash_embed`.
  - `main()` without `--out` writes to `results_dir(ROOT, date.today(), git_sha())`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_results.py
import datetime as dt
from pathlib import Path

from rlsproof.results import SEEDS, env_record, git_sha, results_dir


def test_results_dir_name():
    assert results_dir(Path("/r"), dt.date(2026, 12, 14), "abc1234") == Path("/r/results/2026-12-14-abc1234")


def test_git_sha_is_short_hex_or_nogit():
    sha = git_sha()
    assert sha == "nogit" or (7 <= len(sha) <= 12 and all(c in "0123456789abcdef" for c in sha))


def test_env_record_pins_everything():
    env = env_record(pgvector="0.8.0", postgres="17.2", sha="abc1234")
    assert {"git_sha", "python", "postgres", "pgvector", "packages", "embedder", "seeds"} <= env.keys()
    assert env["seeds"] == SEEDS == {"leak_bound": 7, "recall": 1, "hash_embed": 0}
    assert env["pgvector"] == "0.8.0" and env["git_sha"] == "abc1234"
    assert "psycopg" in env["packages"]
```

- [ ] **Step 2: Run them to make sure they fail**

Run: `python -m pytest tests/test_results.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'rlsproof.results'`.

- [ ] **Step 3: Write `rlsproof/results.py`**

```python
"""Where a run writes its results, and the env.json that pins what produced them (CLAUDE.md §2.6)."""
from __future__ import annotations

import datetime as dt
import os
import platform
import subprocess
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Defaults already used by probes.leak_bound, recall.build and embed.hash_embed.
SEEDS: dict[str, int] = {"leak_bound": 7, "recall": 1, "hash_embed": 0}


def git_sha(root: Path = ROOT) -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root,
                             capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return "nogit"
    return out.stdout.strip()


def results_dir(root: Path, today: dt.date, sha: str) -> Path:
    return root / "results" / f"{today:%Y-%m-%d}-{sha}"


def env_record(pgvector: str, postgres: str, sha: str) -> dict:
    packages: dict[str, str | None] = {}
    for name in ("psycopg", "numpy", "fastapi", "httpx", "pytest"):
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = None
    return {
        "git_sha": sha,
        "python": platform.python_version(),
        "postgres": postgres,
        "pgvector": pgvector,
        "packages": packages,
        "embedder": os.environ.get("RAG_EMBEDDER", "hashing"),
        "seeds": dict(SEEDS),
    }
```

- [ ] **Step 4: Run the tests**

Run: `python -m pytest tests/test_results.py -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Wire it into `rlsproof/run.py`**

Replace the docstring (lines 1–7) with:

```python
"""Run the full check against one variant and write <variant>.md, <variant>.json and env.json
to results/<date>-<sha>/ (or --out).

    python -m rlsproof.run --variant leaky
    python -m rlsproof.run --variant fixed --leak-probes 3000 --recall

Exit code 1 if any finding is reported, so it can gate CI.
"""
```

Add to the imports:

```python
import datetime as dt

from rlsproof.results import ROOT, env_record, git_sha, results_dir
```

In `run()`, replace the three lines that create `out_dir` and write the two files (old lines 86–88) with:

```python
    out_dir.mkdir(parents=True, exist_ok=True)
    postgres = conn.execute("show server_version").fetchone()[0]
    (out_dir / "env.json").write_text(json.dumps(env_record(report["pgvector"], postgres, git_sha()), indent=2))
    (out_dir / f"{variant}.json").write_text(json.dumps(report, indent=2))
    (out_dir / f"{variant}.md").write_text(render(report))
```

In `main()`, replace `ap.add_argument("--out", default="reports")`, `a = ap.parse_args()` and the `r = run(...)` line with:

```python
    ap.add_argument("--out", default=None, help="default: results/<date>-<sha>/")
    a = ap.parse_args()
    out = Path(a.out) if a.out else results_dir(ROOT, dt.date.today(), git_sha())
    r = run(a.variant, a.leak_probes, a.recall, out)
    print(f"wrote {out}")
```

Keep the existing summary `print(...)` and `sys.exit(...)` lines after it.

- [ ] **Step 6: Freeze the v0.1 reports**

```bash
mkdir -p results
git mv reports results/legacy-v0.1
```

Write `results/legacy-v0.1/README.md`:

```markdown
# v0.1 reports (frozen)

Produced by the v0.1 harness (`python -m harness.run`) before the Phase 0 rename. The commit that
produced them was not recorded, so they have no `env.json`. Kept so the README's v0.1 numbers
stay linkable. New runs write `results/<date>-<sha>/`.
```

Update the paths in `README.md`: `reports/leaky.md` → `results/legacy-v0.1/leaky.md`, and "Numbers in this README come from `reports/`" → "`results/legacy-v0.1/`".

- [ ] **Step 7: Run the leaky variant end to end**

Run: `python -m rlsproof.run --variant leaky --leak-probes 300; echo "exit=$?"`
Expected: `wrote results/2026-..-<sha>`, then `leaky: 10 finding(s), 13 static finding(s), …` and `exit=1`. Check: `ls results/*-*/` shows `env.json leaky.json leaky.md`.

- [ ] **Step 8: Ignore throwaway local runs, keep committed ones explicit**

Append to `.gitignore`:

```
# local runs; commit a results folder on purpose with `git add -f`
results/*-*/
```

- [ ] **Step 9: Commit**

```bash
git add rlsproof/results.py rlsproof/run.py tests/test_results.py results/legacy-v0.1 reports README.md .gitignore
git commit -m "feat(rlsproof): write runs to results/<date>-<sha>/ with env.json"
```

### Task 3: Makefile and CI on the new names

**Files:**
- Create: `Makefile`
- Modify: `.github/workflows/ci.yml`, `README.md` (Quickstart)

**Interfaces:**
- Consumes: `python -m rlsproof.run` (Tasks 1–2).
- Produces: `make setup|db|test|probe|bench|recall|all` that work now. `make e2e|leakyrag-selftest|baselines|verify-results` exit 2 with "not built yet".

- [ ] **Step 1: Write the Makefile** (recipe lines start with a TAB)

```make
# Command surface from CLAUDE.md §4. Targets marked "not built yet" exit 2 until their week lands.
PY     ?= python
TARGET ?= fixed
PROBES ?= 3000
PLAN   := docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md

.PHONY: setup db test probe bench recall all e2e leakyrag-selftest baselines verify-results

setup:
	$(PY) -m pip install -r requirements.txt

db:
	docker run -d --name rlsp-pg -e POSTGRES_PASSWORD=postgres -p 5432:5432 pgvector/pgvector:pg17

test:
	$(PY) -m pytest -q

probe:
	$(PY) -m rlsproof.run --variant $(TARGET) --leak-probes $(PROBES)

# The leaky variant must be caught: rlsproof exits 1 there, so bench succeeds only on exit 1.
bench:
	$(PY) -m rlsproof.run --variant leaky --leak-probes $(PROBES); test $$? -eq 1

recall:
	$(PY) -m rlsproof.run --variant fixed --leak-probes 0 --recall

all: test bench probe recall

e2e leakyrag-selftest baselines verify-results:
	@echo "make $@: not built yet; see $(PLAN)"; exit 2
```

- [ ] **Step 2: Check the pending targets and parsing**

Run: `make leakyrag-selftest; echo "exit=$?"`
Expected: `make leakyrag-selftest: not built yet; see docs/superpowers/plans/…`, then make reports Error 2, and `exit=2`.

Run: `make -n bench`
Expected: prints `python -m rlsproof.run --variant leaky --leak-probes 3000; test $? -eq 1`.

On Windows, GNU make runs recipes with `sh` from Git Bash. If `make bench` fails with "test: not found", run it from Git Bash.

- [ ] **Step 3: Point CI at the Makefile**

In `.github/workflows/ci.yml` replace the three run steps (pytest, leaky report, fixed gate) with:

```yaml
      - name: Tests (leaky must fail every planted check, fixed must pass)
        run: make test
      - name: Bench on the leaky variant (must be caught)
        run: make bench
      - name: Gate on the fixed variant, with recall benchmark
        run: |
          make probe TARGET=fixed
          make recall
```

Change the summary step to `cat results/*-*/fixed.md results/*-*/leaky.md >> "$GITHUB_STEP_SUMMARY"` and the artifact `path:` to `results/`.

- [ ] **Step 4: Update the README Quickstart** to:

```bash
make setup
make db
export RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"

python -m app.demo        # same questions against fixed and leaky
make bench                # leaky variant: must be caught
make probe TARGET=fixed   # fixed variant: exits 0
make recall               # recall-under-RLS benchmark
make test                 # every planted flaw caught, fixed variant clean

python -m app.app --variant fixed   # API on :8000
```

- [ ] **Step 5: Run the Phase 0 exit command**

Run: `make test && make bench && make probe TARGET=fixed; echo "exit=$?"`
Expected: pytest all green; the leaky run prints 10 findings (`test` passes on exit 1); the fixed run prints `fixed: 0 finding(s), 0 static finding(s), leak bound 0/3000`; `exit=0`.

- [ ] **Step 6: Commit**

```bash
git add Makefile .github/workflows/ci.yml README.md
git commit -m "build: add Makefile command surface and run CI through it"
```

### Task 4: Flaw IDs LR-xx → F/X

**Files:**
- Modify: `tests/test_rls_proof.py:11-16`, `docs/flaws.md`, `app/db.py:8`, `variants/leaky/settings.json`, `variants/leaky/schema.sql` comments, `README.md` ("10 planted flaws" wording)

**Interfaces:**
- Consumes: finding IDs from `rlsproof.run` (`F-RPC-BYPASS`, …). These do not change.
- Produces: `PLANTED` keyed by target IDs. Later weeks add F04 and F08–F12 to it.

- [ ] **Step 1: Change the test first**

Replace `PLANTED` in `tests/test_rls_proof.py`:

```python
# Planted flaw -> the finding the harness must raise (see docs/flaws.md for the LR-xx history).
# F01–F12 are the headline set; X01–X04 are the extended set kept from v0.1.
PLANTED = {
    "F01": "F-RPC-BYPASS", "F02": "F-VIEW-BYPASS", "F03": "F-OWNER-BYPASS",
    "F05": "F-CLAIMS-BLEED", "F06": "F-METADATA-TRUST", "F07": "F-TENANT-PARAM",
    "X01": "F-REVOCATION", "X02": "F-DOC-ACL", "X03": "F-DELETION", "X04": "F-ANON",
}
```

- [ ] **Step 2: Run the suite**

Run: `python -m pytest -q`
Expected: PASS. Only the keys changed, so this proves the mapping lost no finding.

- [ ] **Step 3: Rewrite `docs/flaws.md`**

Add a `Target ID` column as the first column of the table, using spec §3 (LR-01→F01, LR-02→F02, LR-03→X01, LR-04→X02, LR-05→F06, LR-06→X03, LR-07→F03, LR-08→X04, LR-09→F05, LR-10→F07). Keep the LR ID in a "v0.1 ID" column. Add rows marked "to build" for F04 and F08–F12. Title: "LeakyRAG: planted flaws (12 headline + 4 extended)".

- [ ] **Step 4: Rename the IDs in comments and strings**

Run: `grep -rn "LR-[0-9][0-9]" --include=*.py --include=*.sql --include=*.json --include=*.md . | grep -v docs/superpowers`
For each hit outside the "v0.1 ID" column of `docs/flaws.md`, replace the LR ID with the target ID from the mapping. In `README.md`, change "10 planted flaws" to "10 planted flaws (F01–F03, F05–F07, X01–X04; F04 and F08–F12 are planned)". Results tables stay as they are, because they come from `results/legacy-v0.1/`.

- [ ] **Step 5: Verify, then commit**

Run: `make test && make bench; echo "exit=$?"`
Expected: `exit=0`.

```bash
git add -A tests docs/flaws.md app variants README.md
git commit -m "refactor: adopt F01-F12 / X01-X04 flaw IDs from the master plan"
```

### Phase 0 done when

- [ ] `make test && make bench && make probe TARGET=fixed` gives exit 0 locally, with its tail pasted in the summary.
- [ ] CI is green on the pushed branch.
- [ ] CLAUDE.md §5 "now" column and §12 phase line updated to week 1.

---

## Weeks 1–10: roadmap

Each week starts by writing `docs/superpowers/plans/<date>-week-N-<topic>.md` with `superpowers:writing-plans`, from this table and the master plan. The exit command must pass before the next week starts. If a week misses its exit, the next week fixes it first and scope is cut from the end (Edge Function path first, then the concurrency probe).

| Week | Build | Exit (must pass) | Lead skills (see CLAUDE.md §11) |
|---|---|---|---|
| 1 | `supabase init`; fixed schema → `supabase/migrations/` on the real auth schema; pgTAP test per policy; reproduce definer, view and bypass-role leaks on scratch migrations; re-check F06 against `raw_user_meta_data`; pin CLI and image versions | `supabase test db` green; `docs/repro.md` with versions | tdd, postgres-patterns, database-migrations; reviewer `ecc:database-reviewer` |
| 2 | Ingest (PDF/Markdown); fastembed bge-small 384-d; `match_sections` hybrid + RRF with `SET hnsw.iterative_scan = relaxed_order`; cited answer endpoint; free-tier demo | `make e2e`: 20 questions, every citation is a returned chunk ID | fastapi-pro; `ecc:rag-pipeline-reviewer` |
| 3 | Canary generator + exact-search validator (exit 3 on invalid); identities A, A2, B, anon, revoked, server; split `variants/leaky` into `leakyrag/flaws/F01…F06` + twins + `manifest.json` + `selftest.py` | `make leakyrag-selftest` passes for F01–F06 | tdd, security-review; `ecc:security-reviewer` |
| 4 | F07–F12 + twins (F04 Edge Function, F08 FTS definer, F09 tenant-match trigger, F10 group collision, F11 context re-fetch, F12 recall "fix"); F05 concurrency harness on Supavisor 6543; X01–X04 as extended flaws | selftest passes for every kept flaw (Gate 1); dropped flaws recorded with reason | tdd, systematic-debugging (F05) |
| 5 | Pinned runners for Splinter, rlsgrid, SupaShield; run on all 24 variants | `results/baselines/grid.csv` committed; `docs/decision-wk5.md` with the kill-point call | search-first; `ecc:docs-lookup` |
| 6 | rlsproof discover (pg_proc / pg_views / pg_class), seed, probe RPC / view / direct SQL in both pooler modes; oracle from manifest | catches all flaws on RPC, view and SQL paths; 0 false positives on twins | tdd, python-testing; `ecc:python-reviewer`, `ecc:silent-failure-hunter` |
| 7 | Edge Function + answer-context probes; recall study (3 sizes × 4 settings × ≥ 200 queries, latency p50/p95); `rlsproof/stats.py` Wilson + bootstrap; CI recall gate (exit 2) | `make bench` and `make recall` produce committed results | benchmark-methodology, eval-harness; `ecc:performance-optimizer` |
| 8 | GitHub Action, SARIF 2.1.0, pgTAP replay emitter, Markdown report; README limits | Action green on a fresh demo repo in ≤ 10 lines of YAML | github-actions-templates; `ecc:code-reviewer` |
| 9 | Write-up generated from `results/`; charts; demo video; Upwork demand test | every number in the write-up links to a results file; `make verify-results` green | article-writing, dataviz, simple-english |
| 10 | 2 pilot runs with written permission; offers published | pilot reports delivered privately; portfolio item live | `ecc:opensource-sanitizer`, upwork-small-jobs |

Kill point (end of week 5): if the baselines miss ≤ 2 flaws, stop the verifier build, publish LeakyRAG as a benchmark, and move weeks 6–10 to deletion and revocation probes (Option 2), starting from X01 and X03.
