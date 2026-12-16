"""rlsgrid check. It writes synthetic rows and removes them, so it runs last on each database."""
from __future__ import annotations

import json
import os
import subprocess

from baselines.common import Finding, ToolResult
from rlsproof.results import ROOT

CONFIG = ROOT / "baselines" / "rlsgrid.toml"


def parse(code: int, stdout: str) -> ToolResult:
    # exit 1 means a breach, but a Python traceback also exits 1: only the JSON decides
    def err(why: str) -> ToolResult:
        return ToolResult("rlsgrid", "error", error=f"{why} (exit {code}): {stdout[-500:]}")

    try:
        data = json.loads(stdout)
        breaches, iterations, skipped = data["breaches"], data["iterations"], data["skipped"]
        findings = [Finding("rlsgrid", f"breach:{b['operation']}:{b['actor_role']}", f"{b['schema']}.{b['table']}",
                            "ERROR", b) for b in breaches]
        skip_reasons = list(data.get("skip_reasons", {}).items())
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        return err(f"unreadable output ({type(e).__name__})")
    if code not in (0, 1):
        return err("unexpected exit code")
    if not findings and (code == 1 or data.get("ok") is False):
        return err("reported failure but no breaches")
    if any(type(n) is not int for n in (iterations, skipped)):
        return err("non-integer counts")
    if iterations < skipped:
        return err("skipped exceeds iterations")
    status = "inapplicable" if iterations == skipped else "ok"
    return ToolResult("rlsgrid", status, findings, probed=iterations - skipped, skipped=skipped,
                      skip_reasons=skip_reasons)


def run(dsn: str, exe: str) -> ToolResult:
    env = os.environ | {"DATABASE_URL": dsn, "PYTHONIOENCODING": "utf-8"}
    try:
        p = subprocess.run([exe, "check", "--config", str(CONFIG), "--json"], check=False, env=env, capture_output=True,
                           text=True, encoding="utf-8", timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        return ToolResult("rlsgrid", "error", error=f"{type(e).__name__}: {e}")
    result = parse(p.returncode, p.stdout)
    if result.status == "error":
        result.error += f"\n{p.stderr[-500:]}"
    return result
