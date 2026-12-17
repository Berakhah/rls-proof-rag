"""make verify-results: tables recomputed from raw rows, docs re-rendered, results/ links resolved (week 9 spec §1)."""
import json
from pathlib import Path

from rlsproof import recall as R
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
