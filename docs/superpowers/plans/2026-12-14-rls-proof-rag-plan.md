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
- Tests need a Postgres with pgvector on `RAG_DSN`. Local recipe: `make db` (Docker Desktop must be running), then `export RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"` (PowerShell: `$env:RAG_DSN = "host=localhost port=5432 user=postgres password=postgres dbname=postgres"`).
- Makefile recipes must give the same exit code under `sh` and under `cmd.exe`. From PowerShell, GNU make finds no `sh` and runs recipes with `cmd.exe`, with no warning. So recipes use no `;`, no `test`, no `$$?` and no `exit N`. Exit-code logic goes in `$(PY) -c "..."`; `||` and `&&` are safe in both shells. Evidence: `docs/audit/baseline.md` §3 suspect 3.
- Run every step in Git Bash. Tasks 1, 2 and 4 use `grep`, `sed`, `xargs` and `mkdir -p`, which PowerShell on this machine does not have. PowerShell is used only for the make cross-checks in Task 3 Steps 2 and 5.
- Git Bash `sed -i` writes LF. Files that were CRLF show a line-ending warning from git; that is expected.
- Do not push between Task 2 and Task 3. Task 2 moves `reports/`, and CI still reads `reports/` until Task 3 Step 3.
- Before Task 1, commit this plan and `docs/audit/` (`git add docs/superpowers/plans docs/audit && git commit -m "docs: Phase 1 audit and amended plan"`). The audit files are untracked, so nothing can restore them if a later step edits them by mistake.
- Amended 2026-12-14 after the Phase 1 audit (`docs/audit/`), and again after the Phase 3 review by three reviewer agents. Audit IDs in this plan (B1–B14, C1–C14) point to `docs/audit/baseline.md` and `docs/audit/conflicts.md`.

---

## Phase 0: Restructure (rename only)

Exit command: `make test && make bench && make probe TARGET=fixed`. All three must succeed (`bench` succeeds when the leaky run exits 1). Windows PowerShell 5.1 has no `&&`; there, run `make test bench probe TARGET=fixed`, which runs the same three targets in order and stops at the first failure.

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
Expected: FAIL in both tests (`app` not found; `rag` still importable).

- [ ] **Step 3: Move the packages**

```bash
git mv rag app
git mv harness rlsproof
```

- [ ] **Step 4: Rewrite imports and module paths**

```bash
grep -rlE "\b(from|import) (rag|harness)\b|-m (rag|harness)\.|\b(rag|harness)\.(app|run|demo)\b" \
  --include=*.py --include=*.yml --include=*.md --include=*.ini . \
  | grep -vE "^\./(docs/(superpowers|audit)/|CLAUDE\.md$)" \
  | xargs sed -i -E \
      -e 's/\bfrom rag(\.| import)/from app\1/g'      -e 's/\bimport rag\b/import app/g' \
      -e 's/\bfrom harness(\.| import)/from rlsproof\1/g' -e 's/\bimport harness\b/import rlsproof/g' \
      -e 's/-m rag\./-m app./g'                         -e 's/-m harness\./-m rlsproof./g'
```

Then check the one aliased import by hand. `tests/test_rls_proof.py` has `from rag import app as A`. After the sed it reads `from app import app as A`, which is correct. Check:

The filter leaves out `docs/audit/` and `CLAUDE.md` on purpose. `docs/audit/baseline.md` records the commands that were really run (`python -m harness.run …`), so rewriting it would make the evidence false. `CLAUDE.md` is edited by hand in Task 5.

The sed does not match path references. Edit these four by hand:

- `README.md:19`: `` `rag/` `` → `` `app/` ``
- `README.md:22`: `` `harness/` `` → `` `rlsproof/` ``
- `docs/flaws.md:24`: `` `harness/seed.py` `` → `` `rlsproof/seed.py` ``
- `app/corpus.py:4` (docstring): `harness.seed` → `rlsproof.seed`

Run: `grep -rnE "\b(rag|harness)[/.]" --include=*.py --include=*.md --include=*.yml . | grep -vE "docs/(superpowers|audit)/|CLAUDE\.md|results/legacy"`
Expected: no output.

