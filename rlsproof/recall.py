"""Recall study: filtered HNSW recall under RLS, six cells per tenant on real text.

pgvector applies filters (including RLS) *after* the HNSW index scan, so a small tenant can get
fewer or worse results. For three tenants (0.5%, 3%, 25% of rows) this measures recall@10 of
{ef_search 40, ef_search 200, iterative relaxed_order, the shipped function, two partial-index forms} against an exact
(sequential-scan) query run as the same user, with Wilson and bootstrap 95% intervals, p50/p95
latency, raw per-query rows and EXPLAIN output. Only the shipped function is gated.
"""
from __future__ import annotations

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
from rlsproof.recall_corpus import (
    CACHE_DIR,
    Corpus,
    build_corpus,
    corpus_hash,
    load_vectors,
)
from rlsproof.results import SEEDS
from rlsproof.stats import bootstrap_mean_ci, wilson

SETTINGS: dict[str, dict[str, Any]] = {
    # ef_search cells turn iterative scans off: pgvector 1.0 defaults to strict_order.
    "ef40": {"hnsw.ef_search": 40, "hnsw.iterative_scan": "off"},    # pgvector's default ef_search
    "ef200": {"hnsw.ef_search": 200, "hnsw.iterative_scan": "off"},  # audit C6: 200, not 400
    "iterative": {"hnsw.iterative_scan": "relaxed_order"},
}
PARTIAL_SETTINGS: dict[str, Any] = {"hnsw.iterative_scan": "off"}
PARTIAL = ("partial_rls", "partial_literal")
GATED = "shipped"     # match_sections_vector as it is, with no setting from the study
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
              index_used: dict[tuple[str, str], bool], seed: int, resamples: int = 10_000,
              gated: str = GATED) -> list[dict[str, Any]]:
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
            "gated": "yes" if setting == gated else "no",
        })
    return cells


