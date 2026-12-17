"""SARIF 2.1.0 from a run_on report (CLAUDE.md §9, spec §2.1). Built from the report; no probe is re-run.

One result per (finding, path). Invalid probes, unprobed paths and short-of-N cells are tool
notifications, never results. Locations come from a text search of the migrations (D4).
"""
from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

SCHEMA_URI = "https://json.schemastore.org/sarif-2.1.0.json"
INFO_URI = "https://github.com/Berakhah/rls-proof-rag"
_KINDS = {"rpc": "function", "view": "view", "table": "table"}


def locate(path: str, sources: Sequence[Path]) -> tuple[Path, int, bool]:
    """The last `create [or replace] <kind> <obj>` line in filename order (the definition in force).
    shortcut: a regex, not a SQL parser (D4); a definition split over lines falls back to line 1."""
    kind, _, qualified = path.partition(":")
    obj = qualified.rsplit(".", 1)[-1]
    if kind not in _KINDS or not obj:
        return sources[0], 1, False
    pat = re.compile(rf'\bcreate\s+(?:or\s+replace\s+)?{_KINDS[kind]}\s+(?:"?\w+"?\.)?"?{re.escape(obj)}"?(?![\w"])',
                     re.IGNORECASE)
    hit: tuple[Path, int] | None = None
    for f in sources:
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if pat.search(line):
                hit = (f, n)
    return (hit[0], hit[1], True) if hit else (sources[0], 1, False)


def _uri(f: Path, root: Path) -> str:
    try:
        return f.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return f.resolve().as_posix()


def build(report: dict[str, Any], rules: Sequence[tuple[str, str, list[str]]], sources: Sequence[Path],
          root: Path, version: str, code: int) -> dict[str, Any]:
    rule_ids = [r[0] for r in rules]
    results: list[dict[str, Any]] = []
    for f in report["findings"]:
        by_path: dict[str, list[dict[str, Any]]] = {}
        for e in f["evidence"]:
            by_path.setdefault(e["path"], []).append(e)
        for path, evs in by_path.items():
            file, line, found = locate(path, sources)
            text = f"{f['title']}. Path {path}: " + "; ".join(
                f"{e['scenario']} over {e['transport']} returned sections {', '.join(map(str, e['leaked_section_ids']))}"
                for e in evs)
            results.append({
                "ruleId": f["id"], "ruleIndex": rule_ids.index(f["id"]), "level": "error",
                "message": {"text": text},
                "locations": [{"physicalLocation": {"artifactLocation": {"uri": _uri(file, root)},
                                                    "region": {"startLine": line}}}],
                "properties": {"located": found, "path": path},
            })
    bound = report.get("leak_bound") or {}
    unattr = "F-UNATTRIBUTED-LEAK"

    def add_unattributed(path: str, file: Path, line: int, found: bool, text: str) -> None:
        results.append({
            "ruleId": unattr, "ruleIndex": rule_ids.index(unattr), "level": "error",
            "message": {"text": text},
            "locations": [{"physicalLocation": {"artifactLocation": {"uri": _uri(file, root)},
                                                "region": {"startLine": line}}}],
            "properties": {"located": found, "path": path},
        })

    for cell, v in (bound.get("per_cell") or {}).items():
        path, _, transport = cell.rpartition("@")
        if v.get("leak", 0) > 0 and path not in {r["properties"]["path"] for r in results}:
            file, line, found = locate(path, sources)
            add_unattributed(path, file, line, found,
                             f"Path {path} over {transport}: {v['leak']} bound probe(s) leaked; no finding names it")
    if code == 1 and not results:
        add_unattributed("", sources[0], 1, False, "The run exited 1 (a leak) but no finding or bound cell names it")
    notes = [*(f"Found, not probed: {p}" for p in report["discovery"]["unprobed"]),
             *(f"Short of N valid probes: {c}" for c in bound.get("short", []))]
    if report["invalid"]:
        notes.append(f"{report['invalid']} invalid probe(s), unprobed path(s) or short cell(s): "
                     "exit 3 unless a leak was found")
    return {
        "$schema": SCHEMA_URI, "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "rlsproof", "version": version, "informationUri": INFO_URI,
                                "rules": [{"id": i, "shortDescription": {"text": t}, "properties": {"static_checks": s}}
                                          for i, t, s in rules]}},
            "invocations": [{"executionSuccessful": True, "exitCode": code,
                             "toolExecutionNotifications": [{"level": "warning", "message": {"text": n}}
                                                            for n in notes]}],
            "results": results,
        }],
    }


def write(path: Path, doc: dict[str, Any]) -> None:
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
