"""Do two recall runs agree? (week 7a spec D2; rule in docs/methodology.md)

python -m rlsproof.recall_agree <results folder A> <results folder B>

A cell agrees when |mean A - mean B| <= half the width of A's bootstrap 95% CI. The pair agrees
when every cell agrees, both runs have the same cells, and the recall gate gives the same verdict.
Exit 0 agree, 1 disagree, 4 unreadable input.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any

from rlsproof.recall import read_csv, recall_gate


def _index(cells: list[dict[str, Any]], run: str) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for c in cells:
        key = (c["tenant"], c["setting"])
        if key in out:
            raise ValueError(f"{run}: duplicate cell {key[0]}/{key[1]}")
        for k, v in c.items():
            if isinstance(v, float) and not math.isfinite(v):
                raise ValueError(f"{run}: {key[0]}/{key[1]} has non-finite {k}")
        out[key] = c
    return out


def compare(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> list[str]:
    ka, kb = _index(a, "run A"), _index(b, "run B")
    problems = [f"{t}/{s}: in one run only" for t, s in sorted(ka.keys() ^ kb.keys())]
    for t, s in sorted(ka.keys() & kb.keys()):
        ca, cb = ka[(t, s)], kb[(t, s)]
        tol = (ca["mean_hi"] - ca["mean_lo"]) / 2
        diff = abs(ca["mean_recall"] - cb["mean_recall"])
        if diff > tol:
            problems.append(f"{t}/{s}: mean recall@10 {ca['mean_recall']:.4f} vs {cb['mean_recall']:.4f}, "
                            f"differs by {diff:.4f} > tolerance {tol:.4f}")
    ga, gb = recall_gate(a), recall_gate(b)
    if sorted(ga) != sorted(gb):
        problems.append(f"gate verdict differs: {ga or 'pass'} vs {gb or 'pass'}")
    return problems


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_a", type=Path)
    ap.add_argument("run_b", type=Path)
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        sys.exit(4 if e.code else 0)
    try:
        problems = compare(read_csv(args.run_a / "recall.csv"), read_csv(args.run_b / "recall.csv"))
    except Exception as e:  # noqa: BLE001 - any bad input is unreadable, never agreement
        print(f"cannot compare: {e}", file=sys.stderr)
        sys.exit(4)
    for p in problems:
        print(p)
    print("agree" if not problems else f"disagree: {len(problems)} problem(s)")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
