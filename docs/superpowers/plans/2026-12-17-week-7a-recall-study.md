# Week 7a Recall Study Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure recall@10 of the RLS-filtered HNSW search for three tenant sizes under five cells, with bootstrap and Wilson CIs and latency, gate CI on the shipped setting (exit 2), and prove two runs agree within a stated tolerance.

**Architecture:** `rlsproof/recall_corpus.py` builds a seeded text corpus and caches its real-model vectors. `rlsproof/recall.py` is rewritten: pure functions turn raw per-query rows into cells, the gate and CSV; a DB part loads the bench database, runs every cell as each tenant's user and writes `recall.jsonl`, `recall.csv` and `explain/`. `rlsproof/run.py` wires the gate into the exit code (crash 4 > leak 1 > invalid 3 > recall 2 > clean 0). `rlsproof/recall_agree.py` compares two runs.

**Tech Stack:** Python 3.12, psycopg 3, numpy, fastembed `BAAI/bge-small-en-v1.5` (pinned in `app/embed.py`), pgvector 0.8+ on `pgvector/pgvector:pg17`, pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-week-7a-recall-study-design.md`

## Global Constraints

- Worktree: `d:/Project/Portifolio Projects/Upwork_Projects/rls-proof-rag-wk7a`, branch `feat/week-7a-recall`. Run every command from there. The branch starts at `dfb0b86`, the verified week 6 tip; rebase onto `main` after week 6 (`feat/week-6-discover-probes`) is merged.
- `RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"` (Windows has no usable default). Docker Desktop running and `make db` up before any DB test.
- Only one session may run DB commands at a time: they share the scratch databases.
- pytest always uses the hashing embedder (`tests/conftest.py` sets `RAG_EMBEDDER=hashing`). Only `make recall` uses the real model.
- Statistics only through `rlsproof/stats.py` (CLAUDE.md §8). Bootstrap: 10,000 resamples, fixed seed `SEEDS["bootstrap"] = 2026`.
- Gate: fail if any bench tenant's `iterative` cell has a lower Wilson bound for full recall below 0.90.
- Exit precedence: crash 4 > leak 1 > invalid 3 > recall 2 > clean 0. Argparse usage errors exit 4.
- No change to `supabase/migrations/` or `db/`. Partial indexes exist only in the bench database `rlsp_bench`.
- `make lint` (ruff + `mypy --strict` on `rlsproof/`) must stay clean after every task.
- Commits: conventional messages, no co-author line.

---

## File map

| File | Responsibility |
|---|---|
| `rlsproof/stats.py` | add `bootstrap_mean_ci` |
| `rlsproof/recall_corpus.py` (new) | seeded corpus, corpus hash, cached vectors |
| `rlsproof/recall.py` (rewrite) | pure: rows → cells, gate, short rates, EXPLAIN summary, CSV; DB: build, measure, write outputs |
| `rlsproof/recall_agree.py` (new) | compare two runs' `recall.csv` |
| `rlsproof/run.py` | exit code 2, argparse → 4, recall section of the report, env meta |
| `rlsproof/results.py` | `SEEDS["bootstrap"]`, `SCHEMA_VERSION = 4` |
| `docs/methodology.md` (new) | how the study is run, the agreement rule |
| `Makefile`, `.github/workflows/ci.yml`, `CLAUDE.md` | `OUT=` for `recall`; caches; docs |
| tests | `tests/test_stats.py`, `tests/test_recall.py` (new), `tests/test_recall_agree.py` (new), `tests/test_run_exit.py`, `tests/test_results.py` |

---

### Task 1: Bootstrap CI in stats

**Files:**
- Modify: `rlsproof/stats.py`
- Test: `tests/test_stats.py`

**Interfaces:**
- Produces: `bootstrap_mean_ci(values: Sequence[float], resamples: int = 10_000, seed: int = 0) -> tuple[float, float]`

- [ ] **Step 1: Write the failing tests** (append to `tests/test_stats.py`; add `bootstrap_mean_ci, wilson` to its import from `rlsproof.stats`)

```python
def test_bootstrap_constant_has_zero_width():
    lo, hi = bootstrap_mean_ci([0.7] * 50, seed=1)
    assert lo == pytest.approx(0.7) and hi == pytest.approx(0.7)


def test_bootstrap_same_seed_same_ci():
    v = [i / 10 for i in range(11)]
    assert bootstrap_mean_ci(v, seed=3) == bootstrap_mean_ci(v, seed=3)


def test_bootstrap_contains_the_mean():
    v = [0.0, 0.0, 1.0, 1.0, 1.0, 0.5, 0.2, 0.9] * 10
    lo, hi = bootstrap_mean_ci(v, seed=5)
    assert 0.0 <= lo < sum(v) / len(v) < hi <= 1.0


def test_bootstrap_needs_values():
    with pytest.raises(ValueError):
        bootstrap_mean_ci([], seed=1)


def test_wilson_edges():
    lo, hi = wilson(0, 200)
    assert lo == 0.0 and 0.0 < hi < 0.02
    lo, hi = wilson(200, 200)
    assert hi == 1.0 and 0.98 < lo < 1.0
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_stats.py -v`
Expected: ImportError, `bootstrap_mean_ci` not defined.

- [ ] **Step 3: Implement** (in `rlsproof/stats.py`; add `from collections.abc import Sequence` and `import numpy as np` at the top)

```python
def bootstrap_mean_ci(values: Sequence[float], resamples: int = 10_000, seed: int = 0) -> tuple[float, float]:
    """Percentile 95% CI of the mean, resampling the values with replacement (CLAUDE.md §8)."""
    if len(values) == 0:
        raise ValueError("needs at least one value")
    a = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    means = a[rng.integers(0, len(a), size=(resamples, len(a)))].mean(axis=1)
    return (float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)))
```

- [ ] **Step 4: Run to verify they pass**

Run: `uv run pytest tests/test_stats.py -v && make lint`
Expected: all pass; lint clean.

- [ ] **Step 5: Commit**

```bash
git add rlsproof/stats.py tests/test_stats.py
git commit -m "feat(stats): bootstrap CI of the mean"
```

---

### Task 2: Seeded corpus and cached vectors

**Files:**
- Create: `rlsproof/recall_corpus.py`
- Test: `tests/test_recall.py` (new)

**Interfaces:**
- Consumes: `app.embed.embed(text) -> np.ndarray`, `app.embed.DIM`
- Produces: `Corpus(seed: int, rows: tuple[str, ...], row_topics: tuple[int, ...], queries: tuple[str, ...])`; `build_corpus(seed: int, n_rows: int, n_queries: int) -> Corpus`; `corpus_hash(c: Corpus) -> str`; `load_vectors(c: Corpus, cache_dir: Path = CACHE_DIR) -> tuple[np.ndarray, np.ndarray, str]` (row vectors, query vectors, sha256 of the cache file); `CACHE_DIR`.

- [ ] **Step 1: Write the failing tests** (`tests/test_recall.py`)

