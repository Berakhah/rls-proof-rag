"""Two recall runs agree within a calibrated per-cell tolerance (week 7a spec D9)."""
import math

import pytest

from rlsproof import recall as R
from rlsproof import recall_agree as A


def _c(tenant, setting, mean, full_lo=0.95, queries=200):
    return {"tenant": tenant, "setting": setting, "mean_recall": mean, "queries": queries,
            "full_lo": full_lo, "gated": "yes" if setting == R.GATED else "no"}


RUN = [_c("tiny", "ef40", 0.60), _c("tiny", "iterative", 0.97)]
TOL = {("tiny", "ef40"): (0.125, 200, 5, 1), ("tiny", "iterative"): (0.125, 200, 5, 1)}


def test_agree_within_tolerance():
    assert A.compare(RUN, [_c("tiny", "ef40", 0.64), _c("tiny", "iterative", 0.975)], TOL) == []


def test_one_cell_outside_tolerance():
    (p,) = A.compare(RUN, [_c("tiny", "ef40", 0.75), RUN[1]], TOL)
    assert p.startswith("tiny/ef40")


def test_difference_equal_to_tolerance_agrees():
    # binary-exact: 0.625 - 0.5 == 0.125
    a, b = [_c("tiny", R.GATED, 0.5)], [_c("tiny", R.GATED, 0.625)]
    assert A.compare(a, b, {("tiny", R.GATED): (0.125, 200, 5, 1)}) == []


def test_gate_verdict_difference_is_not_a_cell_problem():
    b = [RUN[0], _c("tiny", "iterative", 0.97, full_lo=0.85)]
    assert A.compare(RUN, b, TOL) == []


def test_gate_counts_known_inputs():
    runs = [[_c("tiny", R.GATED, 0.9, full_lo=lo), _c("big", R.GATED, 0.9, full_lo=0.95)]
            for lo in (0.95, 0.85, 0.85)]
    assert A.gate_counts(runs) == [{"tenant": "big", "builds": 3, "passes": 3},
                                   {"tenant": "tiny", "builds": 3, "passes": 1}]


def test_gate_lines_unstable_from_a_b_mismatch():
    a, b = [_c("tiny", R.GATED, 0.9)], [_c("tiny", R.GATED, 0.9, full_lo=0.5)]
    (line,) = A.gate_lines(a, b, {"tiny": (5, 5)}, TOL)
    assert "pass" in line and "fail" in line and line.endswith("unstable")


def test_gate_lines_unstable_from_counts():
    a = [_c("tiny", R.GATED, 0.9)]
    assert A.gate_lines(a, a, {"tiny": (5, 2)}, TOL)[0].endswith("unstable")
    assert not A.gate_lines(a, a, {"tiny": (5, 5)}, TOL)[0].endswith("unstable")
    assert not A.gate_lines(a, a, {"tiny": (5, 0)}, TOL)[0].endswith("unstable")


def test_missing_cell():
    assert any("one run only" in p for p in A.compare(RUN, RUN[1:], TOL))


def test_cell_missing_from_tolerance_is_bad_input():
    with pytest.raises(ValueError, match="no tolerance"):
        A.compare(RUN, RUN, {("tiny", "ef40"): (0.1, 200, 5, 1)})


def test_tolerance_cell_in_neither_run_is_bad_input():
    with pytest.raises(ValueError, match="neither run"):
        A.compare(RUN, RUN, {**TOL, ("small", "ef40"): (0.1, 200, 5, 1)})


def test_one_hit_difference_at_the_floor_agrees():
    # 0.9705 - 0.97 is 0.000500000000000056 in floats, above the floor 1/(10*200)
    a, b = [_c("tiny", R.GATED, 0.9705)], [_c("tiny", R.GATED, 0.9700)]
    assert A.compare(a, b, {("tiny", R.GATED): (1 / (10 * 200), 200, 5, 1)}) == []


def test_query_count_differs_from_tolerance_file():
    with pytest.raises(ValueError, match="queries"):
        A.compare(RUN, [RUN[0], _c("tiny", "iterative", 0.97, queries=100)], TOL)


