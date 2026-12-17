"""Do two recall runs agree? (week 7a spec D9; rule in docs/methodology.md)

python -m rlsproof.recall_agree calibrate --out tolerance.csv <run dir> <run dir> <run dir> [...]
python -m rlsproof.recall_agree compare --tolerance tolerance.csv <run dir A> <run dir B>
python -m rlsproof.recall_agree calibrate --builds B --out tolerance.csv <build dir> <build dir> [...]
python -m rlsproof.recall_agree compare --builds B --tolerance tolerance.csv <run dir A> <run dir B>

calibrate: from K >= 3 runs, each (tenant, setting) cell gets tolerance = max(4 x SD of mean
recall@10 over the runs, 1 / (10 x queries)), the second term being one chunk hit.
With --builds B > 1 a run is the mean of B builds, so the tolerance is divided by sqrt(B) (floor kept),
calibrate also writes builds.txt, and compare takes run folders that hold B buildN/ folders each.
calibrate also writes gate.csv (tenant, builds, passes) next to the tolerance file.
compare: two runs agree when every cell's means differ by no more than its tolerance and both runs
have the same cells. The gate is only reported: a tenant is unstable when A and B differ or when
gate.csv shows some but not all builds passing. Needs gate.csv next to the tolerance file,
with the runs' gated tenants and builds equal to the tolerance file's runs.
Exit 0 agree (or calibrated), 1 disagree, 4 unreadable input.
"""
from __future__ import annotations

import argparse
import csv
import math
import re
import statistics
import sys
from pathlib import Path
from typing import Any

from rlsproof.recall import read_csv, recall_gate

ROOT = Path(__file__).resolve().parent.parent
MIN_RUNS = 3
SD_FACTOR = 4
TOL_FIELDS = ["tenant", "setting", "runs", "queries", "mean_of_means", "sd", "tolerance", "builds"]
GATE_FIELDS = ["tenant", "builds", "passes"]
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


def calibrate(runs: list[list[dict[str, Any]]], builds: int = 1) -> list[dict[str, Any]]:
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
                    "tolerance": max(SD_FACTOR * sd / math.sqrt(builds), 1 / (10 * q)), "builds": builds})
    return out


