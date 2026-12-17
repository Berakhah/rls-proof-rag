"""make verify-results: recompute results tables from raw rows, re-render docs, check results/ links.

python -m rlsproof.verify check    # exit 0 clean, 1 drift, 4 unreadable input (CLAUDE.md §9)
python -m rlsproof.verify render   # write docs/*.md from docs/*.src.md, and docs/charts/*.svg

Recomputes with the writers' own functions, so a check cannot disagree with how a file was written.
A file that cannot be recomputed is reported as not checkable, never as passed.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rlsproof.recall import read_csv, summarize

ROOT = Path(__file__).resolve().parent.parent
TOL = 1e-12   # same functions, same seed: anything above float noise is drift


@dataclass
class Report:
    checked: list[str] = field(default_factory=list)
    drift: list[str] = field(default_factory=list)
    not_checkable: list[str] = field(default_factory=list)


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return math.isclose(float(a), float(b), rel_tol=TOL, abs_tol=TOL)
    return bool(a == b)


def _rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return p.as_posix()


def check_recall(folder: Path, rep: Report) -> None:
    """recall.csv against summarize(recall.jsonl). rows and index_used are run metadata, read from the csv."""
    csv_path = folder / "recall.csv"
    if not csv_path.exists():
        return
    name = _rel(csv_path)
    raw = folder / "recall.jsonl"
    if not raw.exists():
        rep.not_checkable.append(f"{name}: no recall.jsonl")
        return
    env = json.loads((folder / "env.json").read_text(encoding="utf-8")).get("recall", {})
    if "bootstrap_seed" not in env or "bootstrap_resamples" not in env:
        rep.not_checkable.append(f"{name}: env.json has no recall bootstrap seed and resamples")
        return
    committed = {(c["tenant"], c["setting"]): c for c in read_csv(csv_path)}
    rows = [json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines() if line.strip()]
    tenant_rows = {t: int(c["rows"]) for (t, _), c in committed.items()}
    index_used = {k: c["index_used"] == "yes" for k, c in committed.items()}
    fresh = {(c["tenant"], c["setting"]): c for c in
             summarize(rows, tenant_rows, index_used, int(env["bootstrap_seed"]), int(env["bootstrap_resamples"]))}
    for t, s in sorted(fresh.keys() ^ committed.keys()):
        rep.drift.append(f"{name}: {t}/{s} in only one of recall.csv and recall.jsonl")
    for t, s in sorted(fresh.keys() & committed.keys()):
        for col, v in fresh[(t, s)].items():
            if not _close(v, committed[(t, s)][col]):
                rep.drift.append(f"{name}: {t}/{s} {col} {committed[(t, s)][col]!r} != recomputed {v!r}")
    rep.checked.append(name)