Run: `grep -rnE "\brag\b|\bharness\b" --include=*.py .`
Expected: only prose hits (docstrings such as "the harness must catch…"), no import or `-m` hits. Leave prose alone.

- [ ] **Step 5: Run the layout test**

Run: `python -m pytest tests/test_layout.py -v`
Expected: PASS (2 passed).

- [ ] **Step 6: Run the full suite against Postgres**

Start Postgres: `docker start rlsp-pg || docker run -d --name rlsp-pg -e POSTGRES_PASSWORD=postgres -p 5432:5432 pgvector/pgvector:pg17` (Task 3 wraps this as `make db`). The `docker start` half reuses the container when it already exists; a bare `docker run` fails on the second run with exit 125. Set `RAG_DSN`, then run `python -m pytest -q`.
Expected: all tests pass, the same count as before the move plus 2.

- [ ] **Step 7: Commit**

`git mv` already staged the removal of `rag/` and `harness/`. Do not name them here: a path that no longer exists makes `git add` stop with `fatal: pathspec … did not match any files`, and then nothing is staged.

Run: `git status --short`
Expected: renames `rag/* -> app/*` and `harness/* -> rlsproof/*`, modified `README.md`, `docs/flaws.md`, `.github/workflows/ci.yml` and `tests/test_rls_proof.py`, and new `tests/test_layout.py`. Nothing under `docs/audit/` and no `CLAUDE.md`.

```bash
git add -A app rlsproof tests README.md docs/flaws.md .github/workflows/ci.yml \
  && git commit -m "refactor: rename rag->app and harness->rlsproof to match CLAUDE.md layout"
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
  - `rlsproof.results.SEEDS = {"leak_bound": 7, "recall": 1, "fastembed_projection": 0}`. These are the defaults already in `probes.leak_bound` (`seed=7`), `recall.build` (`seed=1`) and the fastembed 384→256 projection matrix (`np.random.default_rng(0)` in `embed.py`). `hash_embed` itself has no seed.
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
    assert env["seeds"] == SEEDS == {"leak_bound": 7, "recall": 1, "fastembed_projection": 0}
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

# Defaults already used by probes.leak_bound, recall.build and the fastembed projection in embed.py.
SEEDS: dict[str, int] = {"leak_bound": 7, "recall": 1, "fastembed_projection": 0}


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

Update the paths in `README.md`: `reports/leaky.md` → `results/legacy-v0.1/leaky.md`, and line 120 "Numbers in this README come from `reports/`, produced by the commands above" → "Numbers in this README come from `results/legacy-v0.1/`, produced by the v0.1 commands (`python -m harness.run`)". The Quickstart will show the new commands after Task 3, and those did not produce the legacy files.

- [ ] **Step 7: Run the leaky variant end to end**

Run: `python -m rlsproof.run --variant leaky --leak-probes 300; echo "exit=$?"`
Expected: `wrote <absolute repo path>/results/2026-..-<sha>`, then `leaky: 10 finding(s), 13 static finding(s), …` and `exit=1`. Check: `ls results/20*-*/` shows `env.json leaky.json leaky.md`. The `<sha>` is the last commit, not this uncommitted work; Phase 0.5 row 2 adds a dirty-tree flag to `env.json`. Do not commit this folder.

- [ ] **Step 8: Ignore throwaway local runs, keep committed ones explicit**

Append to `.gitignore`:

```
# local runs; commit a results folder on purpose with `git add -f`
results/20*-*/
```

The pattern starts with `20` on purpose. `results/*-*/` also matches `results/legacy-v0.1/`, and git would then skip the frozen README without an error.

Run: `git check-ignore -v results/legacy-v0.1/README.md; echo "exit=$?"`
Expected: no output and `exit=1` (not ignored).

Run: `git check-ignore -v results/2026-12-14-abc1234/fixed.md`
Expected: `.gitignore:<line>:results/20*-*/	results/2026-12-14-abc1234/fixed.md`.

- [ ] **Step 9: Commit**

`git mv` already staged the removal of `reports/`; do not name it here (see Task 1 Step 7).

```bash
git add rlsproof/results.py rlsproof/run.py tests/test_results.py results/legacy-v0.1 README.md .gitignore \
  && git commit -m "feat(rlsproof): write runs to results/<date>-<sha>/ with env.json"