```python
"""Week 7a recall study: corpus, cell math, gate, outputs."""
import pytest

from rlsproof import recall_corpus as rc


def test_corpus_is_deterministic():
    a, b = rc.build_corpus(1, 300, 20), rc.build_corpus(1, 300, 20)
    assert a == b and rc.corpus_hash(a) == rc.corpus_hash(b)
    assert rc.corpus_hash(rc.build_corpus(2, 300, 20)) != rc.corpus_hash(a)


def test_corpus_sizes_and_queries_are_new_text():
    c = rc.build_corpus(1, 300, 20)
    assert len(c.rows) == len(c.row_topics) == 300 and len(c.queries) == 20
    assert not set(c.queries) & set(c.rows)
    assert set(c.row_topics) <= set(range(rc.TOPICS))


def test_vectors_are_cached(tmp_path, monkeypatch):
    c = rc.build_corpus(1, 30, 4)
    rows, queries, sha = rc.load_vectors(c, tmp_path)
    assert rows.shape == (30, 384) and queries.shape == (4, 384)
    monkeypatch.setattr(rc, "embed", lambda text: pytest.fail("embedded again"))
    rows2, _, sha2 = rc.load_vectors(c, tmp_path)
    assert sha2 == sha and (rows2 == rows).all()
    assert len(list(tmp_path.glob("vectors-hashing-1-30-4-*.npy"))) == 1
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_recall.py -v`
Expected: ImportError, no module `rlsproof.recall_corpus`.

- [ ] **Step 3: Implement** (`rlsproof/recall_corpus.py`)

```python
"""Seeded text corpus for the recall study (week 7a spec, Data).

64 topics = 16 domains x 4 aspects. A row is 12 words (7 domain, 3 aspect, 2 filler); a query is
6 words (4 domain, 2 aspect), so a query never equals a row. Vectors come from the pinned model
(or the hashing embedder under pytest) and are cached under a name that carries the corpus hash.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.embed import DIM, embed

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".cache" / "recall"

DOMAINS: tuple[tuple[str, ...], ...] = (
    ("invoice", "billing", "payment", "refund", "tax", "receipt", "currency", "ledger"),
    ("password", "login", "account", "session", "token", "reset", "credential", "lockout"),
    ("shipment", "warehouse", "carrier", "parcel", "tracking", "pallet", "customs", "freight"),
    ("patient", "clinic", "dosage", "diagnosis", "nurse", "prescription", "ward", "allergy"),
    ("contract", "clause", "liability", "signature", "renewal", "termination", "lawyer", "indemnity"),
    ("server", "outage", "latency", "deploy", "rollback", "cluster", "alert", "uptime"),
    ("recipe", "oven", "flour", "butter", "simmer", "spice", "dough", "garnish"),
    ("salary", "payroll", "bonus", "overtime", "leave", "pension", "timesheet", "benefits"),
    ("lease", "tenant", "landlord", "deposit", "rent", "repair", "inspection", "utilities"),
    ("satellite", "orbit", "antenna", "telemetry", "launch", "payload", "thruster", "ground"),
    ("vaccine", "trial", "placebo", "cohort", "endpoint", "enrollment", "protocol", "efficacy"),
    ("tractor", "harvest", "irrigation", "soil", "fertilizer", "seed", "crop", "yield"),
    ("guitar", "chord", "melody", "tempo", "rehearsal", "amplifier", "lyrics", "concert"),
    ("flight", "boarding", "luggage", "runway", "pilot", "gate", "delay", "airline"),
    ("mortgage", "interest", "loan", "credit", "collateral", "lender", "appraisal", "escrow"),
    ("classroom", "teacher", "homework", "exam", "syllabus", "grade", "lecture", "student"),
)
ASPECTS: tuple[tuple[str, ...], ...] = (
    ("policy", "rule", "requirement", "approval", "standard", "compliance", "guideline", "audit"),
    ("error", "failure", "problem", "complaint", "incident", "defect", "warning", "issue"),
    ("deadline", "schedule", "calendar", "weekly", "quarter", "monday", "overdue", "timeline"),
    ("cost", "budget", "price", "discount", "estimate", "expense", "quote", "savings"),
)
FILLER = ("the", "team", "notes", "update", "about", "with", "for", "this")
TOPICS = len(DOMAINS) * len(ASPECTS)


@dataclass(frozen=True)
class Corpus:
    seed: int
    rows: tuple[str, ...]
    row_topics: tuple[int, ...]
    queries: tuple[str, ...]


def _text(rng: np.random.Generator, topic: int, n_domain: int, n_aspect: int, n_filler: int) -> str:
    d, a = DOMAINS[topic // len(ASPECTS)], ASPECTS[topic % len(ASPECTS)]
    words = [*rng.choice(d, n_domain), *rng.choice(a, n_aspect), *rng.choice(FILLER, n_filler)]
    rng.shuffle(words)
    return " ".join(str(w) for w in words)


def build_corpus(seed: int, n_rows: int, n_queries: int) -> Corpus:
    rng = np.random.default_rng(seed)
    topics = [int(t) for t in rng.integers(0, TOPICS, n_rows)]
    rows = tuple(_text(rng, t, 7, 3, 2) for t in topics)
    queries = tuple(_text(rng, int(t), 4, 2, 0) for t in rng.integers(0, TOPICS, n_queries))
    return Corpus(seed, rows, tuple(topics), queries)


def corpus_hash(c: Corpus) -> str:
    return hashlib.sha256(("\n".join(c.rows) + "\n--\n" + "\n".join(c.queries)).encode()).hexdigest()


def load_vectors(c: Corpus, cache_dir: Path = CACHE_DIR) -> tuple[np.ndarray, np.ndarray, str]:
    """(row vectors, query vectors, sha256 of the cache file). Embeds once, then reads the cache."""
    embedder = os.environ.get("RAG_EMBEDDER", "fastembed")
    name = f"vectors-{embedder}-{c.seed}-{len(c.rows)}-{len(c.queries)}-{corpus_hash(c)[:12]}.npy"
    path = cache_dir / name
    if not path.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        allv = np.stack([embed(t) for t in (*c.rows, *c.queries)]).astype(np.float32)
        tmp = path.with_suffix(".tmp.npy")
        np.save(tmp, allv)
        tmp.replace(path)          # a killed run never leaves a half-written cache file
    allv = np.load(path)
    if allv.shape != (len(c.rows) + len(c.queries), DIM):
        raise RuntimeError(f"{path} has shape {allv.shape}, expected {(len(c.rows) + len(c.queries), DIM)}")
    return allv[: len(c.rows)], allv[len(c.rows):], hashlib.sha256(path.read_bytes()).hexdigest()
```

- [ ] **Step 4: Run to verify they pass**

Run: `uv run pytest tests/test_recall.py -v && make lint`
Expected: 3 passed; lint clean.

- [ ] **Step 5: Commit**

```bash
git add rlsproof/recall_corpus.py tests/test_recall.py
git commit -m "feat(recall): seeded text corpus with cached vectors"
```

---

### Task 3: Cells, gate and CSV from raw rows (pure functions)

**Files:**
- Modify: `rlsproof/recall.py` (add the pure part at the top; the old `build`/`run` stay until Task 4)
- Test: `tests/test_recall.py`