def mean_of_builds(builds: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """A run of B builds: each cell's mean recall@10 is the mean of its B build means (week 9 spec §4)."""
    idx = [_index(b, f"build {i + 1}") for i, b in enumerate(builds)]
    if any(set(i) != set(idx[0]) for i in idx):
        raise ValueError("builds do not have the same cell set")
    out = []
    for key in sorted(idx[0]):
        cells = [i[key] for i in idx]
        for col in ("queries", "gated"):
            if len({c[col] for c in cells}) != 1:
                raise ValueError(f"{key[0]}/{key[1]}: {col} differ between builds")
        out.append({"tenant": key[0], "setting": key[1], "queries": cells[0]["queries"],
                    "gated": cells[0]["gated"], "mean_recall": statistics.fmean(c["mean_recall"] for c in cells),
                    "full_lo": min(c["full_lo"] for c in cells)})
    return out


def _build_dirs_of(run: Path) -> list[Path]:
    return sorted((d for d in run.iterdir() if d.is_dir() and re.fullmatch(r"build\d+", d.name)),
                  key=lambda d: int(d.name[5:]))


def _builds_of(run: Path, b: int) -> list[list[dict[str, Any]]]:
    dirs = _build_dirs_of(run)
    if len(dirs) != b:
        raise ValueError(f"{run}: {len(dirs)} build folders, --builds says {b}")
    return [read_csv(d / "recall.csv") for d in dirs]


def write_tolerance(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=TOL_FIELDS)
        w.writeheader()
        w.writerows(rows)


def read_tolerance(path: Path) -> dict[Key, tuple[float, int, int, int]]:
    """(tolerance, queries, runs, builds) per cell."""
    out: dict[Key, tuple[float, int, int, int]] = {}
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key, tol = (row["tenant"], row["setting"]), float(row["tolerance"])
            if key in out:
                raise ValueError(f"{path}: duplicate cell {key[0]}/{key[1]}")
            if not math.isfinite(tol) or tol < 0:
                raise ValueError(f"{path}: {key[0]}/{key[1]} tolerance {tol} is not finite and non-negative")
            out[key] = (tol, int(row["queries"]), int(row["runs"]), int(row.get("builds") or 1))
    return out


def compare(a: list[dict[str, Any]], b: list[dict[str, Any]],
            tolerance: dict[Key, tuple[float, int, int, int]]) -> list[str]:
    ka, kb = _index(a, "run A"), _index(b, "run B")
    missing = sorted((ka.keys() | kb.keys()) - tolerance.keys())
    if missing:
        raise ValueError("no tolerance for " + ", ".join(f"{t}/{s}" for t, s in missing))
    extra = sorted(tolerance.keys() - (ka.keys() | kb.keys()))
    if extra:
        raise ValueError("tolerance cells in neither run: " + ", ".join(f"{t}/{s}" for t, s in extra))
    problems = [f"{t}/{s}: in one run only" for t, s in sorted(ka.keys() ^ kb.keys())]
    for t, s in sorted(ka.keys() & kb.keys()):
        tol, q, _, _ = tolerance[(t, s)]
        if ka[(t, s)]["queries"] != q or kb[(t, s)]["queries"] != q:
            raise ValueError(f"{t}/{s}: queries differ from the tolerance file ({q})")
        ma, mb = ka[(t, s)]["mean_recall"], kb[(t, s)]["mean_recall"]
        diff = abs(ma - mb)
        if diff > tol + 1e-9:  # float noise: 0.9705 - 0.97 exceeds one chunk hit by 5e-17
            problems.append(f"{t}/{s}: mean recall@10 {ma:.4f} vs {mb:.4f}, "
                            f"differs by {diff:.4f} > tolerance {tol:.4f}")
    return problems


def gate_counts(runs: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Per gated tenant: how many of the builds pass the recall gate."""
    fails = [set(recall_gate(r)) for r in runs]
    tenants = sorted({c["tenant"] for c in runs[0] if c["gated"] == "yes"})
    return [{"tenant": t, "builds": len(runs), "passes": sum(t not in f for f in fails)} for t in tenants]


def write_gate(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=GATE_FIELDS)
        w.writeheader()
        w.writerows(rows)


def read_gate(path: Path) -> dict[str, tuple[int, int]]:
    """(builds, passes) per tenant."""
    out: dict[str, tuple[int, int]] = {}
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["tenant"] in out:
                raise ValueError(f"{path}: duplicate tenant {row['tenant']}")
            builds, passes = int(row["builds"]), int(row["passes"])
            if builds < 1 or not 0 <= passes <= builds:
                raise ValueError(f"{path}: {row['tenant']} has {passes} passes in {builds} builds")
            out[row["tenant"]] = (builds, passes)
    return out


def gate_lines(a: list[dict[str, Any]], b: list[dict[str, Any]], counts: dict[str, tuple[int, int]],
               tolerance: dict[Key, tuple[float, int, int, int]]) -> list[str]:
    """One line per gated tenant; unstable when A and B differ or the calibration builds disagree.

    gate.csv must cover exactly the runs' gated tenants and come from the builds tolerance.csv used."""
    fa, fb = set(recall_gate(a)), set(recall_gate(b))
    tenants = sorted({c["tenant"] for c in a + b if c["gated"] == "yes"})
    if set(tenants) != counts.keys():
        raise ValueError(f"gate.csv tenants {sorted(counts)} differ from the runs' gated tenants {tenants}")
    for (t, s), (_, _, runs, _) in sorted(tolerance.items()):
        if t in counts and counts[t][0] != runs:
            raise ValueError(f"{t}: gate.csv has {counts[t][0]} builds, tolerance.csv {t}/{s} has {runs} runs")
    lines = []
    for t in tenants:
        builds, passes = counts[t]
        unstable = (t in fa) != (t in fb) or 0 < passes < builds
        lines.append(f"gate {t}: A {'fail' if t in fa else 'pass'}, B {'fail' if t in fb else 'pass'}, "
                     f"calibration builds passing {passes}/{builds}" + (", unstable" if unstable else ""))
    return lines


def compare_lines(tol_path: Path, run_a: Path, run_b: Path, builds: int,
                  root: Path = ROOT) -> tuple[list[str], bool]:
    """What compare prints (gate lines, problems, verdict) and whether the runs agree.

    Used by main and by make verify-results to recheck a committed compare.txt."""
    if run_a.resolve() == run_b.resolve():
        raise ValueError("run A and run B are the same folder")
    tolerance = read_tolerance(tol_path)
    if not tolerance:
        raise ValueError(f"{tol_path}: no rows")
    wrong = sorted({b for *_, b in tolerance.values()} - {builds})
    if wrong:
        raise ValueError(f"tolerance file is for builds={wrong}, --builds is {builds}")
    lines: list[str] = []
    if builds > 1:
        listed = tol_path.parent / "builds.txt"
        calibration = {(root / x.strip()).resolve() for x in listed.read_text(encoding="utf-8").splitlines()
                       if x.strip()} if listed.exists() else set()
        for run in (run_a, run_b):
            reused = [d for d in _build_dirs_of(run) if d.resolve() in calibration]
            if reused:
                raise ValueError(f"{reused[0]} is a calibration build listed in builds.txt")
        ba, bb = _builds_of(run_a, builds), _builds_of(run_b, builds)
        problems = compare(mean_of_builds(ba), mean_of_builds(bb), tolerance)
        ga = {g["tenant"]: g for g in gate_counts(ba)}
        gb = {g["tenant"]: g for g in gate_counts(bb)}
        if ga.keys() != gb.keys():
            raise ValueError(f"gated tenants differ: A {sorted(ga)}, B {sorted(gb)}")
        for t in sorted(ga):
            lines.append(f"gate {t}: A passes {ga[t]['passes']}/{ga[t]['builds']} builds, "
                         f"B passes {gb[t]['passes']}/{gb[t]['builds']} builds")
    else:
        a, b = read_csv(run_a / "recall.csv"), read_csv(run_b / "recall.csv")
        problems = compare(a, b, tolerance)
        lines += gate_lines(a, b, read_gate(tol_path.parent / "gate.csv"), tolerance)
    lines += problems
    lines.append("agree" if not problems else f"disagree: {len(problems)} problem(s)")
    return lines, not problems


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    cal = sub.add_parser("calibrate", help="write per-cell tolerances from K >= 3 runs")
    cal.add_argument("--out", type=Path, required=True)
    cal.add_argument("--builds", type=int, default=1)
    cal.add_argument("runs", type=Path, nargs="+")
    cmp_ = sub.add_parser("compare", help="do two runs agree within the calibrated tolerances?")
    cmp_.add_argument("--tolerance", type=Path, required=True)
    cmp_.add_argument("--builds", type=int, default=1)
    cmp_.add_argument("run_a", type=Path)
    cmp_.add_argument("run_b", type=Path)
    return ap


def main(argv: list[str] | None = None) -> None:
    try:
        args = _parser().parse_args(argv)
        if args.builds < 1:
            raise ValueError("--builds must be at least 1")
    except SystemExit as e:
        sys.exit(4 if e.code else 0)
    except ValueError as e:
        print(f"cannot run: {e}", file=sys.stderr)
        sys.exit(4)
    try:
        if args.cmd == "calibrate":
            if len({d.resolve() for d in args.runs}) != len(args.runs):
                raise ValueError("the same run directory is given more than once")
            runs = [read_csv(d / "recall.csv") for d in args.runs]
            rows, gate = calibrate(runs, args.builds), gate_counts(runs)
            builds_txt = "".join(d.resolve().relative_to(ROOT).as_posix() + "\n" for d in args.runs) \
                if args.builds > 1 else None  # validated before any file is written
            write_tolerance(args.out, rows)
            write_gate(args.out.parent / "gate.csv", gate)
            if builds_txt is not None:
                (args.out.parent / "builds.txt").write_text(builds_txt, encoding="utf-8")
            print(args.out)
            for g in gate:
                print(f"gate {g['tenant']}: {g['passes']}/{g['builds']} builds pass")
            sys.exit(0)
        lines, ok = compare_lines(args.tolerance, args.run_a, args.run_b, args.builds)
    except Exception as e:  # noqa: BLE001 - any bad input is unreadable, never agreement
        print(f"cannot compare: {e}", file=sys.stderr)
        sys.exit(4)
    for line in lines:
        print(line)
    sys.exit(0 if ok else 1)

if __name__ == "__main__":
    main()