```

Do not push yet: CI still reads `reports/` until Task 3 Step 3.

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

# Reuse the container if it exists; a bare `docker run` fails on the second call.
# Bound to loopback: the superuser password is the well-known default. Both 127.0.0.1 and ::1,
# because `host=localhost` tries ::1 first on Windows and stalls on every connect if it is not bound.
db:
	docker start rlsp-pg || docker run -d --name rlsp-pg -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:5432:5432 -p "[::1]:5432:5432" pgvector/pgvector:pg17

test:
	$(PY) -m pytest -q

probe:
	$(PY) -m rlsproof.run --variant $(TARGET) --leak-probes $(PROBES)

# The leaky variant must be caught: rlsproof exits 1 there, so bench succeeds only on exit 1.
# The check is in Python because `; test $$? -eq 1` inverts when make runs recipes with cmd.exe.
# Exit 1 alone is not enough: a Python crash (DB down, import error) also exits 1. So the
# summary line that main() prints after a full run must be there too.
bench:
	$(PY) -c "import subprocess, sys; p = subprocess.run([sys.executable, '-m', 'rlsproof.run', '--variant', 'leaky', '--leak-probes', '$(PROBES)'], capture_output=True, text=True); print(p.stdout, p.stderr); sys.exit(not (p.returncode == 1 and ' finding(s)' in p.stdout))"

# Keeps the leak probes on: recall writes the same fixed.md as probe, and a run with
# --leak-probes 0 would replace the report that holds the leak bound.
recall:
	$(PY) -m rlsproof.run --variant fixed --leak-probes $(PROBES) --recall

all: test bench probe recall

e2e leakyrag-selftest baselines verify-results:
	@$(PY) -c "import sys; print('make $@: not built yet; see $(PLAN)'); sys.exit(2)"
```

- [ ] **Step 2: Check the pending targets and parsing**

Run: `make leakyrag-selftest; echo "exit=$?"`
Expected: `make leakyrag-selftest: not built yet; see docs/superpowers/plans/…`, then make reports Error 2, and `exit=2`.

Run: `make -n bench`
Expected: prints the `python -c "import subprocess, sys; …"` line with `'3000'` as the last list item.

Run: `make db` twice.
Expected: both runs exit 0. The second prints `rlsp-pg` (from `docker start`). A container made before this Makefile is still bound to all interfaces; run `docker rm -f rlsp-pg` once so `make db` makes it again on `127.0.0.1`. `make db` returns before Postgres accepts connections, so wait a few seconds before the first `make test`.

On Windows, run the three checks above and Step 5 **twice: once from Git Bash and once from PowerShell.** The results must be the same. From PowerShell, make runs recipes with `cmd.exe` and shows no error when a recipe uses `sh` syntax. The recipe shapes were tried in a scratch Makefile on 2026-12-14 with a stand-in child process and gave the same exit codes in both shells. `bench`: child prints the summary and exits 1 → make 0; child crashes (exit 1, no summary) → make 2; child prints the summary and exits 0 → make 2. Pending target → make 2. They have not run against the real `rlsproof.run` or on ubuntu.

- [ ] **Step 3: Point CI at the Makefile**

In `.github/workflows/ci.yml` replace the three run steps (pytest, leaky report, fixed gate) with:

```yaml
      - name: Tests (leaky must fail every planted check, fixed must pass)
        run: make test
      - name: Bench on the leaky variant (must be caught)
        run: make bench
      - name: Gate on the fixed variant, with recall benchmark
        run: make recall
```

`make recall` runs the leak probes and the recall benchmark in one run, as the old CI command did, and exits 1 on any finding. Do not add `make probe TARGET=fixed` before it: that only runs the same 3,000 probes twice.

Change the summary step to `cat results/20*-*/fixed.md results/20*-*/leaky.md >> "$GITHUB_STEP_SUMMARY"` and the artifact `path:` to `results/`. Use `20*-*`, not `*-*`: the wider glob also picks up `results/legacy-v0.1/fixed.md`.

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

