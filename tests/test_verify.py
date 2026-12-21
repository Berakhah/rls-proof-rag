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
    cells = R.summarize(rows, {"tiny": 197}, {("tiny", "ef40"): False, ("tiny", "iterative"): False}, 2026, 200,
                        gated="iterative")   # env.json has no gated_setting: a run from before it was recorded
    R.write_csv(tmp_path / "recall.csv", cells)
    return tmp_path


def test_recall_csv_matching_its_raw_rows_passes(tmp_path):
    rep = V.Report()
    V.check_recall(_recall_folder(tmp_path), rep)
    assert rep.drift == [] and rep.not_checkable == [] and len(rep.checked) == 1


def test_gated_setting_is_read_from_env(tmp_path):
    f = _recall_folder(tmp_path)
    env = json.loads((f / "env.json").read_text(encoding="utf-8"))
    env["recall"]["gated_setting"] = "ef40"
    (f / "env.json").write_text(json.dumps(env), encoding="utf-8")
    rep = V.Report()
    V.check_recall(f, rep)
    assert [d.split(": ", 1)[1].split(" '")[0] for d in rep.drift] == ["tiny/ef40 gated", "tiny/iterative gated"]


def test_one_changed_cell_is_drift_and_names_the_cell(tmp_path):
    f = _recall_folder(tmp_path)
    cells = R.read_csv(f / "recall.csv")
    (cell,) = [c for c in cells if c["setting"] == "ef40"]
    cell["mean_recall"] = 0.123
    R.write_csv(f / "recall.csv", cells)
    rep = V.Report()
    V.check_recall(f, rep)
    assert len(rep.drift) == 1 and rep.drift[0].split(": ", 1)[1].startswith("tiny/ef40 mean_recall 0.123 ")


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
    assert [d.split(": ", 1)[1].split(" '")[0] for d in rep.drift] == ["tiny/iterative tolerance"]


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
        json.dumps({"bound": {"per_cell": [{"n": 7}]}}), encoding="utf-8")
    (tmp_path / "docs").mkdir()
    return tmp_path


def test_csv_placeholder_renders_value_and_relative_link(tmp_path):
    root = _root(tmp_path)
    out = V.render_text("Full: {{results/r/recall.csv | tenant=large setting=iterative | full_rate | .1%}}.",
                        root / "docs" / "w.md", root)
    assert out == "Full: [93.5%](../results/r/recall.csv)."


def test_json_placeholder_and_nolink(tmp_path):
    root = _root(tmp_path)
    out = V.render_text("{{results/r/fixed.json | bound.per_cell.0.n | | d !nolink}}", root / "docs" / "w.md", root)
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


def test_pooled_tolerance_from_builds_txt(tmp_path):
    tol = _cal_folder(tmp_path)
    builds = [tol.parent / f"run{i}" for i in (1, 2, 3)]
    pooled = tmp_path / "agree"
    pooled.mkdir()
    (pooled / "builds.txt").write_text("".join(b.relative_to(tmp_path).as_posix() + "\n" for b in builds),
                                       encoding="utf-8")
    runs = [R.read_csv(b / "recall.csv") for b in builds]
    A.write_tolerance(pooled / "tolerance.csv", A.calibrate(runs, builds=5))
    rep = V.Report()
    V.check_tolerance(pooled / "tolerance.csv", rep, tmp_path)   # builds.txt resolved against root (C9)
    assert rep.drift == [] and rep.not_checkable == []
    text = (pooled / "tolerance.csv").read_text(encoding="utf-8").replace(",5\n", ",1\n")
    (pooled / "tolerance.csv").write_text(text, encoding="utf-8")
    rep = V.Report()
    V.check_tolerance(pooled / "tolerance.csv", rep, tmp_path)
    assert rep.drift


def test_json_selector_with_bracketed_key(tmp_path):
    (tmp_path / "r.json").write_text(json.dumps({"per_cell": {"rpc:a.b@sql": {"n": 300}}}), encoding="utf-8")
    assert V.resolve(tmp_path, "r.json", "per_cell[rpc:a.b@sql].n", "") == 300


