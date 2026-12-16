"""Findings + mapping -> one cell per (flaw, form, tool), and the miss count. No I/O."""
from __future__ import annotations

from fnmatch import fnmatchcase
from typing import Any

from baselines.common import Finding, ToolResult


def new_findings(run: ToolResult, base: ToolResult) -> list[Finding]:
    seen = {f.key for f in base.findings}
    return [f for f in run.findings if f.key not in seen]


def _test_part_missing(*runs: ToolResult) -> bool:
    return any(isinstance(s, dict) and s.get("part") == "test" and s.get("status") == "inapplicable"
               for r in runs for s in r.skip_reasons)


def cell(flaw: str, mapping: dict[str, Any], base: ToolResult, flawed: ToolResult, twin: ToolResult) -> str:
    if any(r.status == "error" for r in (base, flawed, twin)):
        return "error"
    if any(r.status == "inapplicable" for r in (base, flawed, twin)):
        return "inapplicable"
    on_twin = {f.key for f in twin.findings}
    # behavioural supashield findings are comparable only if the test part ran on all three runs; else dropped
    no_test = _test_part_missing(base, flawed, twin)
    on_objects = [f for f in new_findings(flawed, base) if f.object in mapping["objects"]
                  and not (no_test and f.tool == "supashield" and f.check_id.startswith(("leak:", "mismatch:")))]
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


def untested(cells: dict[tuple[str, str, str], str], mapping: dict[str, Any]) -> list[str]:
    """Missed flaws where an uncaught form has an inapplicable cell for a tool that has checks mapped for it."""
    out = []
    for flaw in missed(cells)[0]:
        by_form: dict[str, list[tuple[str, str]]] = {}
        for (f, form, tool), value in cells.items():
            if f == flaw:
                by_form.setdefault(form, []).append((tool, value))
        if any(all(v != "caught" for _, v in cs) and any(v == "inapplicable" and mapping[flaw].get(t)
                                                          for t, v in cs) for cs in by_form.values()):
            out.append(flaw)
    return out
