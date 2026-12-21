"""make verify-results: recompute results tables from raw rows, re-render docs, check results/ links.

python -m rlsproof.verify check    # exit 0 clean, 1 drift, 4 unreadable input (CLAUDE.md §9)
python -m rlsproof.verify render   # write docs/*.md from docs/*.src.md, and docs/charts/*.svg

Recomputes with the writers' own functions, so a check cannot disagree with how a file was written.
A file that cannot be recomputed is reported as not checkable, never as passed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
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
from rlsproof.recall import PARTIAL, partial_index_used, read_csv, summarize
from rlsproof.run import bound_columns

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


def _keyed(name: str, rows: list[dict[str, Any]], key: Any, rep: Report) -> dict[Any, dict[str, Any]]:
    """Rows by key; a key that appears more than once is drift (a dict would keep only the last)."""
    out: dict[Any, dict[str, Any]] = {}
    for r in rows:
        k = key(r)
        if k in out:
            rep.drift.append(f"{name}: {'/'.join(str(x) for x in k)} appears more than once")
        out[k] = r
    return out


def check_recall(folder: Path, rep: Report) -> None:
    """recall.csv against summarize(recall.jsonl). rows is run metadata, read from the csv.

    index_used comes from the saved plans; runs before 2026-12-19 did not save them."""
    csv_path = folder / "recall.csv"
    raw = folder / "recall.jsonl"
    if not csv_path.exists():
        if raw.exists():
            rep.not_checkable.append(f"{_rel(raw)}: no recall.csv")
        return
    name = _rel(csv_path)
    if not raw.exists():
        rep.not_checkable.append(f"{name}: no recall.jsonl")
        return
    env = json.loads((folder / "env.json").read_text(encoding="utf-8")).get("recall", {})
    if "bootstrap_seed" not in env or "bootstrap_resamples" not in env:
        rep.not_checkable.append(f"{name}: env.json has no recall bootstrap seed and resamples")
        return
    cells = read_csv(csv_path)
    rows = [json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not cells or not rows:
        rep.not_checkable.append(f"{name}: recall.csv or recall.jsonl has no rows")
        return
    committed = _keyed(name, cells, lambda c: (c["tenant"], c["setting"]), rep)
    tenant_rows = {t: int(c["rows"]) for (t, _), c in committed.items()}
    index_used = {k: c["index_used"] == "yes" for k, c in committed.items()}
    unsaved = []
    for t, s in sorted(k for k in committed if k[1] in PARTIAL):
        plan = folder / "explain" / f"{t}-{s}.txt"
        if plan.exists():
            index_used[(t, s)] = partial_index_used(plan.read_text(encoding="utf-8"), t)
        else:
            unsaved.append(f"{t}/{s}")
    if unsaved:
        rep.not_checkable.append(f"{name}: index_used has no saved plan for {', '.join(unsaved)}")
    fresh = {(c["tenant"], c["setting"]): c for c in
             summarize(rows, tenant_rows, index_used, int(env["bootstrap_seed"]), int(env["bootstrap_resamples"]),
                       gated=env.get("gated_setting", "iterative"))}   # runs before 2026-12-18 gated iterative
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
    older = bound_info.get("per_path") or {}
    per_path = per_cell is None and bool(older) and all("n" in v for v in older.values())
    if per_path:     # 2026-12-15 to 16: one cell per path, no transport, state or sent
        per_cell = older
    if per_cell is None:
        why = " (older format: leak_bound.per_path)" if "per_path" in bound_info else ""
        rep.not_checkable.append(f"{name}: no leak_bound.per_cell{why}")
        return
    if not per_cell:
        rep.not_checkable.append(f"{name}: leak_bound.per_cell is empty")
        return
    md_path = json_path.with_suffix(".md")

    def split(key: str) -> tuple[str, str | None]:
        path, _, transport = key.rpartition("@")
        return (key, None) if per_path else (path, transport)

    if md_path.exists():
        rows = _keyed(md_name, _md_table(md_path.read_text(encoding="utf-8"), "95% upper bound"),
                      lambda r: (r.get("path"), r.get("transport")), rep)
        for path, transport in sorted(rows.keys() - {split(k) for k in per_cell}, key=str):
            rep.drift.append(f"{md_name}: table row {path}@{transport} not in leak_bound.per_cell")
    else:
        rep.drift.append(f"{md_name} missing")
    for key, v in per_cell.items():
        n, leak = v["n"], v["leak"]
        if n != v["clean"] + leak:
            rep.drift.append(f"{name}: {key} n {n} != clean {v['clean']} + leak {leak}")
        want = bound(leak, n)["upper_95"]
        if (want is None) != (v["upper_95"] is None) or (want is not None and not _close(want, v["upper_95"])):
            rep.drift.append(f"{name}: {key} upper_95 {v['upper_95']!r} != recomputed {want!r}")
        if not md_path.exists():
            continue
        row = rows.get(split(key))
        if row is None:
            rep.drift.append(f"{md_name}: no table row for {key}")
            continue
        shown = bound_columns({"state": None, "sent": None, **v, "upper_95": want})
        for col, val in shown.items():
            if per_path and col in ("state", "sent", "clean"):
                continue     # not columns of the older table
            if row.get(col) != val:
                rep.drift.append(f"{md_name}: {key} {col} {row.get(col)!r} != {val!r}")
    rep.checked.append(name)


def _build_dirs(tol_path: Path, root: Path) -> list[Path]:
    listed = tol_path.parent / "builds.txt"
    if listed.exists():
        return [root / line.strip() for line in listed.read_text(encoding="utf-8").splitlines() if line.strip()]
    runs = [d for d in tol_path.parent.iterdir() if d.is_dir() and re.fullmatch(r"run\d+", d.name)]
    return sorted(runs, key=lambda d: int(d.name[3:]))


def _compare_rows(name: str, committed: list[dict[str, str]], fresh: list[dict[str, Any]],
                  key_cols: tuple[str, ...], rep: Report) -> None:
    c = _keyed(name, committed, lambda r: tuple(r[k] for k in key_cols), rep)
    f = {tuple(str(r[k]) for k in key_cols): r for r in fresh}
    have = set(committed[0]) if committed else set()
    want = set(fresh[0]) if fresh else set()
    # legacy: tolerance files written before --builds have no builds column; only valid for builds == 1
    legacy = have == want - {"builds"} and all(r.get("builds") == 1 for r in fresh)
    if have != want and not legacy:
        rep.drift.append(f"{name}: columns {sorted(have)} != recomputed {sorted(want)}")
    for k in sorted(c.keys() ^ f.keys()):
        rep.drift.append(f"{name}: {'/'.join(k)} in only one of the file and the recompute")
    for k in sorted(c.keys() & f.keys()):
        for col, val in c[k].items():
            if col not in f[k]:
                continue   # already reported as a column difference
            new = f[k][col]
            ok = _close(float(val), float(new)) if isinstance(new, float) else str(new) == val
            if not ok:
                rep.drift.append(f"{name}: {'/'.join(k)} {col} {val!r} != recomputed {new!r}")


def _skip_agreement(folder: Path, why: str, rep: Report) -> None:
    """tolerance.csv, gate.csv and compare.txt are all recomputed from the build folders."""
    for name in ("tolerance.csv", "gate.csv", "compare.txt"):
        if (folder / name).exists():
            rep.not_checkable.append(f"{_rel(folder / name)}: {why}")


def check_tolerance(tol_path: Path, rep: Report, root: Path = ROOT) -> None:
    builds = _build_dirs(tol_path, root)
    missing = [b for b in builds if not (b / "recall.csv").exists()]
    if missing or not builds:
        _skip_agreement(tol_path.parent, f"build folders missing: {[_rel(b) for b in missing] or 'none found'}", rep)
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
    if (tol_path.parent / "compare.txt").exists():
        _check_compare(tol_path, b_count, rep, root)


def _check_compare(tol_path: Path, builds: int, rep: Report, root: Path) -> None:
    """compare.txt against compare_lines on the two run folders (each holding buildN/ folders)."""
    out = tol_path.parent / "compare.txt"
    runs = sorted(d for d in tol_path.parent.iterdir()
                  if d.is_dir() and any(b.is_dir() and re.fullmatch(r"build\d+", b.name) for b in d.iterdir()))
    if len(runs) != 2:
        rep.not_checkable.append(f"{_rel(out)}: needs exactly 2 run folders with buildN/ folders, found {len(runs)}")
        return
    lines, _ = recall_agree.compare_lines(tol_path, runs[0], runs[1], builds, root)
    if out.read_text(encoding="utf-8").splitlines() != lines:
        rep.drift.append(f"{_rel(out)}: differs from recall_agree compare on {runs[0].name} and {runs[1].name}")
    rep.checked.append(_rel(out))


def check_baselines(folder: Path, rep: Report) -> None:
    """grid, twins, coverage and the verdict against the raw findings, with today's manifest and mapping."""
    from baselines.common import Finding, ToolResult
    from baselines.run import tables
    from leakyrag import manifest
    names = ("grid.csv", "twins.csv", "coverage.csv", "summary.txt")
    expected = ["fixed", *(k for k, f in manifest.forms().items() if f.sql is not None)]
    missing = [n for n in expected if not (folder / "raw" / f"{n}.json").exists()]
    if missing:
        rep.not_checkable += [f"{_rel(folder / n)}: raw runs missing: {', '.join(missing)}"
                              for n in names if (folder / n).exists()]
        return
    runs = {}
    for run in expected:
        raw = json.loads((folder / "raw" / f"{run}.json").read_text(encoding="utf-8"))
        runs[run] = {t: ToolResult(**{**r, "findings": [Finding(**f) for f in r["findings"]]}) for t, r in raw.items()}
    csvs, verdict, _ = tables(runs)
    want = {n: (header, sorted([str(x) for x in r] for r in rows)) for n, (header, rows) in csvs.items()}
    for n in names:
        path = folder / n
        if not path.exists():
            rep.drift.append(f"{_rel(path)} missing")
            continue
        if n == "summary.txt":
            same = path.read_text(encoding="utf-8") == verdict + "\n"
        else:
            with path.open(newline="", encoding="utf-8") as fh:
                head, *body = csv.reader(fh)
                same = (head, sorted(body)) == want[n]     # header in place; row order is not part of the table
        if not same:
            rep.drift.append(f"{_rel(path)}: differs from the tables recomputed from raw/")
        rep.checked.append(_rel(path))