# --- final review fixes (C1-C10) ---

def _rewrite_csv(path: Path, header: list[str], rows: list[dict]) -> None:
    import csv
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=header, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _read(path: Path) -> list[dict]:
    import csv
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_tolerance_with_an_extra_column_is_drift(tmp_path):
    tol = _cal_folder(tmp_path)
    rows = _read(tol)
    _rewrite_csv(tol, [*rows[0], "note"], [{**r, "note": "x"} for r in rows])
    rep = V.Report()
    V.check_tolerance(tol, rep)
    assert any("note" in d for d in rep.drift)


def test_tolerance_missing_a_column_is_drift(tmp_path):
    tol = _cal_folder(tmp_path)
    rows = _read(tol)
    _rewrite_csv(tol, [c for c in rows[0] if c != "sd"], rows)
    rep = V.Report()
    V.check_tolerance(tol, rep)
    assert any("sd" in d for d in rep.drift)


def test_legacy_tolerance_without_builds_column_passes_when_builds_is_1(tmp_path):
    tol = _cal_folder(tmp_path)
    rows = _read(tol)
    _rewrite_csv(tol, [c for c in rows[0] if c != "builds"], rows)
    rep = V.Report()
    V.check_tolerance(tol, rep)
    assert rep.drift == []


def test_duplicate_row_in_tolerance_is_drift(tmp_path):
    tol = _cal_folder(tmp_path)
    rows = _read(tol)
    _rewrite_csv(tol, list(rows[0]), rows + rows)
    rep = V.Report()
    V.check_tolerance(tol, rep)
    assert any("more than once" in d for d in rep.drift)


def test_duplicate_row_in_recall_csv_is_drift(tmp_path):
    f = _recall_folder(tmp_path)
    cells = R.read_csv(f / "recall.csv")
    R.write_csv(f / "recall.csv", cells + cells[:1])
    rep = V.Report()
    V.check_recall(f, rep)
    assert any("more than once" in d for d in rep.drift)


def test_duplicate_markdown_table_row_is_drift(tmp_path):
    j = _bound_folder(tmp_path)
    md = j.with_suffix(".md")
    lines = md.read_text(encoding="utf-8").splitlines()
    md.write_text("\n".join([*lines, lines[-1]]) + "\n", encoding="utf-8")
    rep = V.Report()
    V.check_bound(j, rep)
    assert any("more than once" in d for d in rep.drift)


def test_extra_markdown_table_row_is_drift(tmp_path):
    j = _bound_folder(tmp_path)
    md = j.with_suffix(".md")
    md.write_text(md.read_text(encoding="utf-8")
                  + "| view:public.x | sql | probed | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 95.00% |\n", encoding="utf-8")
    rep = V.Report()
    V.check_bound(j, rep)
    assert any("view:public.x@sql" in d for d in rep.drift)


def test_empty_per_cell_is_not_checkable(tmp_path):
    (tmp_path / "fixed.json").write_text(json.dumps({"variant": "fixed", "leak_bound": {"per_cell": {}}}),
                                         encoding="utf-8")
    (tmp_path / "fixed.md").write_text("", encoding="utf-8")
    rep = V.Report()
    V.check_bound(tmp_path / "fixed.json", rep)
    assert rep.checked == [] and "empty" in rep.not_checkable[0]


@pytest.mark.parametrize("which", ["recall.csv", "recall.jsonl"])
def test_empty_recall_file_is_not_checkable(tmp_path, which):
    f = _recall_folder(tmp_path)
    if which == "recall.csv":
        R.write_csv(f / "recall.csv", [])
    else:
        (f / "recall.jsonl").write_text("", encoding="utf-8")
    rep = V.Report()
    V.check_recall(f, rep)
    assert rep.checked == [] and "no rows" in rep.not_checkable[0]


