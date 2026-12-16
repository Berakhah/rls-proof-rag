"""Findings + mapping -> one cell per (flaw, form, tool), and the miss count. No I/O."""
from __future__ import annotations

from fnmatch import fnmatchcase
from typing import Any

from baselines.common import Finding, ToolResult


def new_findings(run: ToolResult, base: ToolResult) -> list[Finding]:
    seen = {f.key for f in base.findings}
    return [f for f in run.findings if f.key not in seen]


def cell(flaw: str, mapping: dict[str, Any], base: ToolResult, flawed: ToolResult, twin: ToolResult) -> str:
    if any(r.status == "error" for r in (base, flawed, twin)):
        return "error"
    if any(r.status == "inapplicable" for r in (base, flawed, twin)):
        return "inapplicable"
    on_twin = {f.key for f in twin.findings}
    on_objects = [f for f in new_findings(flawed, base) if f.object in mapping["objects"]]
    if any(f.key not in on_twin and any(fnmatchcase(f.check_id, p) for p in mapping.get(f.tool, []))
           for f in on_objects):
        return "caught"
    return "wrong-reason" if on_objects else "none"


def missed(cells: dict[tuple[str, str, str], str]) -> tuple[list[str], bool]:
    """A flaw is caught only if every one of its forms is caught by some tool."""
    forms: dict[str, dict[str, bool]] = {}
    for (flaw, form, _tool), value in cells.items():
        by_form = forms.setdefault(flaw, {})
        by_form[form] = by_form.get(form, False) or value == "caught"
    out = sorted(flaw for flaw, by_form in forms.items() if not all(by_form.values()))
    return out, "error" in cells.values()