# sha256 with LF line endings. The folder is frozen, so any change is drift.
LEGACY = {"README.md": "e54750ab384eb95709c1e358c63c5022ef1cc0ca80057cf88079423aa783b6bf",
          "fixed.json": "1bbcdd3d472439586923fa1972912138dc1069910a617648287c327bfaee90cc",
          "fixed.md": "d1a37eed19f0a31d7ca516c4875d22c6e820667867ab582a6a3942d603d460b1",
          "leaky.json": "8b876f646d300937ee364d5fadbeda60c50ab6b2eed23522d1f22857549ac42c",
          "leaky.md": "c5224b74c814d9abf7f3b50b8a2248a3c92a71973c468919bdb226b0ff6f5c0a"}


def check_legacy(folder: Path, rep: Report) -> None:
    for extra in sorted({p.name for p in folder.iterdir()} - LEGACY.keys() if folder.is_dir() else ()):
        rep.drift.append(f"{_rel(folder / extra)}: file added to the frozen v0.1 folder")
    for name, sha in LEGACY.items():
        path = folder / name
        if not path.exists():
            rep.drift.append(f"{_rel(path)} missing")
            continue
        if hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != sha:
            rep.drift.append(f"{_rel(path)}: frozen v0.1 file has changed")
        rep.checked.append(_rel(path))


