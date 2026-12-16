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
    try:
        data = json.loads(stdout)
        breaches, iterations, skipped = data["breaches"], data["iterations"], data["skipped"]
    except (ValueError, KeyError, TypeError):
        return ToolResult("rlsgrid", "error", error=f"exit {code}: {stdout[-500:]}")
    if code not in (0, 1):
        return ToolResult("rlsgrid", "error", error=f"exit {code}")
    findings = [Finding("rlsgrid", f"breach:{b['operation']}:{b['actor_role']}", f"{b['schema']}.{b['table']}",
                        "ERROR", b) for b in breaches]
    status = "inapplicable" if iterations == skipped else "ok"
    return ToolResult("rlsgrid", status, findings, probed=iterations - skipped, skipped=skipped,
                      skip_reasons=list(data.get("skip_reasons", {}).items()))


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