def test_calibrate_rejects_no_cells():
    with pytest.raises(ValueError, match="no cells"):
        A.calibrate([[], [], []])


def test_calibrate_rejects_same_run_twice(tmp_path):
    d = [_write(tmp_path, f"r{i}", [_c("tiny", "ef40", 0.9)]) for i in range(2)]
    assert _main("calibrate", "--out", str(tmp_path / "t.csv"), d[0], d[1], d[0]) == 4


def test_bad_tolerance_file_is_exit_4(tmp_path):
    a, b = _write(tmp_path, "a", RUN), _write(tmp_path, "b", RUN)
    assert _main("compare", "--tolerance", str(tmp_path / "missing.csv"), a, b) == 4
    bad = tmp_path / "bad.csv"
    bad.write_text("tenant,setting\ntiny,ef40\n", encoding="utf-8")
    assert _main("compare", "--tolerance", str(bad), a, b) == 4


def test_calibrate_known_inputs():
    runs = [[_c("tiny", "ef40", m)] for m in (0.90, 0.92, 0.94)]
    (row,) = A.calibrate(runs)
    assert row["runs"] == 3 and row["queries"] == 200
    assert row["mean_of_means"] == pytest.approx(0.92)
    assert row["sd"] == pytest.approx(0.02)
    assert row["tolerance"] == pytest.approx(0.08)


def test_calibrate_identical_means_gives_floor():
    (row,) = A.calibrate([[_c("tiny", "ef40", 1.0)]] * 3)
    assert row["sd"] == 0
    assert row["tolerance"] == pytest.approx(1 / (10 * 200))


def test_calibrate_rejects_bad_runs():
    one = [_c("tiny", "ef40", 0.9)]
    with pytest.raises(ValueError, match="at least 3"):
        A.calibrate([one, one])
    with pytest.raises(ValueError, match="cell set"):
        A.calibrate([one, one, [_c("tiny", "iterative", 0.9)]])
    with pytest.raises(ValueError, match="queries"):
        A.calibrate([one, one, [_c("tiny", "ef40", 0.9, queries=100)]])


def _full(c):
    """A cell with every CSV field, so write_csv output reads back."""
    return {**dict.fromkeys(R.CSV_FIELDS, 0.0), "rows": 200, "index_used": "", **c}


def _write(tmp_path, name, cells):
    d = tmp_path / name
    d.mkdir()
    R.write_csv(d / "recall.csv", [_full(c) for c in cells])
    return str(d)


def _main(*argv):
    with pytest.raises(SystemExit) as e:
        A.main(list(argv))
    return e.value.code


def _tol_file(tmp_path, cells=RUN, tol=0.125, gate=True):
    p = tmp_path / "tolerance.csv"
    A.write_tolerance(p, [{"tenant": c["tenant"], "setting": c["setting"], "runs": 5, "queries": 200,
                           "mean_of_means": c["mean_recall"], "sd": 0.0, "tolerance": tol} for c in cells])
    if gate:
        A.write_gate(tmp_path / "gate.csv", [{"tenant": "tiny", "builds": 5, "passes": 5}])
    return str(p)


def test_tolerance_csv_round_trip(tmp_path):
    rows = A.calibrate([[_c("tiny", "ef40", m)] for m in (0.90, 0.92, 0.94)])
    p = tmp_path / "t.csv"
    A.write_tolerance(p, rows)
    assert A.read_tolerance(p) == {("tiny", "ef40"): (pytest.approx(0.08), 200, 3, 1)}


@pytest.mark.parametrize("bad", ["nan", "-0.1", "inf"])
def test_tolerance_file_rejects_bad_values(tmp_path, bad):
    p = tmp_path / "t.csv"
    p.write_text(f"tenant,setting,runs,queries,mean_of_means,sd,tolerance\ntiny,ef40,5,200,0.9,0.0,{bad}\n",
                 encoding="utf-8")
    with pytest.raises(ValueError):
        A.read_tolerance(p)