**Interfaces:**
- Consumes: `bootstrap_mean_ci`, `wilson`
- Produces (all in `rlsproof.recall`):
  - constants `SETTINGS: dict[str, dict[str, Any]]` (`ef40`, `ef200`, `iterative`), `PARTIAL = ("partial_rls", "partial_literal")`, `GATED = "iterative"`, `FOR_TENANT = "for_tenant"`, `GATE_FLOOR = 0.90`, `CSV_FIELDS: list[str]`
  - `query_row(tenant: str, setting: str, query_id: int, got: list[int], truth: list[int], latency_ms: list[float]) -> dict[str, Any]`
  - `summarize(rows: list[dict[str, Any]], tenant_rows: dict[str, int], index_used: dict[tuple[str, str], bool], seed: int, resamples: int = 10_000) -> list[dict[str, Any]]` (one cell per tenant × setting, `for_tenant` rows excluded)
  - `recall_gate(cells: list[dict[str, Any]]) -> list[str]`
  - `short_rates(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]`
  - `explain_summary(plan: str) -> dict[str, float]`
  - `write_csv(path: Path, cells: list[dict[str, Any]]) -> None`, `read_csv(path: Path) -> list[dict[str, Any]]`

- [ ] **Step 1: Write the failing tests** (append to `tests/test_recall.py`)

```python
from rlsproof import recall as R


def _rows(tenant, setting, fulls, latency=(1.0, 3.0)):
    """One row per entry: True = all 10 found, False = 5 of 10 found and short."""
    out = []
    for i, f in enumerate(fulls):
        truth = list(range(10))
        got = truth if f else truth[:5]
        out.append(R.query_row(tenant, setting, i, got, truth, list(latency)))
    return out


def test_query_row_flags():
    r = R.query_row("tiny", "ef40", 0, [1, 2, 99], [1, 2, 3], [0.5])
    assert (r["hits"], r["full"], r["short"]) == (2, False, False)
    assert R.query_row("tiny", "ef40", 0, [1], [1, 2], [])["short"] is True
    with pytest.raises(ValueError):
        R.query_row("tiny", "ef40", 0, [], [], [])


def test_summarize_cell_math():
    rows = _rows("tiny", "iterative", [True] * 3 + [False]) + _rows("tiny", R.FOR_TENANT, [False])
    (c,) = R.summarize(rows, {"tiny": 200}, {}, seed=1, resamples=200)
    assert (c["tenant"], c["setting"], c["rows"], c["queries"]) == ("tiny", "iterative", 200, 4)
    assert c["mean_recall"] == pytest.approx((3 * 1.0 + 0.5) / 4)
    assert c["full_rate"] == 0.75 and c["short_rate"] == 0.25
    assert c["mean_lo"] <= c["mean_recall"] <= c["mean_hi"]
    assert (c["p50_ms"], c["gated"], c["index_used"]) == (2.0, "yes", "")


def test_summarize_partial_records_index_use():
    rows = _rows("small", "partial_literal", [True])
    (c,) = R.summarize(rows, {"small": 900}, {("small", "partial_literal"): True}, seed=1, resamples=50)
    assert (c["index_used"], c["gated"]) == ("yes", "no")


def _cell(tenant, setting, full_lo, mean=0.9, lo=0.88, hi=0.92):
    return {"tenant": tenant, "setting": setting, "full_lo": full_lo, "mean_recall": mean,
            "mean_lo": lo, "mean_hi": hi, "gated": "yes" if setting == R.GATED else "no"}


def test_gate_only_counts_the_shipped_setting():
    cells = [_cell("tiny", "ef40", 0.10), _cell("tiny", "iterative", 0.91), _cell("large", "iterative", 0.95)]
    assert R.recall_gate(cells) == []
    cells.append(_cell("small", "iterative", 0.89))
    assert R.recall_gate(cells) == ["small"]


def test_gate_without_a_gated_cell_raises():
    with pytest.raises(ValueError):
        R.recall_gate([_cell("tiny", "ef40", 0.99)])


def test_short_rates():
    s = R.short_rates(_rows("tiny", R.FOR_TENANT, [True, False, False, True]) + _rows("tiny", "ef40", [False]))
    assert (s["tiny"]["short"], s["tiny"]["queries"]) == (2, 4)
    assert s["tiny"]["lo"] < 0.5 < s["tiny"]["hi"]


def test_explain_summary():
    plan = ("Limit  (cost=1..2 rows=10) (actual time=0.1..5.0 rows=10 loops=1)\n"
            "  Buffers: shared hit=120 read=7\n"
            "  ->  Index Scan using document_sections_embedding_hnsw on document_sections s\n"
            "        Filter: (...)\n        Rows Removed by Filter: 340\n"
            "Planning:\n  Buffers: shared hit=3\nPlanning Time: 0.2 ms\nExecution Time: 5.25 ms")
    assert R.explain_summary(plan) == {"execution_ms": 5.25, "shared_hit": 120, "shared_read": 7,
                                       "rows_removed_by_filter": 340}
    with pytest.raises(ValueError):
        R.explain_summary("Limit (cost=1..2)")


def test_csv_round_trip(tmp_path):
    rows = _rows("tiny", "iterative", [True, False]) + _rows("tiny", "partial_rls", [True])
    cells = R.summarize(rows, {"tiny": 200}, {("tiny", "partial_rls"): False}, seed=1, resamples=50)
    R.write_csv(tmp_path / "recall.csv", cells)
    assert R.read_csv(tmp_path / "recall.csv") == cells
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_recall.py -v`
Expected: AttributeError, `rlsproof.recall` has no `query_row`.

- [ ] **Step 3: Implement** (in `rlsproof/recall.py`, below the imports; add `import csv`, `import re`, `from pathlib import Path`, and import `bootstrap_mean_ci` next to `wilson`)

