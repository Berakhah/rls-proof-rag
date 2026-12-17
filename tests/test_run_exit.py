"""Exit codes (CLAUDE.md §9): 1 leak, 2 recall gate, 3 invalid probes, 4 crash, 0 clean."""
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
    ({"findings": [], "invalid": 0, "leak_bound": None, "probe_leaks": 2}, 1),
])
def test_exit_code(report, code):
    assert run.exit_code(report) == code


def test_crash_exits_4(monkeypatch, capsys):
    def boom(*a, **k):
        raise RuntimeError("database went away")
    monkeypatch.setattr(run, "run", boom)
    with pytest.raises(SystemExit) as e:
        run.main(["--variant", "fixed", "--probes-per-path", "0", "--out", "unused"])
    assert e.value.code == 4 and "database went away" in capsys.readouterr().err


def test_invalid_probe_exits_3(monkeypatch, tmp_path):
    monkeypatch.setattr(probes.Exact, "topk", lambda self, q: [])   # no canary is in the exact top-k
    with pytest.raises(SystemExit) as e:
        run.main(["--variant", "fixed", "--probes-per-path", "0", "--out", str(tmp_path)])
    assert e.value.code == 3


def _rep(**kw):
    return {"findings": [], "invalid": 0, "probe_leaks": 0, "leak_bound": None, **kw}


def test_unprobed_path_exits_3():                       # spec test 2
    assert run.exit_code(_rep(invalid=1, discovery={"unprobed": ["public.by_uuid"]})) == 3


def test_leak_wins_over_unprobed():
    assert run.exit_code(_rep(invalid=1, probe_leaks=1)) == 1


def test_run_on_counts_an_unprobed_function(tmp_path):
    from pathlib import Path as FsPath

    from app.db import connect, connect_app, create_database
    from leakyrag.manifest import deleted_doc
    from rlsproof.seed import delete_document, seed
    from rlsproof.transports import SqlTransport

    db = "rlsp_unprobed_test"
    create_database(db, extra=[FsPath(__file__).parent / "fixtures" / "discover_scratch.sql"])
    conn, server = connect(db), connect_app(db)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())
    r = run.run_on("scratch", conn, server, truth, probes.FIXED_APP, [SqlTransport("sql", conn, server)],
                   0, False, tmp_path, "test")
    assert r["discovery"]["unprobed"] == ["public.v_cols_only", "public.by_uuid"]
    assert run.exit_code(r) == 3


def test_a_short_bound_cell_exits_3(monkeypatch, tmp_path):
    from app.db import connect, connect_app, create_database
    from leakyrag.manifest import deleted_doc
    from rlsproof.seed import delete_document, seed
    from rlsproof.transports import SqlTransport

    def short(*a, **k):
        return {"clean": 0, "leak": 0, "denied": 0, "invalid": 0, "gone": 0, "sent": 0, "n": 0,
                "upper_95": None, "short": True, "state": "probed"}

    monkeypatch.setattr(probes, "_bound_cell", short)
    db = "rlsp_short_test"
    create_database(db)
    conn, server = connect(db), connect_app(db)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())
    r = run.run_on("fixed", conn, server, truth, probes.FIXED_APP, [SqlTransport("sql", conn, server)],
                   5, False, tmp_path, "test")
    assert r["leak_bound"]["short"] and r["invalid"] >= len(r["leak_bound"]["short"])
    assert run.exit_code(r) == 3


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
    md = run.render({**_report(), "leak_bound": None, "variant": "fixed", "pgvector": "0.8.0", "static_findings": [],
                     "unconfirmed_static": [], "probe_matrix": [],
                     "discovery": {"paths": [], "ignored": [], "unprobed": [], "not_exposed": []}, "recall": rc})
    assert "FAIL for tiny (exit 2)" in md and "| tiny | 200 | iterative |" in md
