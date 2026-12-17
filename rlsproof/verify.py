"""make verify-results: recompute results tables from raw rows, re-render docs, check results/ links.

python -m rlsproof.verify check    # exit 0 clean, 1 drift, 4 unreadable input (CLAUDE.md §9)
python -m rlsproof.verify render   # write docs/*.md from docs/*.src.md, and docs/charts/*.svg

Recomputes with the writers' own functions, so a check cannot disagree with how a file was written.
A file that cannot be recomputed is reported as not checkable, never as passed.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys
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
    bound_info = report.get("leak_bound") or {}
    per_cell = bound_info.get("per_cell")
    if per_cell is None:
        why = " (older format: leak_bound.per_path)" if "per_path" in bound_info else ""
        rep.not_checkable.append(f"{name}: no leak_bound.per_cell{why}")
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


LINK = re.compile(r"\]\(([^)\s]*results/[^)\s]*)\)")


def check_links(doc: Path, rep: Report) -> None:
    for target in LINK.findall(doc.read_text(encoding="utf-8")):
        if "://" in target:
            continue
        if not (doc.parent / target.split("#", 1)[0]).resolve().exists():
            rep.drift.append(f"{_rel(doc)}: link to {target} does not resolve")
    rep.checked.append(_rel(doc))


PLACEHOLDER = re.compile(r"\{\{(.+?)\}\}")


def resolve(root: Path, path: str, selector: str, column: str) -> Any:
    src = root / path
    if src.suffix == ".csv":
        want = dict(part.split("=", 1) for part in selector.split())
        with src.open(newline="", encoding="utf-8") as fh:
            rows = [r for r in csv.DictReader(fh) if all(r.get(k) == v for k, v in want.items())]
        if len(rows) != 1:
            raise ValueError(f"{path} | {selector}: matches {len(rows)} rows, needs exactly 1 row")
        if column not in rows[0]:
            raise ValueError(f"{path}: no column {column!r}")
        return rows[0][column]
    value: Any = json.loads(src.read_text(encoding="utf-8"))
    for bracket, plain in re.findall(r"\[([^\]]+)\]|([^.\[\]]+)", selector):
        part = bracket or plain
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def _fmt(value: Any, spec: str) -> str:
    if not spec:
        return str(value)
    if isinstance(value, str) and spec[-1] in "%fegd":
        value = int(value) if spec[-1] == "d" else float(value)
    return format(value, spec)


def render_text(src: str, out_path: Path, root: Path) -> str:
    def one(m: re.Match[str]) -> str:
        parts = [p.strip() for p in m.group(1).split("|")]
        if len(parts) != 4:
            raise ValueError(f"placeholder needs 4 fields: {m.group(0)}")
        path, selector, column, spec = parts
        nolink = spec.endswith("!nolink")
        spec = spec.removesuffix("!nolink").strip()
        text = _fmt(resolve(root, path, selector, column), spec)
        if nolink:
            return text
        return f"[{text}]({Path(os.path.relpath(root / path, out_path.parent)).as_posix()})"
    out = PLACEHOLDER.sub(one, src)
    for line in out.splitlines():
        if "{{" in line or "}}" in line:
            raise ValueError(f"unparsed placeholder near: {line.strip()[:80]}")
    return out


RECALL_SRC = "results/2026-12-17-69b2468/recall.csv"
COVERAGE_SRC = "results/2026-12-16-e9fd7ff/baselines/grid.csv"


def render_charts(root: Path) -> dict[Path, str]:
    from rlsproof.charts import coverage_chart, recall_chart
    if not (root / RECALL_SRC).exists() or not (root / COVERAGE_SRC).exists():
        return {}
    cells = [c for c in read_csv(root / RECALL_SRC) if c["tenant"] != "all"]
    with (root / COVERAGE_SRC).open(newline="", encoding="utf-8") as fh:
        grid = list(csv.DictReader(fh))
    charts = root / "docs" / "charts"
    return {charts / "recall-full-rate.svg": recall_chart(cells, RECALL_SRC),
            charts / "baseline-coverage.svg": coverage_chart(grid, COVERAGE_SRC)}


def render_all(root: Path, write: bool) -> dict[Path, str]:
    out: dict[Path, str] = {}
    for src in sorted((root / "docs").glob("*.src.md")):
        target = src.with_name(src.name.removesuffix(".src.md") + ".md")
        out[target] = render_text(src.read_text(encoding="utf-8"), target, root)
    out.update(render_charts(root))
    if write:
        for path, text in out.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    return out


def check_docs(root: Path, rep: Report) -> None:
    for path, text in render_all(root, write=False).items():
        on_disk = path.read_bytes().decode("utf-8") if path.exists() else None
        if on_disk != text:
            rep.drift.append(f"{_rel(path)}: differs from its source; run python -m rlsproof.verify render")
        rep.checked.append(_rel(path))


def _docs(root: Path) -> list[Path]:
    docs = [root / "README.md", root / "SECURITY.md"]
    docs += [p for p in sorted((root / "docs").rglob("*.md"))
             if "superpowers" not in p.parts and not p.name.endswith(".src.md")]
    return [d for d in docs if d.exists()]


def _is_report(j: Path) -> bool:
    if not j.with_suffix(".md").exists():
        return False
    data = json.loads(j.read_text(encoding="utf-8"))
    return isinstance(data, dict) and "variant" in data


def check_all(root: Path = ROOT) -> Report:
    rep = Report()
    results = root / "results"
    for folder in sorted(p for p in results.rglob("*") if p.is_dir() and "legacy-v0.1" not in p.parts):
        check_recall(folder, rep)
        for j in sorted(folder.glob("*.json")):
            if _is_report(j):
                check_bound(j, rep)
        if (folder / "tolerance.csv").exists():
            check_tolerance(folder / "tolerance.csv", rep)
    check_links(results / "legacy-v0.1" / "README.md", rep)
    for d in _docs(root):
        check_links(d, rep)
    check_docs(root, rep)
    return rep


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("cmd", choices=["check", "render"])
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        sys.exit(4 if e.code else 0)
    try:
        if args.cmd == "render":
            for path in render_all(ROOT, write=True):
                print(_rel(path))
            sys.exit(0)
        rep = check_all()
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001 - unreadable input is never "clean"
        print(f"verify-results: cannot check: {e}", file=sys.stderr)
        sys.exit(4)
    for line in rep.not_checkable:
        print(f"not checkable: {line}")
    for line in rep.drift:
        print(f"DRIFT {line}")
    print(f"checked {len(rep.checked)}, drift {len(rep.drift)}, not checkable {len(rep.not_checkable)}")
    sys.exit(1 if rep.drift else 0)


if __name__ == "__main__":
    main()