```python
SETTINGS: dict[str, dict[str, Any]] = {
    "ef40": {"hnsw.ef_search": 40},                       # pgvector default
    "ef200": {"hnsw.ef_search": 200},                     # audit C6: 200, not 400
    "iterative": {"hnsw.iterative_scan": "relaxed_order"},  # what match_sections ships
}
PARTIAL = ("partial_rls", "partial_literal")
GATED = "iterative"
FOR_TENANT = "for_tenant"     # match_sections_for_tenant short results; not a recall cell
GATE_FLOOR = 0.90
CSV_FIELDS = ["tenant", "rows", "setting", "queries", "mean_recall", "mean_lo", "mean_hi",
              "full_rate", "full_lo", "full_hi", "short_rate", "short_lo", "short_hi",
              "p50_ms", "p95_ms", "index_used", "gated"]
_INT_FIELDS = {"rows", "queries"}
_STR_FIELDS = {"tenant", "setting", "index_used", "gated"}


def query_row(tenant: str, setting: str, query_id: int, got: list[int], truth: list[int],
              latency_ms: list[float]) -> dict[str, Any]:
    if not truth:
        raise ValueError(f"empty ground truth for {tenant}/{setting}/q{query_id}: recall is undefined")
    return {"tenant": tenant, "setting": setting, "query_id": query_id, "got": got, "truth": truth,
            "hits": len(set(got) & set(truth)), "full": set(truth) <= set(got),
            "short": len(got) < len(truth), "latency_ms": latency_ms}


def summarize(rows: list[dict[str, Any]], tenant_rows: dict[str, int],
              index_used: dict[tuple[str, str], bool], seed: int, resamples: int = 10_000) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        if r["setting"] != FOR_TENANT:
            groups.setdefault((r["tenant"], r["setting"]), []).append(r)
    cells = []
    for (tenant, setting), rs in groups.items():
        n = len(rs)
        recalls = [r["hits"] / len(r["truth"]) for r in rs]
        full, short = sum(r["full"] for r in rs), sum(r["short"] for r in rs)
        lat = [x for r in rs for x in r["latency_ms"]]
        mlo, mhi = bootstrap_mean_ci(recalls, resamples, seed)
        flo, fhi = wilson(full, n)
        slo, shi = wilson(short, n)
        cells.append({
            "tenant": tenant, "rows": tenant_rows[tenant], "setting": setting, "queries": n,
            "mean_recall": sum(recalls) / n, "mean_lo": mlo, "mean_hi": mhi,
            "full_rate": full / n, "full_lo": flo, "full_hi": fhi,
            "short_rate": short / n, "short_lo": slo, "short_hi": shi,
            "p50_ms": float(np.percentile(lat, 50)), "p95_ms": float(np.percentile(lat, 95)),
            "index_used": ("yes" if index_used[(tenant, setting)] else "no") if setting in PARTIAL else "",
            "gated": "yes" if setting == GATED else "no",
        })
    return cells


def recall_gate(cells: list[dict[str, Any]]) -> list[str]:
    """Tenants whose shipped-setting cell has a lower Wilson bound for full recall below 0.90."""
    gated = [c for c in cells if c["gated"] == "yes"]
    if not gated:
        raise ValueError("no gated cell: the recall gate cannot pass without measuring the shipped setting")
    return [c["tenant"] for c in gated if c["full_lo"] < GATE_FLOOR]


def short_rates(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r["setting"] == FOR_TENANT:
            s = out.setdefault(r["tenant"], {"short": 0, "queries": 0})
            s["short"] += r["short"]
            s["queries"] += 1
    for s in out.values():
        s["rate"] = s["short"] / s["queries"]
        s["lo"], s["hi"] = wilson(s["short"], s["queries"])
    return out


def explain_summary(plan: str) -> dict[str, float]:
    """Top-node totals of an EXPLAIN (ANALYZE, BUFFERS) text plan."""
    ex = re.search(r"Execution Time: ([\d.]+) ms", plan)
    if ex is None:
        raise ValueError("not EXPLAIN ANALYZE output: no Execution Time")
    buf = re.search(r"Buffers: shared(?: hit=(\d+))?(?: read=(\d+))?", plan)  # first one is the top node
    return {"execution_ms": float(ex.group(1)),
            "shared_hit": int(buf.group(1) or 0) if buf else 0,
            "shared_read": int(buf.group(2) or 0) if buf else 0,
            "rows_removed_by_filter": sum(int(m) for m in re.findall(r"Rows Removed by Filter: (\d+)", plan))}


def write_csv(path: Path, cells: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows(cells)


def read_csv(path: Path) -> list[dict[str, Any]]:
    with path.open(newline="", encoding="utf-8") as f:
        return [{k: (v if k in _STR_FIELDS else int(v) if k in _INT_FIELDS else float(v)) for k, v in row.items()}
                for row in csv.DictReader(f)]
```

- [ ] **Step 4: Run to verify they pass**

Run: `uv run pytest tests/test_recall.py -v && make lint`
Expected: all pass; lint clean.

- [ ] **Step 5: Commit**

```bash
git add rlsproof/recall.py tests/test_recall.py
git commit -m "feat(recall): cells, gate and CSV from raw per-query rows"
```

---

### Task 4: Run the study against the bench database

**Files:**
- Modify: `rlsproof/recall.py` (replace the old `BENCH_TENANTS` block, `_claims`, `build`, `_query`, `run`, `__main__`)
- Modify: `rlsproof/results.py` (`SEEDS`)
- Test: `tests/test_recall.py`, `tests/test_results.py`

**Interfaces:**
- Consumes: Task 2 `build_corpus`, `corpus_hash`, `load_vectors`, `CACHE_DIR`; Task 3 functions; `app.db.as_caller`, `connect`, `create_database`, `scalar`; `app.embed.to_pgvector`.
- Produces: `rlsproof.results.SEEDS == {"leak_bound": 7, "recall": 1, "bootstrap": 2026}`; `recall.run(out_dir: Path, dbname: str = "rlsp_bench", n_rows: int = 40_000, n_queries: int = 200, seed: int = SEEDS["recall"], passes: int = 5, cache_dir: Path = CACHE_DIR) -> dict[str, Any]` returning `{"pgvector", "meta", "cells", "gate_failures", "explain", "for_tenant_short"}` and writing `out_dir/recall.jsonl`, `out_dir/recall.csv`, `out_dir/explain/<tenant>.txt`. `meta` = `{corpus_seed, corpus_sha256, vectors_sha256, embedder, rows, queries_per_tenant, timed_passes, bootstrap_seed, bootstrap_resamples}`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_results.py` change the SEEDS line to:

```python
    assert env["seeds"] == SEEDS == {"leak_bound": 7, "recall": 1, "bootstrap": 2026}
```

Append to `tests/test_recall.py`:

```python
def test_run_on_a_small_bench(tmp_path):
    import json

    from app.db import connect
    out = tmp_path / "out"
    r = R.run(out, dbname="rlsp_bench_test", n_rows=2000, n_queries=5, passes=1, cache_dir=tmp_path / "cache")
    settings = {"ef40", "ef200", "iterative", "partial_rls", "partial_literal"}
    for label in ("tiny", "small", "large"):
        assert {c["setting"] for c in r["cells"] if c["tenant"] == label} == settings
        assert label in r["explain"] and (out / "explain" / f"{label}.txt").exists()
        assert r["for_tenant_short"][label]["queries"] == 5
    assert {c["index_used"] for c in r["cells"] if c["setting"] in R.PARTIAL} <= {"yes", "no"}
    assert any(c["tenant"] == "all" and c["setting"] == "unfiltered" for c in r["cells"])
    assert isinstance(r["gate_failures"], list)
    assert R.read_csv(out / "recall.csv") == r["cells"]
    rows = [json.loads(line) for line in (out / "recall.jsonl").read_text(encoding="utf-8").splitlines()]
    with connect("rlsp_bench_test") as c:
        owner = dict(c.execute("select id, tenant_id from document_sections").fetchall())
    label_of = {t: label for t, (label, _) in R.BENCH_TENANTS.items()}
    for row in rows:
        if row["tenant"] != "all":           # RLS: a tenant never gets another tenant's row
            assert {label_of.get(owner[i]) for i in row["got"]} <= {row["tenant"]}
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_recall.py::test_run_on_a_small_bench tests/test_results.py -v`
Expected: FAIL (`run()` has no `out_dir`; SEEDS lacks `bootstrap`).

- [ ] **Step 3: Implement**

`rlsproof/results.py`:

```python
SEEDS: dict[str, int] = {"leak_bound": 7, "recall": 1, "bootstrap": 2026}
```

`rlsproof/recall.py`: update the module docstring to describe the week 7a study; imports become:

```python
import contextlib
import csv
import json
import os
import re
import time
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np
import psycopg

