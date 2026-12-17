"""make verify-results: tables recomputed from raw rows, docs re-rendered, results/ links resolved (week 9 spec §1)."""
import json
from pathlib import Path

import pytest

from rlsproof import recall as R
from rlsproof import recall_agree as A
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


def test_per_path_report_reason_names_older_format(tmp_path):
    (tmp_path / "fixed.json").write_text(
        json.dumps({"variant": "fixed", "leak_bound": {"per_path": {}}}), encoding="utf-8")
    (tmp_path / "fixed.md").write_text("", encoding="utf-8")
    rep = V.Report()
    V.check_bound(tmp_path / "fixed.json", rep)
    assert rep.not_checkable[0].endswith("no leak_bound.per_cell (older format: leak_bound.per_path)")
    assert "written before week 3" not in rep.not_checkable[0]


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


@pytest.mark.parametrize("src", ["{{results/r/recall.csv | tenant=large", "{{results/r/recall.csv |\n tenant=large | full_rate | .1%}}"])
def test_unparsed_placeholder_is_an_error(tmp_path, src):
    root = _root(tmp_path)
    with pytest.raises(ValueError, match="unparsed placeholder"):
        V.render_text(src, root / "docs" / "w.md", root)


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


def test_json_selector_with_bracketed_key(tmp_path):
    (tmp_path / "r.json").write_text(json.dumps({"per_cell": {"rpc:a.b@sql": {"n": 300}}}), encoding="utf-8")
    assert V.resolve(tmp_path, "r.json", "per_cell[rpc:a.b@sql].n", "") == 300