Replace only the command block. Keep the text and examples that follow it (the `curl` example) as they are.

- [ ] **Step 5: Run the Phase 0 exit command**

Run: `make test && make bench && make probe TARGET=fixed; echo "exit=$?"`
Expected: pytest all green; the leaky run prints 10 findings and `bench` passes because that run exited 1; the fixed run prints `fixed: 0 finding(s), 0 static finding(s), leak bound 0/3000`; `exit=0`.

From PowerShell run: `make test bench probe TARGET=fixed; "exit=$LASTEXITCODE"`
Expected: the same output and `exit=0`.

Negative check 1 (a clean leaky run must fail the gate). In `rlsproof/run.py`, change the `sys.exit(...)` line at the end of `main()` to `sys.exit(0)`. Do not commit it. Run `make bench` from Git Bash and from PowerShell.
Expected in both: `make: *** [Makefile:…: bench] Error 1` and a non-zero exit.
Then restore the file: `git checkout rlsproof/run.py`.

Negative check 2 (a crash must fail the gate). Point `RAG_DSN` at a closed port for one command. Git Bash: `RAG_DSN="host=localhost port=1 user=postgres dbname=postgres" make bench; echo "exit=$?"`. PowerShell: set `$env:RAG_DSN` to the same string, run `make bench`, then set it back.
Expected in both: a connection traceback, `Error 1` from make, and a non-zero exit.

Report check: run `make all`, then `grep -c "Leak bound" results/20*-*/fixed.md`.
Expected: `1`. This proves `make recall` did not replace the fixed report with one that has no leak bound.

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

Run: `grep -rn "LR-[0-9][0-9]" --include=*.py --include=*.sql --include=*.json --include=*.md . | grep -vE "docs/(superpowers|audit)/|CLAUDE\.md"`
The hits to change are in `app/db.py` (lines 8 and 48), `variants/leaky/schema.sql` (comments), `variants/leaky/settings.json` and `README.md`. Replace each LR ID with the target ID from the mapping. Leave the "v0.1 ID" column of `docs/flaws.md`, the "v0.1" column of `CLAUDE.md` §7 and everything in `docs/audit/` alone: they are the record of the old IDs. In `README.md`, change "10 planted flaws" to "10 planted flaws (F01–F03, F05–F07, X01–X04; F07 is partial; F04 and F08–F12 are planned)". Mark F07 "(partial)" in `docs/flaws.md` too: v0.1 plants it as a definer function, not as the caller-filter-only flaw the master plan describes (CLAUDE.md §7). Results tables stay as they are, because they come from `results/legacy-v0.1/`.

- [ ] **Step 5: Verify, then commit**

Run: `make test && make bench; echo "exit=$?"`
Expected: `exit=0`.

```bash
git add -A tests docs/flaws.md app variants README.md
git commit -m "refactor: adopt F01-F12 / X01-X04 flaw IDs from the master plan"
```

### Task 5: Update CLAUDE.md to the new layout

**Files:**
- Modify: `CLAUDE.md` (§4 note, §5 "Now" column, §7 table header note, §12)

- [ ] **Step 1: Edit by hand**

- §4, last paragraph: delete "**Before Phase 0 lands there is no Makefile**: use `pytest -q`, `python -m harness.run …`, `python -m rag.demo`." The Makefile now exists.
- §5 "Now" column: `rag/` → `app/`; `harness/` → `rlsproof/`; `reports/{fixed,leaky}.{md,json}` → `results/<date>-<sha>/{env.json, <variant>.md, <variant>.json}`, v0.1 frozen in `results/legacy-v0.1/`; Tests: add `tests/test_layout.py`, `tests/test_results.py`. Update the "(v0.1, commit `69b92e4`)" header to the Phase 0 commit.
- §7: change `"v0.1" is the old ID still used in the code until Phase 0 Task 4.` to `"v0.1" is the old ID, kept for history.`
- §12: phase line → `PHASE: 0.5 — Hardening. Exit: make lint && make test && make bench && make probe TARGET=fixed all succeed, from Git Bash and PowerShell, and CI is green.` and "Next: week 1 — Foundation."