# [a](url), [a](<url>), either with a "title", and the definition line of a reference link: [a]: url
LINK = re.compile(r"(?:\]\(|^ {0,3}\[[^\]]+\]:)[ \t]*(?:<([^>\n]*results/[^>\n]*)>|([^)\s<]*results/[^)\s]*))", re.MULTILINE)


def check_links(doc: Path, rep: Report) -> None:
    for angle, plain in LINK.findall(doc.read_text(encoding="utf-8")):
        target = angle or plain
        if "://" in target:
            continue
        if not (doc.parent / target.split("#", 1)[0]).resolve().exists():
            rep.drift.append(f"{_rel(doc)}: link to {target} does not resolve")
    rep.checked.append(_rel(doc))


PLACEHOLDER = re.compile(r"\{\{(.+?)\}\}")


def resolve(root: Path, path: str, selector: str, column: str) -> Any:
    src = root / path
    if src.suffix == ".csv":
        want = dict(part.split("=", 1) for part in re.split(r"\s+(?=\w+=)", selector) if part)   # values may hold spaces
        with src.open(newline="", encoding="utf-8") as fh:
            rows = [r for r in csv.DictReader(fh) if all(r.get(k) == v for k, v in want.items())]
        if len(rows) != 1:
            raise ValueError(f"{path} | {selector}: matches {len(rows)} rows, needs exactly 1 row")
        if column not in rows[0]:
            raise ValueError(f"{path}: no column {column!r}")
        return rows[0][column]
    if column:
        raise ValueError(f"{path} | {selector}: a JSON placeholder takes no column, got {column!r}")
    value: Any = json.loads(src.read_text(encoding="utf-8"))
    for bracket, plain in re.findall(r"\[([^\]]+)\]|([^.\[\]]+)", selector):
        part = bracket or plain
        value = value[int(part)] if isinstance(value, list) else value[part]
    if not isinstance(value, str | int | float):
        kind = type(value).__name__
        raise ValueError(f"{path} | {selector}: resolves to {kind}, needs a string or number")  # noqa: TRY004
    return value


def _fmt(value: Any, spec: str) -> str:
    if not spec:
        return str(value)
    if isinstance(value, str) and spec[-1] in "%fegd":
        value = int(value) if spec[-1] == "d" else float(value)
    return format(value, spec)