def partial_index_used(plan: str, tenant: str) -> bool:
    """Whether the plan uses this tenant's own partial index (tenant is the label, e.g. "tiny")."""
    tid = next(t for t, (label, _) in BENCH_TENANTS.items() if label == tenant)
    return re.search(rf"\bbench_partial_{tid}\b", plan) is not None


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
    """Execution time, the top node's buffers, and a plan-wide sum of rows removed by filter (EXPLAIN ANALYZE, BUFFERS)."""
    ex = re.search(r"Execution Time: ([\d.]+) ms", plan)
    if ex is None:
        raise ValueError("not EXPLAIN ANALYZE output: no Execution Time")
    buf = re.search(r"Buffers: shared(?: hit=(\d+))?(?: read=(\d+))?", plan)  # first one is the top node
    if buf is None:
        raise ValueError("no Buffers line: run EXPLAIN with BUFFERS")
    return {"execution_ms": float(ex.group(1)),
            "shared_hit": int(buf.group(1) or 0),
            "shared_read": int(buf.group(2) or 0),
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




BENCH_TENANTS = {10: ("tiny", 0.005), 11: ("small", 0.03), 12: ("large", 0.25)}
FILLER_TENANT = 13
EXACT = {"enable_indexscan": "off", "enable_bitmapscan": "off"}
VECTOR_SQL = "select id from match_sections_vector(%s::vector, 10)"
# The plain search, for the cells that compare settings: the function's own SET would override theirs.
PLAIN_SQL = "select s.id from document_sections s order by s.embedding <=> %s::vector limit 10"
# match_sections_vector's body. A function with a SET clause is never inlined, so EXPLAIN of the
# function shows only a Function Scan; EXPLAIN its body, run as the same user, instead.
BODY_SQL = ("select x.id from (select s.id, s.embedding <=> %s::vector as dist from document_sections s "
            "order by s.embedding <=> %s::vector limit 40) x order by x.dist + 0, x.id limit 10")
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


def _require_gated_cells(cells: list[dict[str, Any]]) -> None:
    """recall_gate alone would pass a tenant whose gated cell is missing."""
    for label, _ in BENCH_TENANTS.values():
        n = sum(c["tenant"] == label and c["setting"] == GATED for c in cells)
        if n != 1:
            raise RuntimeError(f"{label}: expected one {GATED} cell, found {n}")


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
        conn.execute("select '[1]'::extensions.vector")   # loads pgvector so its GUCs are known
        default_iter = scalar(conn, "show hnsw.iterative_scan")   # raises if the GUC is unknown
        # Unfiltered reference: all rows, superuser, default ef_search.
        truth_all = [_one(conn, None, UNFILTERED_SQL, p, EXACT)[0] for p in one]
        add("all", "unfiltered", _cell(conn, None, UNFILTERED_SQL, one, {}, passes), truth_all)
        truth: dict[int, list[list[int]]] = {}
        for t, (label, _) in BENCH_TENANTS.items():
            truth[t] = [_one(conn, t, VECTOR_SQL, p, EXACT)[0] for p in one]   # exact, as the same user
            for setting, st in SETTINGS.items():
                add(label, setting, _cell(conn, t, PLAIN_SQL, one, st, passes), truth[t])
            add(label, GATED, _cell(conn, t, VECTOR_SQL, one, {}, passes), truth[t])
            plan = "\n".join(_one(conn, t, "explain (analyze, buffers) " + BODY_SQL, one[0] * 2, SETTINGS["iterative"])[0])
            (out_dir / "explain" / f"{label}.txt").write_text(plan + "\n", encoding="utf-8")
            explain[label] = explain_summary(plan)
            for i, (v, text) in enumerate(zip(qs, corpus.queries)):
                got, _ = _one(conn, t, FOR_TENANT_SQL, (t, v, text), {})
                rows.append(query_row(label, FOR_TENANT, i, got, truth[t][i], []))
        # Partial indexes only now, so they cannot change the plans of the cells above.
        with conn.transaction():
            # Serial build: a parallel one needs more than the container's 64 MB /dev/shm.
            conn.execute("set local max_parallel_maintenance_workers = 0")
            for t in BENCH_TENANTS:
                conn.execute(f"create index bench_partial_{t} on document_sections "
                             f"using hnsw (embedding extensions.vector_cosine_ops) where tenant_id = {t}")
        conn.execute("analyze document_sections")
        for t, (label, _) in BENCH_TENANTS.items():
            for setting, sql, explained in (("partial_rls", PLAIN_SQL, PLAIN_SQL),
                                            ("partial_literal", _literal_sql(t), _literal_sql(t))):
                add(label, setting, _cell(conn, t, sql, one, PARTIAL_SETTINGS, passes), truth[t])
                plan = "\n".join(_one(conn, t, "explain " + explained, one[0], PARTIAL_SETTINGS)[0])
                (out_dir / "explain" / f"{label}-{setting}.txt").write_text(plan + "\n", encoding="utf-8")
                index_used[(label, setting)] = partial_index_used(plan, label)

    cells = summarize(rows, tenant_rows, index_used, SEEDS["bootstrap"], RESAMPLES)
    with (out_dir / "recall.jsonl").open("w", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    write_csv(out_dir / "recall.csv", cells)
    meta = {"corpus_seed": seed, "corpus_sha256": corpus_hash(corpus), "vectors_sha256": vectors_sha,
            "embedder": os.environ.get("RAG_EMBEDDER", "fastembed"), "rows": n_rows,
            "queries_per_tenant": n_queries, "timed_passes": passes,
            "bootstrap_seed": SEEDS["bootstrap"], "bootstrap_resamples": RESAMPLES,
            "pgvector_default_iterative_scan": default_iter, "gated_setting": GATED}
    _require_gated_cells(cells)
    return {"pgvector": version, "meta": meta, "cells": cells, "gate_failures": recall_gate(cells),
            "explain": explain, "for_tenant_short": short_rates(rows)}


if __name__ == "__main__":
    print(json.dumps(run(Path("results") / "recall-adhoc"), indent=2))