def test_report_json_without_its_markdown_is_drift(tmp_path):
    j = _bound_folder(tmp_path)
    j.with_suffix(".md").unlink()
    assert V._is_report(j)
    rep = V.Report()
    V.check_bound(j, rep)
    assert any(d.endswith("fixed.md missing") for d in rep.drift)


def _agree_folder(tmp_path: Path) -> Path:
    """A calibration (3 build folders, builds.txt) and a compared pair of runs with 2 builds each."""
    cal = _cal_folder(tmp_path).parent
    agree = tmp_path / "agree"
    agree.mkdir()
    (agree / "builds.txt").write_text("".join(f"calibration/run{i}\n" for i in (1, 2, 3)), encoding="utf-8")
    runs = [R.read_csv(cal / f"run{i}" / "recall.csv") for i in (1, 2, 3)]
    A.write_tolerance(agree / "tolerance.csv", A.calibrate(runs, builds=2))
    A.write_gate(agree / "gate.csv", A.gate_counts(runs))
    for run, mean in (("runA", 0.95), ("runB", 0.96)):
        for b in (1, 2):
            d = agree / run / f"build{b}"
            d.mkdir(parents=True)
            R.write_csv(d / "recall.csv", [{**dict.fromkeys(R.CSV_FIELDS, 0.0), "tenant": "tiny", "rows": 197,
                        "setting": "iterative", "queries": 200, "mean_recall": mean, "full_lo": 0.95,
                        "index_used": "", "gated": "yes"}])
    lines, _ = A.compare_lines(agree / "tolerance.csv", agree / "runA", agree / "runB", 2, tmp_path)
    (agree / "compare.txt").write_text("".join(x + "\n" for x in lines), encoding="utf-8")
    return agree / "tolerance.csv"


def test_compare_txt_matching_its_runs_passes(tmp_path):
    tol = _agree_folder(tmp_path)
    rep = V.Report()
    V.check_tolerance(tol, rep, tmp_path)
    assert rep.drift == [] and rep.not_checkable == []
    assert any(c.endswith("agree/compare.txt") for c in rep.checked)


def test_edited_compare_txt_is_drift(tmp_path):
    tol = _agree_folder(tmp_path)
    cmp_txt = tol.parent / "compare.txt"
    cmp_txt.write_text(cmp_txt.read_text(encoding="utf-8").replace("agree", "disagree: 1 problem(s)"),
                       encoding="utf-8")
    rep = V.Report()
    V.check_tolerance(tol, rep, tmp_path)
    assert any("compare.txt" in d for d in rep.drift)


def test_compare_txt_with_three_run_folders_is_not_checkable(tmp_path):
    tol = _agree_folder(tmp_path)
    (tol.parent / "runC" / "build1").mkdir(parents=True)
    rep = V.Report()
    V.check_tolerance(tol, rep, tmp_path)
    assert any("compare.txt" in n for n in rep.not_checkable)


def test_cited_results_file_not_recomputed_is_not_checkable(tmp_path):
    root = _root(tmp_path)
    (root / "results" / "r" / "grid.csv").write_text("tool,caught\nx,3\n", encoding="utf-8")
    (root / "results" / "legacy-v0.1").mkdir()
    (root / "results" / "legacy-v0.1" / "README.md").write_text("", encoding="utf-8")
    (root / "docs" / "w.src.md").write_text("{{results/r/grid.csv | tool=x | caught | d}}", encoding="utf-8")
    V.render_all(root, write=True)
    rep = V.check_all(root)
    assert any("results/r/grid.csv" in n and "cited by docs, not recomputed" in n for n in rep.not_checkable)


def test_charts_with_missing_source_but_committed_svg_raise(tmp_path):
    (tmp_path / "docs" / "charts").mkdir(parents=True)
    (tmp_path / "docs" / "charts" / "recall-full-rate.svg").write_text("<svg/>", encoding="utf-8")
    with pytest.raises(ValueError, match="recall.csv"):
        V.render_charts(tmp_path)


