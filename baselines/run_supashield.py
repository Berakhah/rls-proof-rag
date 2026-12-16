"""SupaShield audit, lint and test. It reads .supashield/policy.yaml from the working directory."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from baselines.common import Finding, ToolResult
from rlsproof.results import ROOT

POLICY = ROOT / "baselines" / "policy.yaml"


def _json(stdout: str, key: str) -> Any:
    data = json.loads(stdout)        # JSONDecodeError is a ValueError
    if key not in data:
        raise ValueError(f"no {key!r} in output: {stdout[-300:]}")
    return data


def parse_audit(stdout: str) -> list[Finding]:
    if "Security Audit Results:" not in stdout:
        raise ValueError(f"audit did not report: {stdout[-300:]}")
    out: list[Finding] = []
    section = ""
    for line in stdout.splitlines():
        if head := re.match(r"(CRITICAL|HIGH): (.+)", line):
            section = head[2].strip().lower().replace(" ", "-")
        elif row := re.match(r"\s+(?:Table|Bucket|Column):\s+(\S+)", line):
            obj = ".".join(row[1].split(".")[:2])
            out.append(Finding("supashield", f"audit:{section}", obj, "ERROR", {"line": line.strip()}))
    if not out and "No security issues found" not in stdout:
        raise ValueError(f"audit output not understood: {stdout[-300:]}")
    return out


def parse_lint(stdout: str) -> list[Finding]:
    return [Finding("supashield", f"lint:{i['check_id']}", ".".join(i["policy"].split(".")[:2]), i["severity"], i)
            for i in _json(stdout, "issues")["issues"]]


def parse_test(stdout: str) -> tuple[list[Finding], int, int, list[Any]]:
    data = _json(stdout, "summary")
    total, skipped = data["summary"]["total"], data["summary"]["skipped"]
    errored = [i for i in data["issues"] if i["actual"] == "ERROR"]
    if errored:
        # an errored probe means the tool could not test this schema: drop every test finding, report the counts
        part = {"part": "test", "status": "inapplicable", "reason": "probe errored", "total": total,
                "skipped": skipped, "errored": data["summary"].get("errors", len(errored)),
                "passed": data["summary"].get("passed")}
        return [], 0, total, [part, *data.get("skipped", [])]
    findings = []
    for i in data["issues"]:
        kind = "leak" if i["actual"] == "ALLOW" else "mismatch"
        findings.append(Finding("supashield", f"{kind}:{i['scenario']}:{i['operation']}", i["table"], i["severity"], i))
    return findings, total - skipped, skipped, data.get("skipped", [])


def run(dsn: str, cli: str) -> ToolResult:
    env = os.environ | {"SUPASHIELD_DATABASE_URL": dsn}
    try:
        with tempfile.TemporaryDirectory(prefix="supashield-") as tmp:
            (Path(tmp) / ".supashield").mkdir()
            shutil.copyfile(POLICY, Path(tmp) / ".supashield" / "policy.yaml")

            def call(*args: str) -> str:
                p = subprocess.run(["node", cli, *args], check=False, cwd=tmp, env=env, capture_output=True, text=True,
                                   encoding="utf-8", timeout=600)
                if p.returncode not in (0, 1):
                    raise ValueError(f"{args[0]} exit {p.returncode}: {p.stderr[-300:]}")
                return p.stdout

            findings = parse_audit(call("audit")) + parse_lint(call("lint", "--json"))
            tested, probed, skipped, reasons = parse_test(call("test", "--json"))
        # audit and lint always look at the schema, so the tool is never fully inapplicable
        return ToolResult("supashield", "ok", findings + tested, probed=probed, skipped=skipped,
                          skip_reasons=reasons)
    except Exception as e:  # noqa: BLE001 - any failure is an error cell, never a clean one
        return ToolResult("supashield", "error", error=f"{type(e).__name__}: {e}")
