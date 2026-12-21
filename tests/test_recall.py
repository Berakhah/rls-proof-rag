"""Week 7a recall study: corpus, cell math, gate, outputs."""
import pytest

from rlsproof import recall as R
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
    rows = _rows("tiny", "shipped", [True] * 3 + [False]) + _rows("tiny", R.FOR_TENANT, [False])
    (c,) = R.summarize(rows, {"tiny": 200}, {}, seed=1, resamples=200)
    assert (c["tenant"], c["setting"], c["rows"], c["queries"]) == ("tiny", "shipped", 200, 4)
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
    cells = [_cell("tiny", "ef40", 0.10), _cell("tiny", "iterative", 0.10), _cell("tiny", "shipped", 0.91), _cell("large", "shipped", 0.95)]
    assert R.recall_gate(cells) == []
    cells.append(_cell("small", "shipped", 0.89))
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


def test_explain_summary_needs_buffers():
    with pytest.raises(ValueError, match="Buffers"):
        R.explain_summary("Limit\nExecution Time: 1.5 ms\n")


def test_require_gated_cells():
    def cells(tenants):
        return [{"tenant": t, "setting": R.GATED} for t in tenants]
    R._require_gated_cells(cells(["tiny", "small", "large"]))
    with pytest.raises(RuntimeError, match="small"):
        R._require_gated_cells(cells(["tiny", "large"]) + [{"tenant": "small", "setting": "ef40"}])


def test_ef_cells_turn_iterative_scan_off():
    # pgvector 1.0 defaults to strict_order; an ef_search-only cell would silently iterate.
    for k in ("ef40", "ef200"):
        assert R.SETTINGS[k]["hnsw.iterative_scan"] == "off"
    assert R.PARTIAL_SETTINGS["hnsw.iterative_scan"] == "off"
    assert R.SETTINGS["iterative"] == {"hnsw.iterative_scan": "relaxed_order"}


def test_run_on_a_small_bench(tmp_path):
    import json

    from app.db import connect
    out = tmp_path / "out"
    r = R.run(out, dbname="rlsp_bench_test", n_rows=2000, n_queries=5, passes=1, cache_dir=tmp_path / "cache")
    settings = {"ef40", "ef200", "iterative", "shipped", "partial_rls", "partial_literal"}
    assert r["meta"]["pgvector_default_iterative_scan"]
    for label in ("tiny", "small", "large"):
        assert {c["setting"] for c in r["cells"] if c["tenant"] == label} == settings
        assert label in r["explain"] and (out / "explain" / f"{label}.txt").exists()
        assert r["for_tenant_short"][label]["queries"] == 5
    assert {c["index_used"] for c in r["cells"] if c["setting"] in R.PARTIAL} <= {"yes", "no"}
    for c in r["cells"]:
        if c["setting"] in R.PARTIAL:
            plan = (out / "explain" / f"{c['tenant']}-{c['setting']}.txt").read_text(encoding="utf-8")
            assert c["index_used"] == ("yes" if R.partial_index_used(plan, c["tenant"]) else "no")
    assert any(c["tenant"] == "all" and c["setting"] == "unfiltered" for c in r["cells"])
    assert isinstance(r["gate_failures"], list)
    assert R.read_csv(out / "recall.csv") == r["cells"]
    rows = [json.loads(line) for line in (out / "recall.jsonl").read_text(encoding="utf-8").splitlines()]
    with connect("rlsp_bench_test") as c:
        owner = dict(c.execute("select id, tenant_id from document_sections").fetchall())
    label_of = {t: label for t, (label, _) in R.BENCH_TENANTS.items()}
    # Not vacuous: every (tenant, setting) returned something, and every truth is non-empty.
    bench = [r for r in rows if r["tenant"] != "all"]
    assert all(r["truth"] for r in bench)
    nonempty = {(r["tenant"], r["setting"]) for r in bench if r["got"]}
    # With iterative scans off the tiny tenant may legitimately get nothing (that is the finding).
    assert nonempty >= {(t, s) for t in ("tiny", "small", "large") for s in ("iterative", "shipped", R.FOR_TENANT)}
    assert r["meta"]["gated_setting"] == "shipped"
    assert nonempty >= {(t, s) for t in ("small", "large") for s in settings}
    for row in rows:
        if row["tenant"] != "all":           # RLS: a tenant never gets another tenant's row
            assert {label_of.get(owner[i]) for i in row["got"]} <= {row["tenant"]}


def test_explained_body_is_the_shipped_function_body():
    """BODY_SQL is a hand copy (EXPLAIN cannot see inside the function); it must not drift from the migration."""
    import re

    from app.db import ROOT
    sql = (ROOT / "supabase" / "migrations" / "20261218100000_result_cap.sql").read_text(encoding="utf-8")
    body = sql.split("function public.match_sections_vector(", 1)[1].split("$$")[1]
    body = body.replace("query_embedding", "%s::vector").replace("least(match_count, 200) * 4", "40").replace("least(match_count, 200)", "10")
    assert re.sub(r"\s+", " ", body).strip() == R.BODY_SQL