from app.db import as_caller, connect, create_database, scalar
from app.embed import to_pgvector
from rlsproof.recall_corpus import CACHE_DIR, Corpus, build_corpus, corpus_hash, load_vectors
from rlsproof.results import SEEDS
from rlsproof.stats import bootstrap_mean_ci, wilson
```

Replace everything from `BENCH_TENANTS` to the end of the file (keep Task 3's block) with:

```python
BENCH_TENANTS = {10: ("tiny", 0.005), 11: ("small", 0.03), 12: ("large", 0.25)}
FILLER_TENANT = 13
EXACT = {"enable_indexscan": "off", "enable_bitmapscan": "off"}
VECTOR_SQL = "select id from match_sections_vector(%s::vector, 10)"
# match_sections_vector's body. A function with a SET clause is never inlined, so EXPLAIN of the
# function shows only a Function Scan; EXPLAIN its body, run as the same user, instead.
BODY_SQL = "select s.id from document_sections s order by s.embedding <=> %s::vector limit 10"
UNFILTERED_SQL = "select id from document_sections order by embedding <=> %s::vector limit 10"
FOR_TENANT_SQL = "select id from match_sections_for_tenant(%s, %s::vector, %s, 10)"
RESAMPLES = 10_000


def _literal_sql(t: int) -> str:
    # The tenant is a literal, so the planner can match the partial index's predicate.
    return f"select id from document_sections where tenant_id = {int(t)} order by embedding <=> %s::vector limit 10"


def _uid(t: int) -> UUID:
    return UUID(f"00000000-0000-4000-8000-0000000000{t:02d}")


def _claims(t: int) -> dict[str, Any]:
    return {"sub": str(_uid(t)), "role": "authenticated"}


def build(dbname: str, corpus: Corpus, row_vecs: np.ndarray, seed: int) -> dict[str, int]:
    """Fixed schema with RLS forced; one user, membership and shared document per tenant. Returns rows per label."""
    create_database(dbname)
    rng = np.random.default_rng(seed)
    ids = [*BENCH_TENANTS, FILLER_TENANT]
    shares = [s for _, s in BENCH_TENANTS.values()]
    tenants = rng.choice(ids, size=len(corpus.rows), p=[*shares, 1 - sum(shares)])
    with connect(dbname) as c, c.transaction():
        for t in ids:
            c.execute("insert into tenants values (%s, %s)", (t, f"bench-{t}"))
            c.execute("insert into auth.users (id) values (%s)", (_uid(t),))
            c.execute("insert into memberships (user_id, tenant_id, group_ids) values (%s, %s, '{everyone}')", (_uid(t), t))
            c.execute("insert into documents (id, tenant_id, owner_id, title, acl_groups) "
                      "values (%s, %s, %s, 'bench', '{everyone}')", (t, t, _uid(t)))
        with c.cursor().copy("copy document_sections (id, document_id, tenant_id, content, embedding) from stdin") as cp:
            for i, (t, text, v) in enumerate(zip(tenants, corpus.rows, row_vecs), start=1):
                cp.write_row((i, int(t), int(t), text, to_pgvector(v)))
    with connect(dbname) as c:
        c.execute("analyze")
    return {label: int((tenants == t).sum()) for t, (label, _) in BENCH_TENANTS.items()}


def _one(conn: psycopg.Connection, tenant: int | None, sql: str, params: tuple[Any, ...],
         settings: dict[str, Any]) -> tuple[list[Any], float]:
    """First column of every row, and the wall time of the statement alone, in ms."""
    ctx: contextlib.AbstractContextManager[Any] = (
        as_caller(conn, _claims(tenant)) if tenant is not None else conn.transaction())
    with ctx:
        for k, v in settings.items():
            conn.execute(f"set local {k} = {v}")
        t0 = time.perf_counter()
        got = [r[0] for r in conn.execute(sql, params).fetchall()]
        return got, (time.perf_counter() - t0) * 1000


def _cell(conn: psycopg.Connection, tenant: int | None, sql: str, params: list[tuple[Any, ...]],
          settings: dict[str, Any], passes: int) -> list[tuple[list[int], list[float]]]:
    for p in params:                               # one untimed warm-up pass
        _one(conn, tenant, sql, p, settings)
    ids: list[list[int]] = [[] for _ in params]
    lat: list[list[float]] = [[] for _ in params]
    for _ in range(passes):
        for i, p in enumerate(params):
            got, ms = _one(conn, tenant, sql, p, settings)
            if not lat[i]:
                ids[i] = got                       # the ids of the first timed pass
            lat[i].append(ms)
    return list(zip(ids, lat))