def test_committed_svg_not_produced_by_render_is_drift(tmp_path):
    (tmp_path / V.RECALL_SRC).parent.mkdir(parents=True)
    R.write_csv(tmp_path / V.RECALL_SRC, [{**dict.fromkeys(R.CSV_FIELDS, 0.5), "tenant": "tiny", "rows": 1,
                "setting": "iterative", "queries": 200, "index_used": "", "gated": "yes"}])
    (tmp_path / V.COVERAGE_SRC).parent.mkdir(parents=True)
    (tmp_path / V.COVERAGE_SRC).write_text("form,tool,cell\nF01,splinter,caught\n", encoding="utf-8")
    V.render_all(tmp_path, write=True)
    (tmp_path / "docs" / "charts" / "old.svg").write_text("<svg/>", encoding="utf-8")
    rep = V.Report()
    V.check_docs(tmp_path, rep)
    assert any("old.svg" in d and "not produced by render" in d for d in rep.drift)


@pytest.mark.parametrize("value", [None, {"a": 1}, [1]])
def test_json_placeholder_value_must_be_a_scalar(tmp_path, value):
    (tmp_path / "r.json").write_text(json.dumps({"v": value}), encoding="utf-8")
    with pytest.raises(ValueError):
        V.resolve(tmp_path, "r.json", "v", "")


def test_json_placeholder_with_a_column_is_an_error(tmp_path):
    (tmp_path / "r.json").write_text(json.dumps({"v": 1}), encoding="utf-8")
    with pytest.raises(ValueError, match="column"):
        V.resolve(tmp_path, "r.json", "v", "n")


def test_docs_under_a_superpowers_parent_folder_are_still_found(tmp_path):
    root = tmp_path / "superpowers" / "repo"
    (root / "docs" / "superpowers").mkdir(parents=True)
    (root / "docs" / "a.md").write_text("", encoding="utf-8")
    (root / "docs" / "superpowers" / "b.md").write_text("", encoding="utf-8")
    assert [p.name for p in V._docs(root)] == ["a.md"]


# --- issue #14: nothing may be skipped without a message ---

def _bare_root(tmp_path: Path) -> Path:
    (tmp_path / "results" / "legacy-v0.1").mkdir(parents=True)
    (tmp_path / "results" / "legacy-v0.1" / "README.md").write_text("", encoding="utf-8")
    return tmp_path


def test_report_without_a_leak_bound_is_not_checkable(tmp_path):
    root = _bare_root(tmp_path)
    (root / "results" / "r").mkdir()
    (root / "results" / "r" / "fixed.json").write_text(json.dumps({"variant": "fixed"}), encoding="utf-8")
    assert any("r/fixed.json" in n for n in V.check_all(root).not_checkable)


@pytest.mark.parametrize("gone", ["tolerance.csv", "builds"])
def test_gate_and_compare_are_listed_when_their_inputs_are_missing(tmp_path, gone):
    root = _bare_root(tmp_path)
    tol = _agree_folder(root / "results")
    if gone == "builds":
        (tol.parent / "builds.txt").write_text("calibration/nope\n", encoding="utf-8")
    else:
        tol.unlink()
    listed = V.check_all(root).not_checkable
    for name in ("gate.csv", "compare.txt"):
        assert any(f"agree/{name}" in n for n in listed), name


@pytest.mark.parametrize("cells,why", [([], "no cells"), (None, "no gated cell")])
def test_builds_with_nothing_to_recompute_raise(tmp_path, cells, why):
    tol = _cal_folder(tmp_path)               # main() turns this into exit 4, so it can never count as checked
    for i in (1, 2, 3):
        f = tol.parent / f"run{i}" / "recall.csv"
        R.write_csv(f, cells if cells is not None else [{**c, "gated": ""} for c in R.read_csv(f)])
    with pytest.raises(ValueError, match=why):
        V.check_tolerance(tol, V.Report())


