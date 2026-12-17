"""make verify-results: recompute results tables from raw rows, re-render docs, check results/ links.

python -m rlsproof.verify check    # exit 0 clean, 1 drift, 4 unreadable input (CLAUDE.md §9)
python -m rlsproof.verify render   # write docs/*.md from docs/*.src.md, and docs/charts/*.svg

Recomputes with the writers' own functions, so a check cannot disagree with how a file was written.
A file that cannot be recomputed is reported as not checkable, never as passed.
"""
from __future__ import annotations

import csv
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rlsproof import recall_agree
from rlsproof.probes import bound
from rlsproof.recall import read_csv, summarize
from rlsproof.run import _pct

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


def _md_table(md: str, header_has: str) -> list[dict[str, str]]:
    """Rows of the first Markdown table whose header line contains header_has."""
    lines = md.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("|") and header_has in line:
            head = [c.strip() for c in line.strip().strip("|").split("|")]
            out = []
            for row in lines[i + 2:]:
                if not row.startswith("|"):
                    break
                out.append(dict(zip(head, (c.strip() for c in row.strip().strip("|").split("|")), strict=False)))
            return out
    return []


def check_bound(json_path: Path, rep: Report) -> None:
    name = _rel(json_path)
    md_name = name.removesuffix(".json") + ".md"
    report = json.loads(json_path.read_text(encoding="utf-8"))
    per_cell = (report.get("leak_bound") or {}).get("per_cell")
    if per_cell is None:
        rep.not_checkable.append(f"{name}: no leak_bound.per_cell (written before week 3)")
        return
    rows = {(r.get("path"), r.get("transport")): r
            for r in _md_table(json_path.with_suffix(".md").read_text(encoding="utf-8"), "95% upper bound")}
    for key, v in per_cell.items():
        path, transport = key.rsplit("@", 1)
        n, leak = v["n"], v["leak"]
        if n != v["clean"] + leak:
            rep.drift.append(f"{name}: {key} n {n} != clean {v['clean']} + leak {leak}")
        want = bound(leak, n)["upper_95"]
        if (want is None) != (v["upper_95"] is None) or (want is not None and not _close(want, v["upper_95"])):
            rep.drift.append(f"{name}: {key} upper_95 {v['upper_95']!r} != recomputed {want!r}")
        row = rows.get((path, transport))
        if row is None:
            rep.drift.append(f"{md_name}: no table row for {key}")
            continue
        shown = "n/a" if want is None else _pct(want)
        for col, val in (("N", str(n)), ("leaks", str(leak)), ("95% upper bound", shown)):
            if row.get(col) != val:
                rep.drift.append(f"{md_name}: {key} {col} {row.get(col)!r} != {val!r}")
    rep.checked.append(name)


def _build_dirs(tol_path: Path) -> list[Path]:
    listed = tol_path.parent / "builds.txt"
    if listed.exists():
        return [ROOT / line.strip() for line in listed.read_text(encoding="utf-8").splitlines() if line.strip()]
    runs = [d for d in tol_path.parent.iterdir() if d.is_dir() and re.fullmatch(r"run\d+", d.name)]
    return sorted(runs, key=lambda d: int(d.name[3:]))


def _compare_rows(name: str, committed: list[dict[str, str]], fresh: list[dict[str, Any]],
                  key_cols: tuple[str, ...], rep: Report) -> None:
    c = {tuple(r[k] for k in key_cols): r for r in committed}
    f = {tuple(str(r[k]) for k in key_cols): r for r in fresh}
    for k in sorted(c.keys() ^ f.keys()):
        rep.drift.append(f"{name}: {'/'.join(k)} in only one of the file and the recompute")
    for k in sorted(c.keys() & f.keys()):
        for col, val in c[k].items():
            want = f[k][col]
            ok = _close(float(val), float(want)) if isinstance(want, float) else str(want) == val
            if not ok:
                rep.drift.append(f"{name}: {'/'.join(k)} {col} {val!r} != recomputed {want!r}")


def check_tolerance(tol_path: Path, rep: Report) -> None:
    builds = _build_dirs(tol_path)
    missing = [b for b in builds if not (b / "recall.csv").exists()]
    if missing or not builds:
        rep.not_checkable.append(f"{_rel(tol_path)}: build folders missing: {[_rel(b) for b in missing] or 'none found'}")
        return
    runs = [read_csv(b / "recall.csv") for b in builds]
    with tol_path.open(newline="", encoding="utf-8") as fh:
        committed = list(csv.DictReader(fh))
    b_count = int(committed[0].get("builds") or 1) if committed else 1
    _compare_rows(_rel(tol_path), committed, recall_agree.calibrate(runs, b_count), ("tenant", "setting"), rep)
    rep.checked.append(_rel(tol_path))
    gate = tol_path.parent / "gate.csv"
    if gate.exists():
        with gate.open(newline="", encoding="utf-8") as fh:
            _compare_rows(_rel(gate), list(csv.DictReader(fh)), recall_agree.gate_counts(runs), ("tenant",), rep)
        rep.checked.append(_rel(gate))