def run(out_dir: Path, dbname: str = "rlsp_bench", n_rows: int = 40_000, n_queries: int = 200,
        seed: int = SEEDS["recall"], passes: int = 5, cache_dir: Path = CACHE_DIR) -> dict[str, Any]:
    corpus = build_corpus(seed, n_rows, n_queries)
    row_vecs, q_vecs, vectors_sha = load_vectors(corpus, cache_dir)
    tenant_rows = {**build(dbname, corpus, row_vecs, seed), "all": n_rows}
    qs = [to_pgvector(v) for v in q_vecs]
    one = [(v,) for v in qs]
    (out_dir / "explain").mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    index_used: dict[tuple[str, str], bool] = {}
    explain: dict[str, dict[str, float]] = {}

    def add(label: str, setting: str, results: list[tuple[list[int], list[float]]], truth: list[list[int]]) -> None:
        rows.extend(query_row(label, setting, i, got, truth[i], lat) for i, (got, lat) in enumerate(results))

    with connect(dbname) as conn:
        version = scalar(conn, "select extversion from pg_extension where extname = 'vector'")
        if tuple(int(x) for x in version.split(".")[:2]) < (0, 8):
            raise RuntimeError(f"pgvector {version} has no iterative index scans; the gated cell needs 0.8.0+")
        # Unfiltered reference: all rows, superuser, default ef_search.
        truth_all = [_one(conn, None, UNFILTERED_SQL, p, EXACT)[0] for p in one]
        add("all", "unfiltered", _cell(conn, None, UNFILTERED_SQL, one, {}, passes), truth_all)
        truth: dict[int, list[list[int]]] = {}
        for t, (label, _) in BENCH_TENANTS.items():
            truth[t] = [_one(conn, t, VECTOR_SQL, p, EXACT)[0] for p in one]   # exact, as the same user
            for setting, st in SETTINGS.items():
                add(label, setting, _cell(conn, t, VECTOR_SQL, one, st, passes), truth[t])
            plan = "\n".join(_one(conn, t, "explain (analyze, buffers) " + BODY_SQL, one[0], SETTINGS[GATED])[0])
            (out_dir / "explain" / f"{label}.txt").write_text(plan + "\n", encoding="utf-8")
            explain[label] = explain_summary(plan)
            for i, (v, text) in enumerate(zip(qs, corpus.queries)):
                got, _ = _one(conn, t, FOR_TENANT_SQL, (t, v, text), {})
                rows.append(query_row(label, FOR_TENANT, i, got, truth[t][i], []))
        # Partial indexes only now, so they cannot change the plans of the cells above.
        for t in BENCH_TENANTS:
            conn.execute(f"create index bench_partial_{t} on document_sections "
                         f"using hnsw (embedding extensions.vector_cosine_ops) where tenant_id = {t}")
        conn.execute("analyze document_sections")
        for t, (label, _) in BENCH_TENANTS.items():
            for setting, sql, explained in (("partial_rls", VECTOR_SQL, BODY_SQL),
                                            ("partial_literal", _literal_sql(t), _literal_sql(t))):
                add(label, setting, _cell(conn, t, sql, one, {}, passes), truth[t])
                plan = "\n".join(_one(conn, t, "explain " + explained, one[0], {})[0])
                index_used[(label, setting)] = f"bench_partial_{t}" in plan

    cells = summarize(rows, tenant_rows, index_used, SEEDS["bootstrap"], RESAMPLES)
    with (out_dir / "recall.jsonl").open("w", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    write_csv(out_dir / "recall.csv", cells)
    meta = {"corpus_seed": seed, "corpus_sha256": corpus_hash(corpus), "vectors_sha256": vectors_sha,
            "embedder": os.environ.get("RAG_EMBEDDER", "fastembed"), "rows": n_rows,
            "queries_per_tenant": n_queries, "timed_passes": passes,
            "bootstrap_seed": SEEDS["bootstrap"], "bootstrap_resamples": RESAMPLES}
    return {"pgvector": version, "meta": meta, "cells": cells, "gate_failures": recall_gate(cells),
            "explain": explain, "for_tenant_short": short_rates(rows)}


if __name__ == "__main__":
    print(json.dumps(run(Path("results") / "recall-adhoc"), indent=2))
```

If `copy ... write_row` rejects the vector text, send it as `str` (it is one) and check `to_pgvector` output with `select %s::vector`; do not fall back to a slower insert loop without saying so in the commit.

- [ ] **Step 4: Run to verify they pass**

Run: `uv run pytest tests/test_recall.py tests/test_results.py -v && make lint`
Expected: all pass; lint clean. Also run `uv run pytest -q` once: the old `rlsproof.recall.run()` caller in `run.py` is fixed in Task 5, so `test_rls_proof.py` (recall=False) must still pass.

- [ ] **Step 5: Commit**

```bash
git add rlsproof/recall.py rlsproof/results.py tests/test_recall.py tests/test_results.py
git commit -m "feat(recall): five cells per tenant on a real-text bench, raw rows and EXPLAIN"
```

---

### Task 5: Exit 2, argparse exit 4, report and env

**Files:**
- Modify: `rlsproof/run.py` (`run_on` recall block and `mkdir`, `render` recall section, `EXIT_*`, `exit_code`, `main`)
- Modify: `rlsproof/results.py` (`SCHEMA_VERSION = 4`)
- Test: `tests/test_run_exit.py`

**Interfaces:**
- Consumes: Task 4 `recall.run(out_dir) -> dict` with `meta`, `cells`, `gate_failures`, `explain`, `for_tenant_short`, `pgvector`.
- Produces: `run.EXIT_RECALL = 2`; `exit_code(report)` returns 2 when `report["recall"]["gate_failures"]` is non-empty and nothing outranks it; `env.json["recall"]` holds `meta` when recall ran; `SCHEMA_VERSION == 4`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_run_exit.py`)

```python
def _recall(failures):
    return {"gate_failures": failures}


@pytest.mark.parametrize(("report", "code"), [
    ({**_report(), "recall": _recall([])}, 0),
    ({**_report(), "recall": _recall(["tiny"])}, 2),
    ({**_report(invalid=1), "recall": _recall(["tiny"])}, 3),            # invalid outranks recall
    ({**_report(leaks=1), "recall": _recall(["tiny"])}, 1),              # a leak outranks recall
])
def test_recall_gate_exit(report, code):
    assert run.exit_code(report) == code


def test_usage_error_exits_4_not_2():
    with pytest.raises(SystemExit) as e:
        run.main(["--no-such-flag"])
    assert e.value.code == 4


def test_help_exits_0(capsys):
    with pytest.raises(SystemExit) as e:
        run.main(["--help"])
    assert e.value.code == 0


def test_render_shows_the_gate():
    cell = {"tenant": "tiny", "rows": 200, "setting": "iterative", "queries": 200, "mean_recall": 0.95,
            "mean_lo": 0.93, "mean_hi": 0.97, "full_rate": 0.8, "full_lo": 0.74, "full_hi": 0.85,
            "short_rate": 0.0, "short_lo": 0.0, "short_hi": 0.02, "p50_ms": 1.5, "p95_ms": 3.25,
            "index_used": "", "gated": "yes"}
    rc = {"pgvector": "0.8.0", "cells": [cell], "gate_failures": ["tiny"],
          "explain": {"tiny": {"execution_ms": 5.0, "shared_hit": 10, "shared_read": 0, "rows_removed_by_filter": 30}},
          "for_tenant_short": {"tiny": {"short": 3, "queries": 200, "rate": 0.015, "lo": 0.005, "hi": 0.04}},
          "meta": {"rows": 40000, "queries_per_tenant": 200, "embedder": "fastembed", "timed_passes": 5}}
    md = run.render({**_report(), "variant": "fixed", "static_findings": [], "unconfirmed_static": [],
                     "probe_matrix": [], "discovery": {}, "recall": rc})
    assert "FAIL for tiny (exit 2)" in md and "| tiny | 200 | iterative |" in md
```

Before writing `test_render_shows_the_gate`, read `render()` in `rlsproof/run.py` from its top and add to the dict any other key it reads unconditionally (it may need more than shown); keep the recall part as written.

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_run_exit.py -v`
Expected: the new tests fail (exit 2 never returned; usage error exits 2; render has no gate line).

- [ ] **Step 3: Implement**

`rlsproof/results.py`:

```python
SCHEMA_VERSION = 4  # 2 added schema_version, git_dirty, lockfile_sha256, runs; 3 pins the embedder; 4 adds recall
```

`rlsproof/run.py`, in `run_on`, replace from `if recall:` through `write_env(...)` with:

```python
    out_dir.mkdir(parents=True, exist_ok=True)
    if recall:
        from rlsproof.recall import run as recall_run
        report["recall"] = recall_run(out_dir)
    postgres = scalar(conn, "show server_version")
    env = env_record(report["pgvector"], postgres, sha or git_sha())
    if recall:
        env["recall"] = report["recall"]["meta"]
    write_env(out_dir, env, variant, probes_per_path, recall)
```

Exit codes:

```python
EXIT_CLEAN, EXIT_LEAK, EXIT_RECALL, EXIT_INVALID, EXIT_CRASH = 0, 1, 2, 3, 4


def exit_code(report: dict[str, Any]) -> int:
    """CLAUDE.md §9: crash 4 > leak 1 > invalid 3 > recall 2 > clean 0. Static findings never set it."""
    bound = report.get("leak_bound")
    if report["findings"] or (bound and bound["leaks"]) or report.get("probe_leaks", 0) > 0:
        return EXIT_LEAK
    if report["invalid"]:
        return EXIT_INVALID
    if (report.get("recall") or {}).get("gate_failures"):
        return EXIT_RECALL
    return EXIT_CLEAN