def test_empty_tolerance_with_a_non_empty_recompute_is_drift(tmp_path):
    tol = _cal_folder(tmp_path)
    tol.write_text(tol.read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
    rep = V.Report()
    V.check_tolerance(tol, rep)
    assert any("tolerance.csv" in d for d in rep.drift)


def test_chart_sources_count_as_cited():
    cited: set[str] = set()
    V.render_all(V.ROOT, write=False, cited=cited)
    with_docs = set(cited)
    cited.clear()
    V.render_charts(V.ROOT, cited)
    assert cited == {V.RECALL_SRC, V.COVERAGE_SRC} <= with_docs


@pytest.mark.parametrize("link", ['[a](../results/no.md "title")', "[a](<../results/no.md>)",
                                  "[a](<../results/no such.md>)", "[a][b]\n\n[b]: ../results/no.md",
                                  '[b]: <../results/no.md> "title"'])
def test_every_link_style_is_checked(tmp_path, link):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "d.md").write_text(link + "\n", encoding="utf-8")
    rep = V.Report()
    V.check_links(tmp_path / "docs" / "d.md", rep)
    assert len(rep.drift) == 1 and "results/no" in rep.drift[0]


def test_report_that_lost_its_variant_is_still_checked(tmp_path):
    j = _bound_folder(tmp_path)
    data = json.loads(j.read_text(encoding="utf-8"))
    del data["variant"]
    j.write_text(json.dumps(data), encoding="utf-8")
    assert V._is_report(j)


def test_raw_recall_rows_without_recall_csv_are_not_checkable(tmp_path):
    f = _recall_folder(tmp_path)
    (f / "recall.csv").unlink()
    rep = V.Report()
    V.check_recall(f, rep)
    assert rep.checked == [] and "no recall.csv" in rep.not_checkable[0]


def test_links_in_claude_md_and_flaw_readmes_are_checked():
    docs = {p.relative_to(V.ROOT).as_posix() for p in V._docs(V.ROOT)}
    assert {"CLAUDE.md", "leakyrag/flaws/F04_edge_service_key/README.md"} <= docs


# --- issue #14, second part: more of each table is recomputed ---

@pytest.mark.parametrize("col", ["state", "sent", "clean", "denied", "invalid", "gone"])
def test_every_column_of_the_leak_table_is_compared(tmp_path, col):
    j = _bound_folder(tmp_path)
    md = j.with_suffix(".md")
    head, rule, row = md.read_text(encoding="utf-8").splitlines()
    cells = [c.strip() for c in row.strip("|").split("|")]
    cells[[c.strip() for c in head.strip("|").split("|")].index(col)] = "999"
    md.write_text("\n".join([head, rule, "| " + " | ".join(cells) + " |"]) + "\n", encoding="utf-8")
    rep = V.Report()
    V.check_bound(j, rep)
    assert len(rep.drift) == 1 and f" {col} '999'" in rep.drift[0]


def test_n_that_is_not_clean_plus_leak_is_drift(tmp_path):
    j = _bound_folder(tmp_path)
    data = json.loads(j.read_text(encoding="utf-8"))
    data["leak_bound"]["per_cell"]["rpc:public.match_sections@sql"]["clean"] = 299
    j.write_text(json.dumps(data), encoding="utf-8")
    rep = V.Report()
    V.check_bound(j, rep)
    assert any("n 300 != clean 299 + leak 0" in d for d in rep.drift)


def test_missing_markdown_table_row_is_drift(tmp_path):
    j = _bound_folder(tmp_path)
    md = j.with_suffix(".md")
    md.write_text("\n".join(md.read_text(encoding="utf-8").splitlines()[:2]) + "\n", encoding="utf-8")
    rep = V.Report()
    V.check_bound(j, rep)
    assert any("no table row for rpc:public.match_sections@sql" in d for d in rep.drift)