def render_text(src: str, out_path: Path, root: Path, cited: set[str] | None = None) -> str:
    def one(m: re.Match[str]) -> str:
        parts = [p.strip() for p in m.group(1).split("|")]
        if len(parts) != 4:
            raise ValueError(f"placeholder needs 4 fields: {m.group(0)}")
        path, selector, column, spec = parts
        nolink = spec.endswith("!nolink")
        spec = spec.removesuffix("!nolink").strip()
        text = _fmt(resolve(root, path, selector, column), spec)
        if cited is not None:
            cited.add(path)
        if nolink:
            return text
        return f"[{text}]({Path(os.path.relpath(root / path, out_path.parent)).as_posix()})"
    out = PLACEHOLDER.sub(one, src)
    for line in out.splitlines():
        if "{{" in line or "}}" in line:
            raise ValueError(f"unparsed placeholder near: {line.strip()[:80]}")
    return out


RECALL_SRC = "results/2026-12-18-48250cb-recall/solo/recall.csv"
COVERAGE_SRC = "results/2026-12-16-e9fd7ff/baselines/grid.csv"


def render_charts(root: Path, cited: set[str] | None = None) -> dict[Path, str]:
    from rlsproof.charts import coverage_chart, recall_chart
    missing = [s for s in (RECALL_SRC, COVERAGE_SRC) if not (root / s).exists()]
    if missing:
        if any((root / "docs" / "charts").glob("*.svg")):
            raise ValueError(f"chart source missing: {', '.join(missing)}")
        return {}   # no sources and no committed charts (a bare temp root)
    cells = [c for c in read_csv(root / RECALL_SRC) if c["tenant"] != "all"]
    with (root / COVERAGE_SRC).open(newline="", encoding="utf-8") as fh:
        grid = list(csv.DictReader(fh))
    if cited is not None:
        cited |= {RECALL_SRC, COVERAGE_SRC}
    charts = root / "docs" / "charts"
    return {charts / "recall-full-rate.svg": recall_chart(cells, RECALL_SRC),
            charts / "baseline-coverage.svg": coverage_chart(grid, COVERAGE_SRC)}


def render_all(root: Path, write: bool, cited: set[str] | None = None) -> dict[Path, str]:
    out: dict[Path, str] = {}
    for src in sorted((root / "docs").glob("*.src.md")):
        target = src.with_name(src.name.removesuffix(".src.md") + ".md")
        out[target] = render_text(src.read_text(encoding="utf-8"), target, root, cited)
    out.update(render_charts(root, cited))
    if write:
        for path, text in out.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    return out


def check_docs(root: Path, rep: Report) -> set[str]:
    """Rendered docs and charts against the committed files; returns the results paths they cite."""
    cited: set[str] = set()
    rendered = render_all(root, write=False, cited=cited)
    for path, text in rendered.items():
        on_disk = path.read_bytes().decode("utf-8") if path.exists() else None
        if on_disk != text:
            rep.drift.append(f"{_rel(path)}: differs from its source; run python -m rlsproof.verify render")
        rep.checked.append(_rel(path))
    for svg in sorted((root / "docs" / "charts").glob("*.svg")):
        if svg not in rendered:
            rep.drift.append(f"{_rel(svg)}: not produced by render")
    return cited


def _docs(root: Path) -> list[Path]:
    docs = [root / "README.md", root / "SECURITY.md", root / "CLAUDE.md"]
    docs += sorted((root / "leakyrag").rglob("*.md"))
    docs += [p for p in sorted((root / "docs").rglob("*.md"))
             if "superpowers" not in p.relative_to(root).parts and not p.name.endswith(".src.md")]
    return [d for d in docs if d.exists()]


def _is_report(j: Path) -> bool:
    data = json.loads(j.read_text(encoding="utf-8"))
    return isinstance(data, dict) and ("variant" in data or "leak_bound" in data)


def check_all(root: Path = ROOT) -> Report:
    rep = Report()
    results = root / "results"
    for folder in sorted(p for p in results.rglob("*") if p.is_dir() and "legacy-v0.1" not in p.parts):
        check_recall(folder, rep)
        for j in sorted(folder.glob("*.json")):
            if _is_report(j):
                check_bound(j, rep)
        if (folder / "tolerance.csv").exists():
            check_tolerance(folder / "tolerance.csv", rep, root)
        else:
            _skip_agreement(folder, "no tolerance.csv", rep)
        if any((folder / n).exists() for n in ("grid.csv", "twins.csv", "coverage.csv", "summary.txt")):
            check_baselines(folder, rep)
    check_legacy(results / "legacy-v0.1", rep)
    check_links(results / "legacy-v0.1" / "README.md", rep)
    for d in _docs(root):
        check_links(d, rep)
    cited = check_docs(root, rep)
    for path in sorted(cited):
        if _rel(root / path) not in rep.checked:
            rep.not_checkable.append(f"{_rel(root / path)}: cited by docs, not recomputed")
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