```

In `main`, replace `a = ap.parse_args(argv)` with:

```python
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:       # usage errors exit 2 in argparse; 2 means the recall gate here
        sys.exit(EXIT_CRASH if e.code else EXIT_CLEAN)
```

In `render`, replace the whole `rc = r.get("recall")` block with:

```python
    rc = r.get("recall")
    if rc:
        m = rc["meta"]
        L += ["", "## Recall under RLS (quality, not a leak)", "",
              (f"{m['rows']:,} rows, {m['queries_per_tenant']} queries per tenant, embedder {m['embedder']}, "
               f"pgvector {rc['pgvector']}. recall@10 of each setting against an exact scan run as the same user: "
               "mean with a bootstrap 95% CI; full recall (the whole true top 10 returned) and short results "
               f"with Wilson 95% CIs; latency over {m['timed_passes']} timed passes after one warm-up. "
               "Raw rows: recall.jsonl. Table: recall.csv."), "",
              "| tenant | rows | setting | mean recall@10 (95% CI) | full recall (95% CI) | short (95% CI) "
              "| p50 ms | p95 ms | partial index used | gated |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for c in rc["cells"]:
            L.append(f"| {c['tenant']} | {c['rows']} | {c['setting']} "
                     f"| {_pct(c['mean_recall'])} ({_pct(c['mean_lo'])} – {_pct(c['mean_hi'])}) "
                     f"| {_pct(c['full_rate'])} ({_pct(c['full_lo'])} – {_pct(c['full_hi'])}) "
                     f"| {_pct(c['short_rate'])} ({_pct(c['short_lo'])} – {_pct(c['short_hi'])}) "
                     f"| {c['p50_ms']:.2f} | {c['p95_ms']:.2f} | {c['index_used'] or '—'} | {c['gated']} |")
        gf = rc["gate_failures"]
        L += ["", "Recall gate (setting iterative, lower Wilson bound for full recall at least 90%): "
              + ("pass." if not gf else f"FAIL for {', '.join(gf)} (exit 2).")]
        L += ["", "Policy cost, EXPLAIN (ANALYZE, BUFFERS) of the first query, setting iterative (full plans in explain/):", "",
              "| tenant | execution ms | shared hit | shared read | rows removed by filter |", "|---|---|---|---|---|"]
        for label, e in rc["explain"].items():
            L.append(f"| {label} | {e['execution_ms']:.2f} | {e['shared_hit']} | {e['shared_read']} | {e['rows_removed_by_filter']} |")
        L += ["", "Short results from match_sections_for_tenant (filters by tenant after fusion):", "",
              "| tenant | short / queries | rate (95% CI) |", "|---|---|---|"]
        for label, s in rc["for_tenant_short"].items():
            L.append(f"| {label} | {s['short']} / {s['queries']} | {_pct(s['rate'])} ({_pct(s['lo'])} – {_pct(s['hi'])}) |")
```

Update the module docstring of `tests/test_run_exit.py` to `"""Exit codes (CLAUDE.md §9): 1 leak, 2 recall gate, 3 invalid probes, 4 crash, 0 clean."""`.

- [ ] **Step 4: Run to verify they pass**

Run: `uv run pytest tests/test_run_exit.py tests/test_results.py -v && make lint`
Expected: all pass; lint clean.

- [ ] **Step 5: Commit**

```bash
git add rlsproof/run.py rlsproof/results.py tests/test_run_exit.py
git commit -m "feat(rlsproof): recall gate exits 2; usage errors exit 4; recall report section"
```

---

### Task 6: Agreement between two runs

**Files:**
- Create: `rlsproof/recall_agree.py`
- Test: `tests/test_recall_agree.py` (new)

**Interfaces:**
- Consumes: `recall.read_csv`, `recall.recall_gate`
- Produces: `compare(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> list[str]` (empty = agree); `main(argv: list[str] | None = None) -> None` exiting 0 agree, 1 disagree, 4 unreadable.

- [ ] **Step 1: Write the failing tests** (`tests/test_recall_agree.py`)

```python
"""Two recall runs agree (week 7a spec D2)."""
import pytest

from rlsproof import recall as R
from rlsproof import recall_agree as A


def _c(tenant, setting, mean, lo, hi, full_lo=0.95):
    return {"tenant": tenant, "setting": setting, "mean_recall": mean, "mean_lo": lo, "mean_hi": hi,
            "full_lo": full_lo, "gated": "yes" if setting == R.GATED else "no"}


RUN = [_c("tiny", "ef40", 0.60, 0.55, 0.65), _c("tiny", "iterative", 0.97, 0.96, 0.98)]


def test_agree_within_tolerance():
    b = [_c("tiny", "ef40", 0.64, 0.6, 0.7), _c("tiny", "iterative", 0.975, 0.96, 0.99)]
    assert A.compare(RUN, b) == []


def test_one_cell_outside_tolerance():
    b = [_c("tiny", "ef40", 0.70, 0.6, 0.8), RUN[1]]
    (p,) = A.compare(RUN, b)
    assert p.startswith("tiny/ef40")


def test_gate_verdict_differs():
    b = [RUN[0], _c("tiny", "iterative", 0.97, 0.96, 0.98, full_lo=0.85)]
    assert any("gate" in p for p in A.compare(RUN, b))


def test_missing_cell():
    assert any("one run only" in p for p in A.compare(RUN, RUN[1:]))


def test_main_exit_codes(tmp_path):
    cells = R.summarize([R.query_row("tiny", "iterative", i, list(range(10)), list(range(10)), [1.0])
                         for i in range(5)], {"tiny": 200}, {}, seed=1, resamples=50)
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
        R.write_csv(tmp_path / d / "recall.csv", cells)
    with pytest.raises(SystemExit) as e:
        A.main([str(tmp_path / "a"), str(tmp_path / "b")])
    assert e.value.code == 0
    with pytest.raises(SystemExit) as e:
        A.main([str(tmp_path / "a"), str(tmp_path / "missing")])
    assert e.value.code == 4
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest tests/test_recall_agree.py -v`
Expected: ImportError, no module `rlsproof.recall_agree`.

- [ ] **Step 3: Implement** (`rlsproof/recall_agree.py`)

```python
"""Do two recall runs agree? (week 7a spec D2; rule in docs/methodology.md)

python -m rlsproof.recall_agree <results folder A> <results folder B>

A cell agrees when |mean A - mean B| <= half the width of A's bootstrap 95% CI. The pair agrees
when every cell agrees, both runs have the same cells, and the recall gate gives the same verdict.
Exit 0 agree, 1 disagree, 4 unreadable input.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from rlsproof.recall import read_csv, recall_gate


def compare(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> list[str]:
    ka = {(c["tenant"], c["setting"]): c for c in a}
    kb = {(c["tenant"], c["setting"]): c for c in b}
    problems = [f"{t}/{s}: in one run only" for t, s in sorted(ka.keys() ^ kb.keys())]
    for t, s in sorted(ka.keys() & kb.keys()):
        ca, cb = ka[(t, s)], kb[(t, s)]
        tol = (ca["mean_hi"] - ca["mean_lo"]) / 2
        diff = abs(ca["mean_recall"] - cb["mean_recall"])
        if diff > tol:
            problems.append(f"{t}/{s}: mean recall@10 {ca['mean_recall']:.4f} vs {cb['mean_recall']:.4f}, "
                            f"differs by {diff:.4f} > tolerance {tol:.4f}")
    ga, gb = recall_gate(a), recall_gate(b)
    if ga != gb:
        problems.append(f"gate verdict differs: {ga or 'pass'} vs {gb or 'pass'}")
    return problems


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_a", type=Path)
    ap.add_argument("run_b", type=Path)
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        sys.exit(4 if e.code else 0)
    try:
        problems = compare(read_csv(args.run_a / "recall.csv"), read_csv(args.run_b / "recall.csv"))
    except (OSError, KeyError, ValueError) as e:
        print(f"cannot compare: {e}", file=sys.stderr)
        sys.exit(4)
    for p in problems:
        print(p)
    print("agree" if not problems else f"disagree: {len(problems)} problem(s)")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run to verify they pass**

Run: `uv run pytest tests/test_recall_agree.py -v && make lint`
Expected: 5 passed; lint clean.

- [ ] **Step 5: Commit**

```bash
git add rlsproof/recall_agree.py tests/test_recall_agree.py
git commit -m "feat(recall): compare two runs within a stated tolerance"
```

---

### Task 7: Makefile, CI caches, methodology, CLAUDE.md

**Files:**
- Modify: `Makefile`, `.github/workflows/ci.yml`, `CLAUDE.md`
- Create: `docs/methodology.md`

**Interfaces:**
- Produces: `make recall OUT=<dir>` writes to `<dir>` instead of `results/<date>-<sha>/`.

- [ ] **Step 1: Makefile** — change the `recall` recipe to:

```make
recall:
	$(PY) -m rlsproof.run --variant fixed --probes-per-path $(PROBES) --recall $(if $(OUT),--out $(OUT))
```

and add above it: `# OUT=<dir> writes a second run elsewhere, for python -m rlsproof.recall_agree.`

- [ ] **Step 2: CI** — in the `rls-proof` job of `.github/workflows/ci.yml`, insert before the step `Full bench, and gate with recall (main, nightly, manual)`:

```yaml
      # The recall study embeds with the pinned model (CLAUDE.md §8); same key as the e2e job.
      - uses: actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0
        if: github.event_name != 'pull_request'
        with:
          path: .cache/fastembed
          key: fastembed-bge-small-en-v1.5-51f1bd0addd6e859
      - uses: actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0
        if: github.event_name != 'pull_request'
        with:
          path: .cache/recall
          key: recall-vectors-${{ hashFiles('rlsproof/recall_corpus.py', 'app/embed.py') }}
```

Run: `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12 -color`
Expected: no output.

- [ ] **Step 3: `docs/methodology.md`** — write it with these sections, each in plain words, numbers only as rules (results live in `results/`):
  1. *What is measured*: recall@10 of `match_sections_vector` as each tenant's user against an exact sequential scan as the same user; five cells per tenant (table from the spec "Cells"); the unfiltered reference.
  2. *Data*: seeded generated corpus (16 domains × 4 aspects), 40,000 rows, 200 queries, tenant shares 0.5% / 3% / 25%; vectors from the pinned model, cached, sha256 in `env.json`.
  3. *Statistics*: bootstrap 95% CI of mean recall@10 (10,000 resamples, seed 2026); Wilson 95% for full recall and short results, over queries; latency p50/p95 over 5 timed passes after one warm-up, client wall time of the statement on a local container, not a production figure.
  4. *Gate*: the setting `iterative` only; lower Wilson bound for full recall below 0.90 for any tenant gives exit 2; precedence crash 4 > leak 1 > invalid 3 > recall 2 > clean 0.
  5. *Agreement between runs*: the D2 rule; why the HNSW build is the only source of difference (same queries, same cached vectors, the index is rebuilt and its level choices use Postgres's own random state); how to run it: `make recall`, `make recall OUT=results/<date>-<sha>/rerun`, `uv run python -m rlsproof.recall_agree results/<date>-<sha> results/<date>-<sha>/rerun`.
  6. *Limits*: one corpus and one model; client-side latency; the partial-index cells show whether the planner used the index, not that partial indexes are a fix; `match_sections` (hybrid) recall is not measured.

- [ ] **Step 4: `CLAUDE.md`**
  - §4 `make recall` row: `recall study: 3 tenants × 5 cells × 200 queries, real model -> results/ (recall.csv, recall.jsonl, explain/); exit 2 if the shipped setting's full-recall lower bound < 0.90; OUT=<dir> for a second run` | `week 7a (built)`.
  - §5 Verifier "Now": add `recall_corpus, recall_agree`. Docs "Now": add `docs/methodology.md`. Tests "Now": add `tests/test_recall.py`, `tests/test_recall_agree.py`, `tests/test_stats.py`.
  - §9 last line: `(Emits Markdown + JSON; exits 0/1/2/3/4. Precedence: crash 4 > leak 1 > invalid 3 > recall 2 > clean 0; usage errors exit 4.)`
  - §12: keep the PHASE line; under it set `Week 7a (recall study) done: docs/superpowers/plans/2026-12-17-week-7a-recall-study.md. Next: week 7b, Edge Function and answer-context probes (spec first).` — only after Task 8 passes.

- [ ] **Step 5: Verify and commit**

Run: `make lint && uv run pytest tests/test_layout.py -q`
Expected: clean; pass.

```bash
git add Makefile .github/workflows/ci.yml docs/methodology.md CLAUDE.md
git commit -m "docs: recall methodology; CI caches the model and vectors for make recall"
```

---

### Task 8: Exit (week 7a)

Only one session may run these; each one drops and recreates scratch databases.

- [ ] **Step 1: Full tests and lint**

Run: `make lint && make test`
Expected: clean; all pass (skips as before). Paste the tail.

- [ ] **Step 2: Bench**

Run: `make bench`
Expected: exit 0. Paste the tail.

- [ ] **Step 3: Recall, twice** (commit Tasks 1–7 first so the folder name carries a clean sha)

Run: `make recall; echo "exit $?"` then `make recall OUT=results/$(date +%F)-$(git rev-parse --short HEAD)/rerun; echo "exit $?"`
Expected: each exits 0 or 2. Exit 2 is a real finding: report the failing tenants to the user, do not change the gate floor or the setting to make it pass. Any other exit: debug with `superpowers:systematic-debugging`.

- [ ] **Step 4: Agreement**

Run: `uv run python -m rlsproof.recall_agree results/<date>-<sha> results/<date>-<sha>/rerun; echo "exit $?"`
Expected: `agree`, exit 0. If it disagrees, report the cells; do not widen the tolerance without the user.

- [ ] **Step 5: Commit results**

```bash
git add results/<date>-<sha>
git commit -m "results: week 7a recall study, two runs"
```

- [ ] **Step 6: Reviews** (CLAUDE.md §11): dispatch `ecc:python-reviewer` and `ecc:performance-optimizer` on the branch diff, and `ecc:silent-failure-hunter` on `rlsproof/recall.py`, `rlsproof/recall_agree.py`, `rlsproof/run.py`. Verify each finding before acting (`superpowers:receiving-code-review`). Then the §12 line in Task 7 Step 4.