def _per_path_folder(tmp_path: Path) -> Path:
    from rlsproof.probes import bound
    cell = {"clean": 230, "leak": 0, "denied": 82, "invalid": 0, "gone": 65, **bound(0, 230)}
    (tmp_path / "fixed.json").write_text(json.dumps(
        {"variant": "fixed", "leak_bound": {"probes": 3000, "per_path": {"table": cell}}}), encoding="utf-8")
    (tmp_path / "fixed.md").write_text(
        "| path | N | leaks | denied | invalid | gone | 95% upper bound |\n|---|---|---|---|---|---|---|\n"
        "| table | 230 | 0 | 82 | 0 | 65 | 1.29% |\n", encoding="utf-8")
    return tmp_path / "fixed.json"


def test_older_per_path_report_with_counts_is_checked(tmp_path):
    j = _per_path_folder(tmp_path)
    rep = V.Report()
    V.check_bound(j, rep)
    assert rep.drift == [] and rep.not_checkable == [] and len(rep.checked) == 1
    md = j.with_suffix(".md")
    md.write_text(md.read_text(encoding="utf-8").replace("| 82 |", "| 8 |"), encoding="utf-8")
    rep = V.Report()
    V.check_bound(j, rep)
    assert len(rep.drift) == 1 and "table denied '8' != '82'" in rep.drift[0]


def _partial_folder(tmp_path: Path, committed: bool, plan: str | None) -> Path:
    rows = [_q("tiny", "partial_rls", i, 10) for i in range(3)]
    (tmp_path / "recall.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (tmp_path / "env.json").write_text(json.dumps(
        {"recall": {"bootstrap_seed": 2026, "bootstrap_resamples": 200}}), encoding="utf-8")
    R.write_csv(tmp_path / "recall.csv", R.summarize(rows, {"tiny": 197}, {("tiny", "partial_rls"): committed}, 2026, 200))
    if plan is not None:
        (tmp_path / "explain").mkdir()
        (tmp_path / "explain" / "tiny-partial_rls.txt").write_text(plan, encoding="utf-8")
    return tmp_path


def _recall_report(folder: Path) -> V.Report:
    rep = V.Report()
    V.check_recall(folder, rep)
    return rep


def test_index_used_is_recomputed_from_the_saved_plan(tmp_path):
    f = _partial_folder(tmp_path, committed=True, plan="Index Scan using bench_partial_10 on document_sections\n")
    rep = _recall_report(f)
    assert rep.drift == [] and rep.not_checkable == []
    (f / "explain" / "tiny-partial_rls.txt").write_text("Seq Scan on document_sections\n", encoding="utf-8")
    assert any("tiny/partial_rls index_used 'yes' != recomputed 'no'" in d for d in _recall_report(f).drift)


def test_another_tenants_partial_index_does_not_count(tmp_path):
    f = _partial_folder(tmp_path, committed=True, plan="Index Scan using bench_partial_11 on document_sections\n")
    assert any("tiny/partial_rls index_used 'yes' != recomputed 'no'" in d for d in _recall_report(f).drift)


def test_index_used_without_a_saved_plan_is_listed(tmp_path):
    rep = _recall_report(_partial_folder(tmp_path, committed=True, plan=None))
    assert rep.drift == [] and len(rep.checked) == 1
    assert any("index_used" in n and "no saved plan" in n for n in rep.not_checkable)


def _baselines_folder(tmp_path: Path) -> Path:
    import shutil
    out = tmp_path / "baselines"
    shutil.copytree(V.ROOT / Path(V.COVERAGE_SRC).parent, out)
    return out


def test_baseline_tables_are_recomputed_from_the_raw_findings(tmp_path):
    rep = V.Report()
    V.check_baselines(_baselines_folder(tmp_path), rep)
    assert rep.drift == [] and rep.not_checkable == []
    assert sorted(Path(c).name for c in rep.checked) == ["coverage.csv", "grid.csv", "summary.txt", "twins.csv"]


@pytest.mark.parametrize("name,old,new", [("grid.csv", "F01,F01,supashield,none", "F01,F01,supashield,caught"),
                                          ("coverage.csv", "fixed,supashield,ok,0,80", "fixed,supashield,ok,0,8"),
                                          ("summary.txt", "missed 7", "missed 8")])
