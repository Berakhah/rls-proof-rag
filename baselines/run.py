"""Run the pinned baselines over the fixed schema and every database-layer flaw form and twin.

    make baselines                                   # full run
    python -m baselines.run --fixed-only             # coverage check, no flawed database

Exit 0 done, 3 an error cell (no kill-point call), 4 crash. Local scratch stack only.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import subprocess
import sys
import tempfile
import traceback
from dataclasses import asdict
from pathlib import Path

import psycopg

from app.db import check_target, scalar
from baselines import grid, run_rlsgrid, run_splinter, run_supashield
from baselines.common import ToolResult
from leakyrag import manifest as M
from leakyrag import stack
from leakyrag.stack import prepare
from rlsproof.results import ROOT, env_record, git_sha, results_dir
from rlsproof.run import EXIT_CLEAN, EXIT_CRASH, EXIT_INVALID

HERE = ROOT / "baselines"
VENV = ROOT / ".cache" / "baselines" / "rlsgrid"
BIN = VENV / ("Scripts" if sys.platform == "win32" else "bin")
EXE = BIN / ("rlsgrid.exe" if sys.platform == "win32" else "rlsgrid")
SUPASHIELD = HERE / "node" / "node_modules" / "supashield" / "dist" / "cli.js"
TOOLS = ("splinter", "supashield", "rlsgrid")   # rlsgrid writes, so it goes last


def install() -> None:
    if not EXE.exists():
        subprocess.run(["uv", "venv", "--python", "3.12", str(VENV)], check=True)
        python = BIN / ("python.exe" if sys.platform == "win32" else "python")
        subprocess.run(["uv", "pip", "install", "--python", str(python), "--require-hashes", "-r",
                        str(HERE / "requirements-rlsgrid.txt")], check=True)
    if not SUPASHIELD.exists():
        npm = "npm.cmd" if sys.platform == "win32" else "npm"
        subprocess.run([npm, "ci"], cwd=HERE / "node", check=True)


def scan(dsn: str) -> dict[str, ToolResult]:
    return {"splinter": run_splinter.run(dsn), "supashield": run_supashield.run(dsn, str(SUPASHIELD)),
            "rlsgrid": run_rlsgrid.run(dsn, str(EXE))}


def save(out: Path, name: str, results: dict[str, ToolResult]) -> None:
    (out / "raw").mkdir(parents=True, exist_ok=True)
    (out / "raw" / f"{name}.json").write_text(json.dumps({t: asdict(r) for t, r in results.items()}, indent=2,
                                                         default=str), encoding="utf-8")


def write_csv(path: Path, header: list[str], rows: list[tuple[object, ...]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def tables(runs: dict[str, dict[str, ToolResult]]) -> tuple[dict[str, tuple[list[str], list[tuple[object, ...]]]], str, bool]:
    """The CSV tables (header, rows), the verdict and whether it is blocked. Also used by make verify-results."""
    mapping = json.loads((HERE / "mapping.json").read_text(encoding="utf-8"))
    base = runs["fixed"]
    cells: dict[tuple[str, str, str], str] = {}
    for form in M.forms().values():
        if form.sql is None or form.twin:
            continue
        twin = runs[f"{form.flaw}-twin"]
        for tool in TOOLS:
            cells[form.flaw, form.id, tool] = grid.cell(form.flaw, mapping[form.flaw], base[tool],
                                                        runs[form.id][tool], twin[tool])
    rows: list[tuple[object, ...]] = [(*k, v) for k, v in cells.items()]
    rows += [(f["id"], f["id"], tool, "out-of-reach") for f in M.flaws() if f["layer"] != "db" for tool in TOOLS]
    csvs: dict[str, tuple[list[str], list[tuple[object, ...]]]] = {
        "grid.csv": (["flaw", "form", "tool", "cell"], rows),
        "twins.csv": (["twin", "tool", "check_id", "object"],
                      [(name, *f.key) for name, results in runs.items() if name.endswith("-twin")
                       for tool in TOOLS for f in grid.new_findings(results[tool], base[tool])]),
        "coverage.csv": (["run", "tool", "status", "probed", "skipped"],
                         [(n, t, r.status, r.probed, r.skipped) for n, rs in runs.items() for t, r in rs.items()])}
    misses, blocked = grid.missed(cells)
    total = len({k[0] for k in cells})
    verdict = "BLOCKED: error cells, no kill-point call" if blocked else f"missed {len(misses)} of {total}: {misses}"
    if not blocked:
        unt = grid.untested(cells, mapping)
        verdict += f"\n  tested and missed: {[m for m in misses if m not in unt]}\n  not tested by some tool: {unt}"
    return csvs, verdict, blocked


def report(out: Path, runs: dict[str, dict[str, ToolResult]]) -> int:
    csvs, verdict, blocked = tables(runs)
    for name, (header, rows) in csvs.items():
        write_csv(out / name, header, rows)
    (out / "summary.txt").write_text(verdict + "\n", encoding="utf-8")
    print(f"{verdict}\nwrote {out / 'grid.csv'}")
    return EXIT_INVALID if blocked else EXIT_CLEAN


def installed_versions() -> dict[str, str]:
    """What is actually installed, not what pins.json declares (CLAUDE.md rule 6). Any failure raises."""
    py = BIN / ("python.exe" if sys.platform == "win32" else "python")
    show = subprocess.run(["uv", "pip", "show", "--python", str(py), "rlsgrid"], capture_output=True, text=True,
                          check=True).stdout
    rlsgrid = next(line.split(":", 1)[1].strip() for line in show.splitlines() if line.startswith("Version:"))
    pkg = json.loads((SUPASHIELD.parents[1] / "package.json").read_text(encoding="utf-8"))
    return {"rlsgrid": rlsgrid, "supashield": pkg["version"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixed-only", action="store_true")
    a = ap.parse_args(argv)
    install()
    stack.require_free_ports()
    forms = {} if a.fixed_only else {k: f for k, f in M.forms().items() if f.sql is not None}
    out = results_dir(ROOT, dt.date.today(), git_sha()) / "baselines"
    with tempfile.TemporaryDirectory(prefix="baselines-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp) / stack.PROJECT   # CLI 2.x ignores config.jsonc: the folder name is the project id
        work.mkdir()
        stack.scratch_project(work)
        try:
            stack._cli(work, "start", "-x", stack.EXCLUDE)
            images = stack.images()
            if not images:
                raise RuntimeError(f"no {stack.PROJECT} container: refusing to reset another project")
            dsn = stack.status(work)["DB_URL"]
            check_target(dsn)
            runs: dict[str, dict[str, ToolResult]] = {}
            targets: list[tuple[str, Path | None]] = [("fixed", None), *((k, f.sql) for k, f in forms.items())]
            for name, sql in targets:
                prepare(work, dsn, sql)
                runs[name] = scan(dsn)
                save(out, name, runs[name])
                print(name, {t: (r.status, len(r.findings)) for t, r in runs[name].items()})
            with psycopg.connect(dsn) as conn:
                env = env_record(scalar(conn, "select extversion from pg_extension where extname='vector'"),
                                 scalar(conn, "show server_version"), git_sha())
            env |= {"images": images, "pins": json.loads((HERE / "pins.json").read_text(encoding="utf-8")),
                    "node": subprocess.run(["node", "--version"], capture_output=True, text=True,
                                           check=True).stdout.strip(),
                    "supabase_cli": subprocess.run([stack.CLI, "--version"], capture_output=True, text=True,
                                                   check=True).stdout.strip(),
                    "installed": installed_versions()}
            (out / "env.json").write_text(json.dumps(env, indent=2), encoding="utf-8")
        finally:
            stack._cli(work, "stop", "--project-id", stack.PROJECT, "--no-backup")
    if a.fixed_only:
        print(f"wrote {out}")
        return EXIT_INVALID if any(r.status == "error" for r in runs["fixed"].values()) else EXIT_CLEAN
    return report(out, runs)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - every crash maps to exit 4, traceback printed
        traceback.print_exc()
        sys.exit(EXIT_CRASH)