- [ ] **Step 2: Check and commit**

Run: `grep -nE "harness|\brag/|reports/" CLAUDE.md`
Expected: only history mentions (§2 "until week 3, the oracle in `harness/seed.py`…" must now say `rlsproof/seed.py`; fix any that describe the present).

```bash
git add CLAUDE.md && git commit -m "docs: CLAUDE.md now-column and phase line after Phase 0"
```

### Phase 0 done when

- [ ] `make test && make bench && make probe TARGET=fixed` gives exit 0 locally, with its tail pasted in the summary.
- [ ] The same exit command gives exit 0 from PowerShell (`make test bench probe TARGET=fixed`), and both negative checks in Task 3 Step 5 fail in both shells.
- [ ] `grep -c "Leak bound" results/20*-*/fixed.md` gives 1 after `make all`.
- [ ] CI is green on the pushed branch. This is the first proof of the recipes under ubuntu `sh`.
- [ ] Task 5 committed: CLAUDE.md §5 "Now" column and §12 phase line say Phase 0.5.

---

## Decisions (the user decides; none blocks Phase 0 or Phase 0.5 code)

Decided 2026-12-14, each as recommended below: C1 = `memberships` lookup, C7 = deleted row, C4 = Apache-2.0.

| ID | Question | Recommendation | Needed by |
|---|---|---|---|
| C1 | Do fixed-variant policies read tenant and groups from the JWT `app_metadata` (CLAUDE.md §2.4, master plan) or from the `memberships` table (v0.1 code)? | Keep `memberships`, with every `auth.uid()` wrapped as `(select auth.uid())`, and change CLAUDE.md §2.4 to say so. Reason: X01 and the week-5 Option 2 pivot are about revocation. A JWT claim stays valid until the token refreshes, so an `app_metadata` fixed variant would fail its own revoked-user probe. Cost, not measured: the policies are correlated `exists` subqueries, so expect one `documents` probe plus one `memberships` probe per candidate row scanned, unless the planner flattens them; week 7 measures it with `EXPLAIN (ANALYZE, BUFFERS)` at the three tenant sizes. Strongest argument against: a JWT claim gives the planner a constant tenant it can use with a partial index or partition, and Supabase's docs steer users to `app_metadata`, so the table form is a less typical reference. If chosen: keep the `memberships` policy at own rows only (`user_id = (select auth.uid())`), with SELECT as the only grant to `authenticated`. A wider policy recurses, and the usual fix is a definer helper, which is the F01 pattern. Both the database and the security reviewer reached this recommendation without being shown it. | before the week-1 plan is written |
| C7 | Revocation model in the fixed app: membership row deleted (CLAUDE.md §6) or `memberships.revoked_at` set (v0.1 code)? Week 1 writes the policies and their pgTAP tests, so this cannot wait for week 3. | Deleted row. It matches CLAUDE.md §6 and takes one predicate out of every policy. Keep `revoked_at` as the X01 extended case, with a pgTAP test for both a null and a future value. | before the week-1 plan is written |
| C4 | License: Apache-2.0 (in `LICENSE` and git history) or MIT (ledger "Definition of done")? | Keep Apache-2.0 and correct the ledger. | Phase 0.5 |

## Phase 0.5: Hardening (after Phase 0, before week 1)

Phase 0.5 fixes what the audit found in tooling, CI and wording. It adds no flaw, probe or schema change. Like each week, it gets its own detailed plan (`docs/superpowers/plans/<date>-phase-0.5-hardening.md`) when it starts. One commit per row.