def test_edited_baseline_table_is_drift(tmp_path, name, old, new):
    folder = _baselines_folder(tmp_path)
    text = (folder / name).read_text(encoding="utf-8")
    assert old in text
    (folder / name).write_text(text.replace(old, new), encoding="utf-8")
    rep = V.Report()
    V.check_baselines(folder, rep)
    assert rep.drift and all(name in d for d in rep.drift)


def test_baseline_header_moved_into_the_rows_is_drift(tmp_path):
    folder = _baselines_folder(tmp_path)
    head, *rows = (folder / "grid.csv").read_text(encoding="utf-8").splitlines()
    (folder / "grid.csv").write_text("\n".join([*rows, head]) + "\n", encoding="utf-8")
    rep = V.Report()
    V.check_baselines(folder, rep)
    assert any("grid.csv" in d for d in rep.drift)


def test_deleted_grid_csv_is_drift(tmp_path):
    import shutil
    shutil.copytree(V.ROOT / "results" / "legacy-v0.1", tmp_path / "results" / "legacy-v0.1")
    folder = _baselines_folder(tmp_path / "results" / "x")
    (folder / "grid.csv").unlink()
    assert any(d.endswith("grid.csv missing") for d in V.check_all(tmp_path).drift)


def test_baseline_tables_without_all_raw_runs_are_not_checkable(tmp_path):
    folder = _baselines_folder(tmp_path)
    (folder / "raw" / "F01.json").unlink()
    rep = V.Report()
    V.check_baselines(folder, rep)
    assert rep.checked == [] and all("F01" in n for n in rep.not_checkable) and len(rep.not_checkable) == 4


def test_frozen_v01_files_must_exist_unchanged(tmp_path):
    import shutil
    legacy = tmp_path / "legacy-v0.1"
    shutil.copytree(V.ROOT / "results" / "legacy-v0.1", legacy)
    rep = V.Report()
    V.check_legacy(legacy, rep)
    assert rep.drift == [] and len(rep.checked) == 5
    (legacy / "leaky.md").unlink()
    (legacy / "fixed.md").write_text("changed", encoding="utf-8")
    rep = V.Report()
    V.check_legacy(legacy, rep)
    assert sorted(d.split("legacy-v0.1/")[1].split(" ")[0].rstrip(":") for d in rep.drift) == ["fixed.md", "leaky.md"]


def test_file_added_to_frozen_v01_is_drift(tmp_path):
    import shutil
    legacy = tmp_path / "legacy-v0.1"
    shutil.copytree(V.ROOT / "results" / "legacy-v0.1", legacy)
    (legacy / "extra.md").write_text("new", encoding="utf-8")
    rep = V.Report()
    V.check_legacy(legacy, rep)
    assert any("extra.md" in d for d in rep.drift)


def test_csv_selector_value_may_contain_spaces(tmp_path):
    (tmp_path / "t.csv").write_text("tool,check,n\nsplint,auth rls initplan,3\nsplint,auth,4\n", encoding="utf-8")
    assert V.resolve(tmp_path, "t.csv", "check=auth rls initplan tool=splint", "n") == "3"


def test_csv_placeholder_with_an_unknown_column_is_an_error(tmp_path):
    root = _root(tmp_path)
    with pytest.raises(ValueError, match="no column 'nope'"):
        V.resolve(root, "results/r/recall.csv", "tenant=small", "nope")


def test_malformed_json_behind_a_placeholder_exits_4(tmp_path, monkeypatch, capsys):
    root = _bare_root(tmp_path)
    (root / "results" / "bad.json").write_text("{", encoding="utf-8")
    (root / "docs").mkdir()
    (root / "docs" / "w.src.md").write_text("{{results/bad.json | v | | s}}", encoding="utf-8")
    monkeypatch.setattr(V, "ROOT", root)
    with pytest.raises(SystemExit) as e:
        V.main(["render"])
    assert e.value.code == 4 and "cannot check" in capsys.readouterr().err
