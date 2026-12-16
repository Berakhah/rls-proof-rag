"""Recall under RLS: does filtered HNSW return fewer or worse results for small tenants?

pgvector applies filters (including RLS) *after* the HNSW index scan. With the default
hnsw.ef_search = 40, a tenant holding 0.5% of rows can get far fewer than 10 results. This
benchmark measures per-tenant recall@10 of the RLS-filtered HNSW query against an exact
(sequential-scan) query run as the same user, with Wilson 95% intervals.
"""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np
import psycopg

from app.db import as_caller, connect, create_database, scalar
from app.embed import DIM
from rlsproof.stats import bootstrap_mean_ci, wilson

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


BENCH_TENANTS = {10: ("tiny", 0.005), 11: ("small", 0.03), 12: ("large", 0.25)}
FILLER_TENANT = 13


def _uid(t: int) -> UUID:
    return UUID(f"00000000-0000-4000-8000-0000000000{t:02d}")


def _claims(t: int) -> dict[str, Any]:
    return {"sub": str(_uid(t)), "role": "authenticated", "user_metadata": {"tenant_id": str(t)}}


def build(dbname: str, n_rows: int, seed: int = 1) -> np.random.Generator:
    create_database(dbname)
    rng = np.random.default_rng(seed)
    centers = rng.standard_normal((64, DIM)).astype(np.float32)
    with connect(dbname) as c, c.transaction():
        for t in [*BENCH_TENANTS, FILLER_TENANT]:
            c.execute("insert into tenants values (%s, %s)", (t, f"bench-{t}"))
            c.execute("insert into auth.users (id) values (%s)", (_uid(t),))
            c.execute("insert into memberships (user_id, tenant_id, group_ids) values (%s, %s, '{everyone}')", (_uid(t), t))
            c.execute("insert into documents (id, tenant_id, owner_id, title, acl_groups) "
                      "values (%s, %s, %s, 'bench', '{everyone}')", (t, t, _uid(t)))
        shares = [s for _, s in BENCH_TENANTS.values()]
        tenants = rng.choice([*BENCH_TENANTS, FILLER_TENANT], size=n_rows, p=[*shares, 1 - sum(shares)])
        vecs = centers[rng.integers(0, len(centers), n_rows)] + 0.35 * rng.standard_normal((n_rows, DIM)).astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        buf = io.StringIO()
        for i, (t, v) in enumerate(zip(tenants, vecs), start=1):
            buf.write(f"{i}\t{t}\t{t}\tbench row {i}\t[{','.join(f'{x:.5f}' for x in v)}]\n")
        buf.seek(0)
        with c.cursor().copy("copy document_sections (id, document_id, tenant_id, content, embedding) from stdin") as cp:
            cp.write(buf.read())
    with connect(dbname) as c:
        c.execute("analyze")
    return rng


def _query(conn: psycopg.Connection, t: int, v: str, settings: dict[str, Any]) -> list[int]:
    with as_caller(conn, _claims(t)) as c:
        for k, val in settings.items():
            c.execute(f"set local {k} = {val}")
        return [r[0] for r in c.execute("select id from match_sections_vector(%s::vector, 10)", (v,))]


def run(dbname: str = "rlsp_bench", n_rows: int = 20000, n_queries: int = 40) -> dict[str, Any]:
    rng = build(dbname, n_rows)
    centers = np.random.default_rng(1).standard_normal((64, DIM)).astype(np.float32)   # same centers as build()
    conn = connect(dbname)
    version = scalar(conn, "select extversion from pg_extension where extname = 'vector'")
    modes: dict[str, dict[str, Any]] = {"hnsw ef_search=40 (default)": {"hnsw.ef_search": 40},
             "hnsw ef_search=400": {"hnsw.ef_search": 400}}
    if tuple(int(x) for x in version.split(".")[:2]) >= (0, 8):   # iterative scans arrived in 0.8.0
        modes["hnsw iterative_scan=relaxed_order"] = {"hnsw.iterative_scan": "relaxed_order"}
    exact = {"enable_indexscan": "off", "enable_bitmapscan": "off"}

    with as_caller(conn, _claims(10)) as c:
        plan = "\n".join(r[0] for r in c.execute(
            "explain select id from match_sections_vector((select embedding from document_sections limit 1), 10)"))

    out: dict[str, Any] = {"pgvector": version, "rows": n_rows, "queries_per_tenant": n_queries, "plan_default": plan, "tenants": {}}
    # Queries look like the data: a cluster centre plus noise.
    centers_q = centers[rng.integers(0, len(centers), n_queries)] + 0.35 * rng.standard_normal((n_queries, DIM)).astype(np.float32)

    # Baseline: the same HNSW index with no filter at all (superuser, all rows), default ef_search.
    hits = 0
    for q in centers_q:
        v = "[" + ",".join(f"{x:.5f}" for x in q / np.linalg.norm(q)) + "]"
        sql = "select id from document_sections order by embedding <=> %s::vector limit 10"
        with conn.transaction():
            conn.execute("set local enable_indexscan = off"); conn.execute("set local enable_bitmapscan = off")
            ex = [r[0] for r in conn.execute(sql, (v,))]
        got = [r[0] for r in conn.execute(sql, (v,))]
        hits += len(set(got) & set(ex))
    lo, hi = wilson(hits, 10 * n_queries)
    out["unfiltered_baseline"] = {"recall_at_10": hits / (10 * n_queries), "ci95": [lo, hi]}
    for t, (label, share) in BENCH_TENANTS.items():
        truth = []
        qs = []
        for q in centers_q:
            q = q / np.linalg.norm(q)
            v = "[" + ",".join(f"{x:.5f}" for x in q) + "]"
            qs.append(v)
            truth.append(_query(conn, t, v, exact))
        rows = {}
        for mode, st in modes.items():
            hits = needed = short = 0
            for v, ex in zip(qs, truth):
                got = _query(conn, t, v, st)
                hits += len(set(got) & set(ex))
                needed += len(ex)
                short += len(got) < len(ex)
            lo, hi = wilson(hits, needed)
            rows[mode] = {"recall_at_10": hits / needed, "ci95": [lo, hi], "short_result_queries": short}
        row = conn.execute("select count(*) from document_sections where tenant_id = %s", (t,)).fetchone()
        if row is None:
            raise RuntimeError(f"count query returned no row for tenant {t}")
        n_t = row[0]
        out["tenants"][label] = {"share_target": share, "rows": n_t, "modes": rows}
    return out


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