| # | Change | Audit source | Proof |
|---|---|---|---|
| 1 | Target guard, first because the risk is data loss: `create_database` runs `drop database … with (force)` on whatever `RAG_DSN` names. In `app/db.py::connect`, allow a host that is empty, a socket path, `localhost`, `127.0.0.1` or `::1`; any other host must be listed in the `ALLOWED_TARGETS` environment variable, or `connect` raises before it opens a connection. Test first. Known limit: a local tunnel to a hosted database passes | CLAUDE.md §2.7; traceability I | new test: a hosted-looking DSN (keyword form, `postgresql://` URI, host list, `hostaddr`, `PGHOST` with no host in the DSN) raises before any connect; `make test` green |
| 2 | Python 3.12 pinned with uv: `pyproject.toml`, `uv.lock`, `.python-version`; `make setup` runs `uv sync`; `env.json` gains the lockfile hash, a `schema_version`, and `git_dirty` (true when `git status --porcelain` is not empty); each run also records its variant, probe count, recall flag and embedder, in a file per variant or a list, because today every run in a folder overwrites one `env.json` (Phase 0 review); `git_sha()` is read once per run | B12, C5; traceability D | `uv sync --locked` exits 0; `make test` green on 3.12; test: `env_record` has the three new keys |
| 3 | ruff config; `mypy --strict` on `rlsproof/`; `make lint`; pre-commit running ruff; a lint/type CI job with `actionlint` that runs before the DB job | traceability G | `make lint` exits 0 |
| 4 | CI: actions pinned by commit SHA; `permissions: contents: read`; `persist-credentials: false` on checkout; `concurrency` group; Postgres image pinned by digest (`sha256:5b07d56d…` from baseline §1; first check it is a pullable repo digest, not a local image ID) and written to `env.json`; pinned gitleaks step with `fetch-depth: 0`; Dependabot for actions and pip. The 3,000-probe and recall jobs run on `main` and nightly; pull requests run tests and a short bench | baseline suspect 7, B13; traceability G | CI green; `grep -nE "uses: .*@v[0-9]" .github/workflows/` returns nothing; `grep -rn -e pull_request_target -e "secrets\." .github/workflows` returns nothing |
| 5 | `encoding="utf-8"` on every `write_text` / `read_text` in `rlsproof/` and `app/`, test first (a report with an en dash must decode as UTF-8) | B2 | new test fails before, passes after, on Windows |
| 6 | `.github/modernize/` added to the root `.gitignore`. It holds an editor extension's telemetry hook and a path with the local user name. It was never tracked, so no history rewrite is needed | baseline §3 last row | `git check-ignore -v .github/modernize/x` names the root `.gitignore`; `git ls-files .github/modernize` and `git log --all --oneline -- .github/modernize` print nothing |
| 7 | README wording. Line 3: replace "proves … never returns" with the bound wording from CLAUDE.md §2.2, linked to `results/legacy-v0.1/fixed.md`. Line 43: keep the figures, which come from that file, and add the caveat that the 3,000 probes include ones Postgres denied outright (anon has no grants on the fixed variant) and that the bound is one pooled figure, not per path; both are fixed in week 3 (B6). Add no new number | traceability J; B6 | `grep -ni -e proves -e "never returns" -e leak-proof -e guaranteed -e "\bsecure\b" README.md` returns nothing; line 43 links to the results file |
| 8 | CLAUDE.md §11: apply the three changes in `docs/audit/skill-registry.md` §6; §3: local default DSN note (`RAG_DSN` is required on Windows) | C9, C10, baseline §1 | every skill and agent named in §11 is in the session's lists |
| 9 | License per decision C4 | C4, B14 | `LICENSE`, README and ledger agree |

Exit: `make lint && make test && make bench && make probe TARGET=fixed` gives exit 0 from Git Bash and from PowerShell, and CI is green.

Not in Phase 0.5, on purpose: the exact zero-leak bound (C3), denied probes counted in N (B6) and the `pooled_session` cleanup (B10) change verifier results, so they land in week 3 with tests. The reviewers checked this deferral: 3/N is slightly larger than the exact bound, so the v0.1 figure errs on the loose side, and B10 cannot hide a leak on the fixed variant, which sets claims per transaction. B6 is the one that touches a published line, which is why row 7 adds the caveat now. The fixed-schema defects (B3, B9) land in week 1 with pgTAP tests.

---

## Weeks 1–10: roadmap

Each week starts by writing `docs/superpowers/plans/<date>-week-N-<topic>.md` with `superpowers:writing-plans`, from this table, the master plan and the open rows in `docs/audit/traceability.md` for that week. The exit command must pass before the next week starts. Exits add up: every week's exit also includes `make test && make bench && make probe TARGET=fixed`, so a schema change in one part cannot leave the verifier or the leaky variant broken. If a week misses its exit, the next week fixes it first and scope is cut from the end (Edge Function path first, then the concurrency probe).