def test_tolerance_file_rejects_duplicates(tmp_path):
    p = tmp_path / "t.csv"
    row = "tiny,ef40,5,200,0.9,0.0,0.1\n"
    p.write_text("tenant,setting,runs,queries,mean_of_means,sd,tolerance\n" + row + row, encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        A.read_tolerance(p)


def test_compare_exit_0_and_1(tmp_path, capsys):
    a, tol = _write(tmp_path, "a", RUN), _tol_file(tmp_path)
    assert _main("compare", "--tolerance", tol, a, _write(tmp_path, "b", RUN)) == 0
    b2 = _write(tmp_path, "b2", [_c("tiny", "ef40", 0.75), RUN[1]])
    assert _main("compare", "--tolerance", tol, a, b2) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[-2].startswith("tiny/ef40")
    assert lines[-1].startswith("disagree: 1")


def test_compare_nan_is_exit_4(tmp_path):
    a = _write(tmp_path, "a", [_c("tiny", "ef40", float("nan")), RUN[1]])
    assert _main("compare", "--tolerance", _tol_file(tmp_path), a, _write(tmp_path, "b", RUN)) == 4


def test_compare_duplicate_cell_is_exit_4(tmp_path):
    a = _write(tmp_path, "a", RUN + [RUN[0]])
    assert _main("compare", "--tolerance", _tol_file(tmp_path), a, _write(tmp_path, "b", RUN)) == 4


def test_compare_malformed_row_is_exit_4(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "recall.csv").write_text("tenant,setting\ntiny,iterative\n", encoding="utf-8")
    assert _main("compare", "--tolerance", _tol_file(tmp_path), str(tmp_path / "a"), _write(tmp_path, "b", RUN)) == 4


def test_compare_cell_missing_from_tolerance_is_exit_4(tmp_path):
    a, b = _write(tmp_path, "a", RUN), _write(tmp_path, "b", RUN)
    assert _main("compare", "--tolerance", _tol_file(tmp_path, RUN[:1]), a, b) == 4


def test_calibrate_main(tmp_path, capsys):
    dirs = [_write(tmp_path, f"r{i}", [_c("tiny", "ef40", m), _c("tiny", R.GATED, 0.9)])
            for i, m in enumerate((0.90, 0.92, 0.94))]
    out = tmp_path / "tol.csv"
    assert _main("calibrate", "--out", str(out), *dirs) == 0
    assert str(out) in capsys.readouterr().out
    assert A.read_gate(tmp_path / "gate.csv") == {"tiny": (3, 3)}
    assert math.isclose(A.read_tolerance(out)[("tiny", "ef40")][0], 0.08)
    assert _main("calibrate", "--out", str(out), *dirs[:2]) == 4
    assert _main("calibrate", "--out", str(out), *dirs[:2], str(tmp_path / "missing")) == 4


def test_gate_mismatch_alone_is_exit_0_and_prints_gate(tmp_path, capsys):
    a = _write(tmp_path, "a", RUN)
    b = _write(tmp_path, "b", [RUN[0], _c("tiny", "iterative", 0.97, full_lo=0.85)])
    assert _main("compare", "--tolerance", _tol_file(tmp_path), a, b) == 0
    out = capsys.readouterr().out
    assert "gate tiny" in out and "unstable" in out


def test_missing_gate_csv_is_exit_4(tmp_path):
    a, b = _write(tmp_path, "a", RUN), _write(tmp_path, "b", RUN)
    assert _main("compare", "--tolerance", _tol_file(tmp_path, gate=False), a, b) == 4


def test_usage_error_is_exit_4():
    assert _main("nonsense") == 4


def test_help_exits_0():
    assert _main("--help") == 0


def _gate_csv(tmp_path, text):
    (tmp_path / "gate.csv").write_text("tenant,builds,passes\n" + text, encoding="utf-8")


def test_gate_tenant_not_in_runs_is_exit_4(tmp_path):
    a, b, tol = _write(tmp_path, "a", RUN), _write(tmp_path, "b", RUN), _tol_file(tmp_path)
    _gate_csv(tmp_path, "tiny,5,5\nlarge,5,5\n")
    assert _main("compare", "--tolerance", tol, a, b) == 4


def test_gate_builds_differ_from_tolerance_runs_is_exit_4(tmp_path):
    a, b, tol = _write(tmp_path, "a", RUN), _write(tmp_path, "b", RUN), _tol_file(tmp_path)
    _gate_csv(tmp_path, "tiny,4,4\n")  # tolerance.csv says 5 runs
    assert _main("compare", "--tolerance", tol, a, b) == 4


def test_read_gate_rejects_zero_builds(tmp_path):
    _gate_csv(tmp_path, "tiny,0,0\n")
    with pytest.raises(ValueError, match="builds"):
        A.read_gate(tmp_path / "gate.csv")


@pytest.mark.parametrize("text", [
    "tenant,builds,passes\ntiny,5,6\n",               # passes > builds
    "tenant,builds,passes\ntiny,5,x\n",               # not an integer
    "tenant,builds,passes\ntiny,5,5\ntiny,5,5\n",     # duplicate tenant
    "tenant,builds\ntiny,5\n",                        # missing column
    "tenant,builds,passes\ntiny,0,0\n",               # zero builds
])
def test_bad_gate_csv_is_exit_4(tmp_path, text):
    a, b, tol = _write(tmp_path, "a", RUN), _write(tmp_path, "b", RUN), _tol_file(tmp_path)
    (tmp_path / "gate.csv").write_text(text, encoding="utf-8")
    assert _main("compare", "--tolerance", tol, a, b) == 4


def test_cell_problem_with_gate_output_is_exit_1(tmp_path, capsys):
    a, tol = _write(tmp_path, "a", RUN), _tol_file(tmp_path)
    b = _write(tmp_path, "b", [_c("tiny", "ef40", 0.75), _c("tiny", "iterative", 0.97, full_lo=0.85)])
    assert _main("compare", "--tolerance", tol, a, b) == 1
    out = capsys.readouterr().out
    assert "gate tiny" in out and "unstable" in out and "tiny/ef40" in out


def test_calibrate_failure_writes_neither_file(tmp_path):
    # calibrate() succeeds on these runs; gate_counts() fails (no gated cell)
    dirs = [_write(tmp_path, f"r{i}", [_c("tiny", "ef40", m)]) for i, m in enumerate((0.90, 0.92, 0.94))]
    out = tmp_path / "tol.csv"
    assert _main("calibrate", "--out", str(out), *dirs) == 4
    assert not out.exists() and not (tmp_path / "gate.csv").exists()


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


def test_builds_1_with_a_builds_5_tolerance_exits_4(tmp_path):
    a, b = _write(tmp_path, "a", RUN[1:]), _write(tmp_path, "b", RUN[1:])
    assert _main("compare", "--tolerance", str(_tol5(tmp_path)), a, b) == 4


@pytest.mark.parametrize("cmd", [["calibrate", "--out", "x.csv", "d"], ["compare", "--tolerance", "x.csv", "a", "b"]])
def test_builds_below_1_exits_4(cmd):
    assert _main(cmd[0], "--builds", "0", *cmd[1:]) == 4


def test_builds_dirs_must_be_build_n(tmp_path):
    _write_run(tmp_path, "A", 2)
    (tmp_path / "A" / "builder").mkdir()
    assert [len(x) for x in A._builds_of(tmp_path / "A", 2)] == [1, 1]


def test_calibrate_builds_writes_builds_txt(tmp_path):
    base = A.ROOT / ".pytest_builds_tmp"
    try:
        base.mkdir()
        dirs = [_write(base, f"r{i}", [_c("tiny", R.GATED, m)]) for i, m in enumerate((0.90, 0.92, 0.94))]
        out = tmp_path / "tol.csv"
        assert _main("calibrate", "--builds", "5", "--out", str(out), *dirs) == 0
        assert (tmp_path / "builds.txt").read_text(encoding="utf-8") == "".join(
            f".pytest_builds_tmp/r{i}\n" for i in range(3))
        assert A.read_tolerance(out)[("tiny", R.GATED)][3] == 5
    finally:
        import shutil
        shutil.rmtree(base, ignore_errors=True)


def test_calibrate_builds_outside_repo_writes_nothing(tmp_path):
    dirs = [_write(tmp_path, f"r{i}", [_c("tiny", R.GATED, m)]) for i, m in enumerate((0.90, 0.92, 0.94))]
    out = tmp_path / "o" / "tol.csv"
    out.parent.mkdir()
    assert _main("calibrate", "--builds", "5", "--out", str(out), *dirs) == 4
    assert list(out.parent.iterdir()) == []


# --- final review fixes (C11-C13) ---

def test_compare_same_run_twice_is_exit_4(tmp_path):
    a = _write(tmp_path, "a", RUN)
    assert _main("compare", "--tolerance", _tol_file(tmp_path), a, a) == 4


def test_compare_empty_tolerance_is_exit_4(tmp_path):
    a, b = _write(tmp_path, "a", RUN), _write(tmp_path, "b", RUN)
    tol = tmp_path / "tolerance.csv"
    A.write_tolerance(tol, [])
    A.write_gate(tmp_path / "gate.csv", [{"tenant": "tiny", "builds": 5, "passes": 5}])
    assert _main("compare", "--tolerance", str(tol), a, b) == 4
    with pytest.raises(ValueError, match="no rows"):
        A.compare_lines(tol, tmp_path / "a", tmp_path / "b", 1, tmp_path)


def test_compare_build_folder_listed_in_builds_txt_is_exit_4(tmp_path):
    _write_run(tmp_path, "A", 5, 0.90)
    _write_run(tmp_path, "B", 5, 0.91)
    tol = _tol5(tmp_path)
    (tmp_path / "builds.txt").write_text("B/build3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="builds.txt"):
        A.compare_lines(tol, tmp_path / "A", tmp_path / "B", 5, tmp_path)


def test_compare_lines_returns_main_output(tmp_path, capsys):
    _write_run(tmp_path, "A", 5, 0.90)
    _write_run(tmp_path, "B", 5, 0.91)
    tol = _tol5(tmp_path)
    lines, ok = A.compare_lines(tol, tmp_path / "A", tmp_path / "B", 5, tmp_path)
    assert ok and lines[-1] == "agree"
    assert _main("compare", "--builds", "5", "--tolerance", str(tol), str(tmp_path / "A"), str(tmp_path / "B")) == 0
    assert capsys.readouterr().out.splitlines() == lines


def test_mean_of_builds_rejects_different_gated():
    a, b = _c("tiny", "ef40", 0.9), {**_c("tiny", "ef40", 0.9), "gated": "yes"}
    with pytest.raises(ValueError, match="gated"):
        A.mean_of_builds([[a], [b]])


def test_builds_gate_tenants_differ_is_exit_4(tmp_path):
    for name, tenant in (("A", "tiny"), ("B", "small")):
        for i in (1, 2):
            d = tmp_path / name / f"build{i}"
            d.mkdir(parents=True)
            R.write_csv(d / "recall.csv", [{**dict.fromkeys(R.CSV_FIELDS, 0.0), "tenant": tenant, "rows": 1,
                        "setting": "iterative", "queries": 200, "mean_recall": 0.9, "full_lo": 0.95,
                        "index_used": "", "gated": "yes"}])
    tol = tmp_path / "tolerance.csv"
    A.write_tolerance(tol, [{"tenant": t, "setting": "iterative", "runs": 4, "queries": 200,
                             "mean_of_means": 0.9, "sd": 0.0, "tolerance": 0.02, "builds": 2}
                            for t in ("small", "tiny")])
    assert _main("compare", "--builds", "2", "--tolerance", str(tol), str(tmp_path / "A"), str(tmp_path / "B")) == 4
