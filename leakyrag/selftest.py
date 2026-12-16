"""Every flaw form must produce exactly the findings and static checks the manifest lists, and
every twin must be clean.

    python -m leakyrag.selftest                     # make leakyrag-selftest: matrix only, reports in a temp dir
    python -m leakyrag.selftest --probes-per-path 300  # make bench: plus the leak bound, reports in results/
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any

from leakyrag import manifest as M
from rlsproof.results import ROOT, git_sha, results_dir
from rlsproof.run import EXIT_CLEAN, EXIT_CRASH, EXIT_LEAK, exit_code, run


def own_path_errors(form: M.Form, report: dict[str, Any]) -> list[str]:
    """A form whose own path was never really probed proves nothing, however clean it looks."""
    covered = {c.get("transport", "sql") for c in report["probe_matrix"]}
    if not covered & set(form.transports):
        return [f"no cell on any of its transports {list(form.transports)} for its own path {form.path}"]
    errors = []
    for t in [t for t in form.transports if t in covered]:
        cells = [c["outcomes"] for c in report["probe_matrix"]
                 if c["path"] == form.path and c.get("transport", "sql") == t and not c["skipped"]]
        leaks = sum(c["leak"] for c in cells)
        if leaks + sum(c["clean"] for c in cells) == 0:
            errors.append(f"no valid probe on its own path {form.path} on {t}")
        elif not form.twin and leaks == 0:
            errors.append(f"no leak on its own path {form.path} on {t}")
    return errors


def check(form: M.Form, report: dict[str, Any]) -> list[str]:
    errors = []
    found = {f["id"] for f in report["findings"]}
    static = {s["check"] for s in report["static_findings"]}
    if found != form.findings:
        errors.append(f"findings {sorted(found)}, manifest says {sorted(form.findings)}")
    if static != form.static:
        errors.append(f"static {sorted(static)}, manifest says {sorted(form.static)}")
    if report["invalid"]:
        errors.append(f"{report['invalid']} invalid probe(s)")
    bound = report.get("leak_bound")
    if bound is not None and not form.twin and bound["leaks"] == 0:
        errors.append("leak bound found no leak")
    want = EXIT_CLEAN if form.twin else EXIT_LEAK
    if exit_code(report) != want:
        errors.append(f"exit {exit_code(report)}, expected {want}")
    errors += own_path_errors(form, report)
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--probes-per-path", type=int, default=0, help="0 = matrix only")
    ap.add_argument("--out", default=None, help="default: results/<date>-<sha>/ with --probes-per-path, else a temp dir")
    ap.add_argument("--only", nargs="*", default=None, help="form ids, e.g. F01 F01-twin")
    a = ap.parse_args(argv)
    if a.out:
        out = Path(a.out)
    elif a.probes_per_path:
        out = results_dir(ROOT, dt.date.today(), git_sha())
    else:
        out = Path(tempfile.mkdtemp(prefix="leakyrag-"))
    known = M.forms()
    if a.only and (bad := set(a.only) - set(known)):
        ap.error(f"unknown form id(s): {sorted(bad)}")
    forms = {k: v for k, v in known.items() if a.only is None or k in a.only}
    if not forms:
        print("selftest: no forms to check")
        return 1
    failed = 0
    lines: list[str] = []
    for fid, form in forms.items():
        errors = check(form, run(fid, a.probes_per_path, False, out))
        failed += bool(errors)
        lines.append(f"{'FAIL' if errors else 'ok  '} {fid}" + "".join(f"\n       {e}" for e in errors))
    lines += [f"note {f['id']} not run here: it needs the Supabase stack (make leakyrag-stack)" for f in M.stack_flaws()]
    shown = out.relative_to(ROOT).as_posix() if out.is_relative_to(ROOT) else out
    lines.append(f"selftest: {len(forms) - failed}/{len(forms)} forms as the manifest says; reports in {shown}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "selftest.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")   # the record README cites
    print("\n".join(lines))
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - every crash maps to exit 4, traceback printed
        traceback.print_exc()
        sys.exit(EXIT_CRASH)