| Week | Build | Exit (must pass) | Lead skills (see CLAUDE.md §11) |
|---|---|---|---|
| 1 | `supabase init`; fixed schema → `supabase/migrations/` on the real auth schema; pgTAP test per policy; reproduce definer, view and bypass-role leaks on scratch migrations; re-check F06 on real auth in both forms (JWT `user_metadata` set through `updateUser` + token refresh, and SQL `auth.users.raw_user_meta_data`), and record whether Splinter 0015 matches each; pin CLI and image versions. From the audit and review, in this order so each policy is written once: (1) apply decisions C1 and C7; (2) `vector` created `with schema extensions` in the first migration, and the shim kept out of `supabase/migrations/`; (3) rename columns to CLAUDE.md §6 (C8), and update `rlsproof/seed.py` and the leaky schema with them; (4) policies with `auth.uid()` / `auth.jwt()` wrapped as `(select …)`; (5) an index on every foreign key, drop `memberships_user` (it repeats the primary-key prefix), and an `ON DELETE` rule on every foreign key to `auth.users`; (6) tenant match on sections: the trigger from CLAUDE.md §6, or a composite foreign key `(document_id, tenant_id)`. Choose in the week-1 plan: an invoker trigger reads the parent row under the caller's RLS, and a definer trigger must not sit in an exposed schema; (7) re-check the pgvector 1.0.0 changelog (C2). Verify on the real stack and record in `docs/repro.md`, none of it shown yet: `postgres` has BYPASSRLS, so pgTAP must `set local role` and F03 needs a created non-bypass owner role; default privileges in `public` grant to `anon`; the real `auth.uid()` honors `request.jwt.claims` set by `set_config` | `supabase test db` green with these named pgTAP tests: each policy allows and denies as the manifest says; a revoked user reads 0 rows; `anon` reads 0 rows; an `authenticated` insert fails; a section whose tenant differs from its document is rejected when inserted as `service_role`; FORCE binds the owner role; deleting a user removes the membership. Splinter on the fixed stack shows 0 `auth_rls_initplan`, 0 `extension_in_public` and 0 `unindexed_foreign_keys`; `docs/repro.md` with versions | tdd, postgres-patterns, database-migrations; reviewer `ecc:database-reviewer` |
| 2 | Ingest (PDF/Markdown); fastembed bge-small 384-d; `match_sections` hybrid + RRF with `SET hnsw.iterative_scan = relaxed_order`; cited answer endpoint; free-tier demo. Hosted demo moved to before release (A1). From the review: rank with `row_number() over (order by …)`, not `over ()`, and re-sort after a `relaxed_order` scan (v0.1 relies on subquery order); first check in a repro that a function-level `SET hnsw.iterative_scan` is accepted on pgvector 1.0.0; move the session-scope claims mode (the F05 mechanism, `claims_scope="session"` in `as_caller`) out of `app/` into the verifier, so no flaw pattern stays in app code | `make e2e`: 20 questions, every citation is a returned chunk ID; a test that RRF ranks match exact-search ranks; `grep -n "claims_scope" app/` returns nothing | fastapi-pro; `ecc:rag-pipeline-reviewer` |
| 3 | Canary generator + exact-search validator (exit 3 on invalid); identities A, A2, B, anon, revoked, server; split `variants/leaky` into `leakyrag/flaws/` F01–F03, F05, F06 (F04 is week 4) + twins + `manifest.json` + `selftest.py`; F06 also as a definer helper that reads `auth.users.raw_user_meta_data`, which Splinter 0015 missed in the week-1 repro (`docs/repro.md`). From the audit and review, each with a failing test first: exact bound `1 - 0.05 ** (1 / N)` in place of 3/N (C3, B7); denied probes and probes aimed at rows that no longer exist reported apart and kept out of N, with a bound per path (B6); `pooled_session` cleanup in `finally` (B10; the test forces an exception before the cleanup line, and the next probe on that connection must see empty claims); a crash exits with its own code, not 1, and CLAUDE.md §9 lists it; decide whether static findings alone give exit 1 (today only pytest enforces them); CI grep test that no flaw pattern is in fixed paths (`security definer`, `using (true)`, `user_metadata`, session-level `set_config`, a view without `security_invoker`) | `make leakyrag-selftest` passes for F01–F03, F05 and F06; a probe whose canary is not in the exact top-k gives exit 3 | tdd, security-review; `ecc:security-reviewer` |
| 4 | F04 and F07–F12 + twins (F04 Edge Function, F07 rebuilt as the caller-filter-only flaw, F08 FTS definer, F09 composite foreign key missing, F10 group collision, F11 context re-fetch, F12 recall "fix"); F05 concurrency harness on Supavisor 6543 (no Supavisor claim unless a run shows bleed there; the docs say session `SET` is "not supported", which is not the same as "leaks", C12); X01–X04 as extended flaws | selftest passes for every kept flaw (Gate 1); dropped flaws recorded with reason | tdd, systematic-debugging (F05) |
| 5 | Pinned runners for Splinter (by commit SHA, not `main`), rlsgrid, SupaShield; run on all 24 variants on the real CLI stack, not the shim (some Splinter lints cannot fire on the shim). First signal only, one run on the shim, matched by lint and not checked flaw by flaw: Splinter flagged F01, F02 and F06, flagged the v0.1 F07 function only for being a definer function (lints 0028/0029), not for trusting the caller's tenant argument, and missed F03 and F05 | `results/baselines/grid.csv` committed; `docs/decision-wk5.md` with the kill-point call | search-first; Supabase MCP `search_docs` + `web-fetch` agent (`ecc:docs-lookup` needs Context7, which is not connected) |
| 6 | rlsproof discover (pg_proc / pg_views / pg_class), seed, probe RPC / view / direct SQL in both pooler modes; oracle from manifest. From the audit: the verifier must not reuse the app's answer path, which swallows `InsufficientPrivilege` (B11); every path reports its own N, leaks and bound, with the count of queries really executed per cell | catches all flaws on RPC, view and SQL paths; 0 false positives on twins; report shows N per path | tdd, python-testing; `ecc:python-reviewer`, `ecc:silent-failure-hunter` |
| 7 | Edge Function + answer-context probes; recall study (3 sizes × 4 settings × ≥ 200 queries, latency p50/p95); `rlsproof/stats.py` Wilson + bootstrap; CI recall gate (exit 2). From the audit: identical runs differ by one hit (0.25 pt at 40 queries, B1), so state a tolerance per cell or make the HNSW build repeatable, and write the choice in `docs/methodology.md`; Wilson over full-recall queries, not over chunk hits; `ef_search=200`, not 400 (C6); measure the per-row policy cost from decision C1 with `EXPLAIN (ANALYZE, BUFFERS)` at the three tenant sizes, and whether the partial-index setting can use the tenant; count short results from `match_sections_for_tenant`, which filters by tenant after fusion | `make bench` and `make recall` produce committed results; two `make recall` runs agree within the stated tolerance | `ecc:benchmark` (latency), `ecc:python-testing` (stats on known inputs); `ecc:performance-optimizer`, `ecc:python-reviewer` |
| 8 | GitHub Action, SARIF 2.1.0, pgTAP replay emitter, Markdown report; README limits; `SECURITY.md` | Action green on a fresh demo repo in ≤ 10 lines of YAML | github-actions-templates; `ecc:code-reviewer` |
| 9 | Write-up generated from `results/`; charts; demo video; Upwork demand test | every number in the write-up links to a results file; `make verify-results` green | article-writing, dataviz, simple-english |
| 10 | 2 pilot runs with written permission; offers published | pilot reports delivered privately; portfolio item live | `ecc:opensource-sanitizer`, upwork-small-jobs |

Kill point (end of week 5): if baselines miss ≤ 2 of the 13 database-layer flaws, stop the verifier build, publish LeakyRAG as a benchmark, and move weeks 6–10 to deletion and revocation probes (Option 2), starting from X01 and X03.
