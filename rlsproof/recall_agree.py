"""Do two recall runs agree? (week 7a spec D9; rule in docs/methodology.md)

python -m rlsproof.recall_agree calibrate --out tolerance.csv <run dir> <run dir> <run dir> [...]
python -m rlsproof.recall_agree compare --tolerance tolerance.csv <run dir A> <run dir B>

calibrate: from K >= 3 runs, each (tenant, setting) cell gets tolerance = max(4 x SD of mean
recall@10 over the runs, 1 / (10 x queries)), the second term being one chunk hit.
compare: two runs agree when every cell's means differ by no more than its tolerance, both runs
have the same cells, and the recall gate gives the same verdict.
Exit 0 agree (or calibrated), 1 disagree, 4 unreadable input.
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from pathlib import Path
from typing import Any

from rlsproof.recall import read_csv, recall_gate

MIN_RUNS = 3
SD_FACTOR = 4
TOL_FIELDS = ["tenant", "setting", "runs", "queries", "mean_of_means", "sd", "tolerance"]
Key = tuple[str, str]


def _index(cells: list[dict[str, Any]], run: str) -> dict[Key, dict[str, Any]]:
    out: dict[Key, dict[str, Any]] = {}
    for c in cells:
        key = (c["tenant"], c["setting"])
        if key in out:
            raise ValueError(f"{run}: duplicate cell {key[0]}/{key[1]}")
        for k, v in c.items():
            if isinstance(v, float) and not math.isfinite(v):
                raise ValueError(f"{run}: {key[0]}/{key[1]} has non-finite {k}")
        out[key] = c
    return out


def calibrate(runs: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    if len(runs) < MIN_RUNS:
        raise ValueError(f"calibration needs at least {MIN_RUNS} runs, got {len(runs)}")
    idx = [_index(r, f"run {i + 1}") for i, r in enumerate(runs)]
    keys = set(idx[0])
    if not keys:
        raise ValueError("calibration runs have no cells")
    if any(set(i) != keys for i in idx):
        raise ValueError("calibration runs do not have the same cell set")
    out = []
    for t, s in sorted(keys):
        cells = [i[(t, s)] for i in idx]
        queries = {c["queries"] for c in cells}
        if len(queries) != 1:
            raise ValueError(f"{t}/{s}: queries differ between runs: {sorted(queries)}")
        q = queries.pop()
        means = [c["mean_recall"] for c in cells]
        sd = statistics.stdev(means)
        out.append({"tenant": t, "setting": s, "runs": len(runs), "queries": q,
                    "mean_of_means": statistics.fmean(means), "sd": sd,
                    "tolerance": max(SD_FACTOR * sd, 1 / (10 * q))})
    return out


def write_tolerance(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=TOL_FIELDS)
        w.writeheader()
        w.writerows(rows)


def read_tolerance(path: Path) -> dict[Key, tuple[float, int]]:
    """(tolerance, queries) per cell."""
    out: dict[Key, tuple[float, int]] = {}
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key, tol = (row["tenant"], row["setting"]), float(row["tolerance"])
            if key in out:
                raise ValueError(f"{path}: duplicate cell {key[0]}/{key[1]}")
            if not math.isfinite(tol) or tol < 0:
                raise ValueError(f"{path}: {key[0]}/{key[1]} tolerance {tol} is not finite and non-negative")
            out[key] = (tol, int(row["queries"]))
    return out


def compare(a: list[dict[str, Any]], b: list[dict[str, Any]],
            tolerance: dict[Key, tuple[float, int]]) -> list[str]:
    ka, kb = _index(a, "run A"), _index(b, "run B")
    missing = sorted((ka.keys() | kb.keys()) - tolerance.keys())
    if missing:
        raise ValueError("no tolerance for " + ", ".join(f"{t}/{s}" for t, s in missing))
    extra = sorted(tolerance.keys() - (ka.keys() | kb.keys()))
    if extra:
        raise ValueError("tolerance cells in neither run: " + ", ".join(f"{t}/{s}" for t, s in extra))
    problems = [f"{t}/{s}: in one run only" for t, s in sorted(ka.keys() ^ kb.keys())]
    for t, s in sorted(ka.keys() & kb.keys()):
        tol, q = tolerance[(t, s)]
        if ka[(t, s)]["queries"] != q or kb[(t, s)]["queries"] != q:
            raise ValueError(f"{t}/{s}: queries differ from the tolerance file ({q})")
        ma, mb = ka[(t, s)]["mean_recall"], kb[(t, s)]["mean_recall"]
        diff = abs(ma - mb)
        if diff > tol + 1e-9:  # float noise: 0.9705 - 0.97 exceeds one chunk hit by 5e-17
            problems.append(f"{t}/{s}: mean recall@10 {ma:.4f} vs {mb:.4f}, "
                            f"differs by {diff:.4f} > tolerance {tol:.4f}")
    ga, gb = recall_gate(a), recall_gate(b)
    if sorted(ga) != sorted(gb):
        problems.append(f"gate verdict differs: {ga or 'pass'} vs {gb or 'pass'}")
    return problems


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    cal = sub.add_parser("calibrate", help="write per-cell tolerances from K >= 3 runs")
    cal.add_argument("--out", type=Path, required=True)
    cal.add_argument("runs", type=Path, nargs="+")
    cmp_ = sub.add_parser("compare", help="do two runs agree within the calibrated tolerances?")
    cmp_.add_argument("--tolerance", type=Path, required=True)
    cmp_.add_argument("run_a", type=Path)
    cmp_.add_argument("run_b", type=Path)
    return ap


def main(argv: list[str] | None = None) -> None:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as e:
        sys.exit(4 if e.code else 0)
    try:
        if args.cmd == "calibrate":
            if len({d.resolve() for d in args.runs}) != len(args.runs):
                raise ValueError("the same run directory is given more than once")
            write_tolerance(args.out, calibrate([read_csv(d / "recall.csv") for d in args.runs]))
            print(args.out)
            sys.exit(0)
        problems = compare(read_csv(args.run_a / "recall.csv"), read_csv(args.run_b / "recall.csv"),
                           read_tolerance(args.tolerance))
    except Exception as e:  # noqa: BLE001 - any bad input is unreadable, never agreement
        print(f"cannot compare: {e}", file=sys.stderr)
        sys.exit(4)
    for p in problems:
        print(p)
    print("agree" if not problems else f"disagree: {len(problems)} problem(s)")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
