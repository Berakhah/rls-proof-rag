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
