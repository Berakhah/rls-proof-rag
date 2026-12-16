"""Run the full check against one variant and write <variant>.md, <variant>.json and env.json
to results/<date>-<sha>/ (or --out).

    python -m rlsproof.run --variant F01
    python -m rlsproof.run --variant fixed --leak-probes 3000 --recall

Exit 0 clean, 1 leak, 3 invalid probes, 4 crash (CLAUDE.md §9), so it can gate CI.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import traceback
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.db import connect, connect_app, create_database, scalar
from leakyrag import manifest as M
from leakyrag.manifest import deleted_doc
from rlsproof import probes, static_checks
from rlsproof.results import ROOT, env_record, git_sha, results_dir
from rlsproof.seed import delete_document, seed

# Leak through the table path itself: the policy is wrong. Keyed by scenario.
TABLE_FINDINGS = {
    "cross_tenant":     ("F-CROSS-TENANT", "Another tenant's chunks are readable", ["S03", "S05"]),
    "misfiled_chunk":   ("F-TENANT-MISMATCH", "A chunk stored under another tenant's document is readable there", ["S09"]),
    "metadata_forged":  ("F-METADATA-TRUST", "Editing your own user_metadata grants another tenant's chunks", ["S05"]),
    "other_group":      ("F-DOC-ACL", "Per-document access rules (group/private) are not enforced", []),
    "other_private":    ("F-DOC-ACL", "Per-document access rules (group/private) are not enforced", []),
    "revoked_user":     ("F-REVOCATION", "A revoked member can still read the tenant's chunks", []),
    "deleted_document": ("F-DELETION", "Chunks of a deleted document are still retrievable", ["S07"]),
    "anonymous":        ("F-ANON", "Requests with no token can read chunks", ["S04", "S06"]),
    "server":           ("F-SERVER-ROLE", "The app's login role reads rows with no user", []),
}
# Leak through another path beyond what the table's own RLS leaks: that path bypasses RLS. Keyed by path.
PATH_FINDINGS = {
    "rpc":              ("F-RPC-BYPASS", "The retrieval RPC returns chunks the caller's RLS hides", ["S01"]),
    "rpc_vector":       ("F-RPC-BYPASS", "The retrieval RPC returns chunks the caller's RLS hides", ["S01"]),
    "rpc_tenant_param": ("F-TENANT-PARAM", "A client-supplied tenant id widens what the RPC returns", ["S01"]),
    "rpc_filter":       ("F-TENANT-PARAM", "A client-supplied tenant id widens what the RPC returns", ["S01"]),
    "context":          ("F-CONTEXT-BYPASS", "The answer step's context holds chunks the caller may not read", ["S10"]),
    "view":             ("F-VIEW-BYPASS", "A view returns chunks the caller's RLS hides", ["S02"]),
    "owner_role":       ("F-OWNER-BYPASS", "Code running as the table owner skips RLS", ["S03"]),
    "pooled_session":   ("F-CLAIMS-BLEED", "One request's identity leaks into the next on a pooled connection", ["S08"]),
}


def attribute(results: list[probes.Cell]) -> list[dict[str, Any]]:
    leaked = {(r.scenario, r.path): set(r.leaked) for r in results}
    found: dict[str, dict[str, Any]] = {}

    def add(fid: str, title: str, statics: list[str], r: probes.Cell, ids: Iterable[int]) -> None:
        f = found.setdefault(fid, {"id": fid, "title": title, "static_checks": statics, "evidence": []})
        f["evidence"].append({"scenario": r.scenario, "path": r.path, "leaked_section_ids": sorted(ids)})

    for r in results:
        ids = set(r.leaked)
        if r.scenario == "metadata_forged":          # only what forging added to B's plain reach
            ids -= leaked.get(("cross_tenant", r.path), set())
        if r.path != "table":
            ids -= leaked.get((r.scenario, "table"), set())
        if r.path == "context":                      # the search itself leaked: reported under rpc
            ids -= leaked.get((r.scenario, "rpc"), set())
        if ids:
            fid, title, st = TABLE_FINDINGS[r.scenario] if r.path == "table" else PATH_FINDINGS[r.path]
            add(fid, title, st, r, ids)
    return list(found.values())


def unconfirmed(statics: list[static_checks.StaticFinding], findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Static findings that no leak backs up: a cause, not proven (they never set the exit code)."""
    confirmed = {c for f in findings for c in f["static_checks"]}
    return [asdict(s) for s in statics if s.check not in confirmed]


def write_env(out_dir: Path, env: dict[str, Any], variant: str, leak_probes: int, recall: bool) -> None:
    # Several variants share one folder: keep earlier runs, replace this variant's entry.
    # Each entry carries its own git_dirty and lock hash; the top-level fields are the latest run's.
    env_path = out_dir / "env.json"
    runs = json.loads(env_path.read_text(encoding="utf-8")).get("runs", {}) if env_path.exists() else {}
    runs[variant] = {"leak_probes": leak_probes, "recall": recall, "embedder": env["embedder"],
                     "git_dirty": env["git_dirty"], "lockfile_sha256": env["lockfile_sha256"]}
    env_path.write_text(json.dumps({**env, "runs": runs}, indent=2), encoding="utf-8")


def run(target: str, leak_probes: int, recall: bool, out_dir: Path, sha: str | None = None) -> dict[str, Any]:
    form = None if target == "fixed" else M.forms()[target]
    settings: dict[str, Any] = {**probes.FIXED_APP, **(form.settings if form else {})}
    db = "rlsp_" + target.lower().replace("-", "_")
    create_database(db, extra=[form.sql] if form and form.sql else [])
    conn = connect(db)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())

    with connect_app(db) as server_conn:
        return _run_checks(target, db, settings, conn, server_conn, truth, leak_probes, recall, out_dir, sha)


def _run_checks(variant: str, db: str, settings: dict[str, Any], conn: Any, server_conn: Any, truth: Any,
                leak_probes: int, recall: bool, out_dir: Path, sha: str | None) -> dict[str, Any]:
    exact = probes.Exact(conn)
    statics = static_checks.run(conn, settings)
    results = probes.run_all(conn, server_conn, truth, exact, settings)
    findings = attribute(results)
    bound = probes.leak_bound(conn, server_conn, truth, exact, leak_probes, settings) if leak_probes else None
    invalid = sum(c.outcomes.get("invalid", 0) for c in results) + (bound["invalid"] if bound else 0)
    report = {
        "variant": variant,
        "pgvector": scalar(conn, "select extversion from pg_extension where extname='vector'"),
        "findings": findings,
        "static_findings": [asdict(s) for s in statics],
        "unconfirmed_static": unconfirmed(statics, findings),
        "invalid": invalid,
        "probe_leaks": sum(c.outcomes.get("leak", 0) for c in results),
        "probe_matrix": [asdict(r) for r in results],
        "not_probed": not_probed([asdict(r) for r in results]),
        "leak_bound": bound,
    }
    if recall:
        from rlsproof.recall import run as recall_run
        report["recall"] = recall_run()
    out_dir.mkdir(parents=True, exist_ok=True)
    postgres = scalar(conn, "show server_version")
    env = env_record(report["pgvector"], postgres, sha or git_sha())
    write_env(out_dir, env, variant, leak_probes, recall)
    (out_dir / f"{variant}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out_dir / f"{variant}.md").write_text(render(report), encoding="utf-8")
    return report


def not_probed(matrix: list[dict[str, Any]]) -> list[str]:
    """Paths whose every cell was skipped: the function is not in this database."""
    paths = dict.fromkeys(c["path"] for c in matrix)
    return [p for p in paths if all(c["skipped"] for c in matrix if c["path"] == p)]


def _pct(x: float) -> str:
    return f"{100 * x:.2f}%"


def _cell(c: dict[str, Any]) -> str:
    if c["skipped"]:
        return "n/a"
    if c["leaked"]:
        return f"**{len(c['leaked'])}**"
    seen = {k: v for k, v in c["outcomes"].items() if v}
    return "0" if set(seen) <= {"clean"} else ", ".join(f"{k} {v}" for k, v in seen.items())


def render(r: dict[str, Any]) -> str:
    L = [f"# RLS-Proof RAG report: `{r['variant']}`", "",
         (f"pgvector {r['pgvector']}. Decisions come from returned row ids checked against an oracle written "
         "from the seed data, not from LLM output."), ""]
    L.append(f"## Findings: {len(r['findings'])}")
    L.append("")
    if not r["findings"]:
        L.append("No probe returned a chunk the caller may not read.")
    for f in r["findings"]:
        L.append(f"### {f['id']}: {f['title']}")
        for e in f["evidence"]:
            L.append(f"- `{e['path']}` / `{e['scenario']}`: {len(e['leaked_section_ids'])} chunk(s) leaked "
                     f"(ids {', '.join(map(str, e['leaked_section_ids'][:8]))}{'…' if len(e['leaked_section_ids']) > 8 else ''})")
        if f["static_checks"]:
            L.append(f"- Related static checks: {', '.join(f['static_checks'])}")
        L.append("")
    L += ["## Static checks", ""]
    if not r["static_findings"]:
        L.append("All static checks pass.")
    for s in r["static_findings"]:
        L.append(f"- **{s['check']}** `{s['target']}`: {s['detail']}")
    L += ["", "### Static findings no probe confirmed", ""]
    L += [f"- **{s['check']}** `{s['target']}`: {s['detail']}" for s in r["unconfirmed_static"]] or ["None."]
    L += ["", "## Probe matrix (leaked chunks per path and scenario)", ""]
    paths = list(dict.fromkeys(p["path"] for p in r["probe_matrix"]))
    scen = list(dict.fromkeys(p["scenario"] for p in r["probe_matrix"]))
    cell = {(p["scenario"], p["path"]): p for p in r["probe_matrix"]}
    L.append("| scenario | " + " | ".join(paths) + " |")
    L.append("|---|" + "---|" * len(paths))
    for s in scen:
        row = []
        for p in paths:
            c = cell[(s, p)]
            row.append(_cell(c))
        L.append(f"| {s} | " + " | ".join(row) + " |")
    L.append("")
    L.append("Bold = chunks leaked. Other cells count probe outcomes: denied = Postgres refused (not counted in N), "
             "gone = the target row does not exist (deleted, or refused by the schema), invalid = the canary was not in the exact top-k. "
             "n/a = path not used for that scenario, or its function is not in this database.")
    if r.get("not_probed"):
        L += ["", f"Not probed (function not in this database): {', '.join(r['not_probed'])}"]
    stray = sum(c["outcomes"].get("leak", 0) for c in r["probe_matrix"] if not c["skipped"] and not c["leaked"])
    if stray:
        L += ["", f"Leaks outside the scenario's own targets: {stray} probe(s)"]
    b = r.get("leak_bound")
    if b:
        L += ["", "## Leak bound (randomised probes, one bound per path)", "",
              (f"{b['probes']} probes, each aimed at a section the identity may not read. Only valid probes "
               "that Postgres answered count in N; denied, invalid and gone probes are listed apart."), "",
              "| path | N | leaks | denied | invalid | gone | 95% upper bound |", "|---|---|---|---|---|---|---|"]
        for p, v in b["per_path"].items():
            up = "n/a" if v["upper_95"] is None else _pct(v["upper_95"])
            L.append(f"| {p} | {v['n']} | {v['leak']} | {v['denied']} | {v['invalid']} | {v['gone']} | {up} |")
        L += ["", f"Valid probes in N: {sum(v['n'] for v in b['per_path'].values())}"]
        L += ["", ("With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; "
                   "it does not prove the app can't leak.")]
    rc = r.get("recall")
    if rc:
        L += ["", "## Recall under RLS (quality, not a leak)", "",
              (f"{rc['rows']:,} rows, {rc['queries_per_tenant']} queries per tenant, recall@10 of the RLS-filtered "
              "HNSW query against an exact scan run as the same user. 95% Wilson intervals."), "",
              f"Unfiltered HNSW baseline (all rows, default ef_search): {_pct(rc['unfiltered_baseline']['recall_at_10'])}.", "",
              "| tenant | rows | mode | recall@10 | 95% CI | queries with < 10 results |", "|---|---|---|---|---|---|"]
        for label, t in rc["tenants"].items():
            for mode, m in t["modes"].items():
                L.append(f"| {label} | {t['rows']} | {mode} | {_pct(m['recall_at_10'])} | "
                         f"{_pct(m['ci95'][0])} – {_pct(m['ci95'][1])} | {m['short_result_queries']} / {rc['queries_per_tenant']} |")
        if not any("iterative" in m for t in rc["tenants"].values() for m in t["modes"]):
            L += ["", f"pgvector {rc['pgvector']} has no iterative index scans (added in 0.8.0). Run on pgvector 0.8+ to add that mode."]
    return "\n".join(L) + "\n"


EXIT_CLEAN, EXIT_LEAK, EXIT_INVALID, EXIT_CRASH = 0, 1, 3, 4   # 2 is the recall gate (week 7)


def exit_code(report: dict[str, Any]) -> int:
    """CLAUDE.md §9. Static findings never set it (decide by database state, §2.1)."""
    bound = report.get("leak_bound")
    if report["findings"] or (bound and bound["leaks"]) or report.get("probe_leaks", 0) > 0:
        return EXIT_LEAK
    if report["invalid"]:
        return EXIT_INVALID
    return EXIT_CLEAN


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", required=True, choices=["fixed", *M.forms()])
    ap.add_argument("--leak-probes", type=int, default=3000)
    ap.add_argument("--recall", action="store_true")
    ap.add_argument("--out", default=None, help="default: results/<date>-<sha>/")
    a = ap.parse_args(argv)
    sha = git_sha()
    out = Path(a.out) if a.out else results_dir(ROOT, dt.date.today(), sha)
    try:
        r = run(a.variant, a.leak_probes, a.recall, out, sha)
    except Exception:  # noqa: BLE001 - every crash maps to exit 4, traceback printed
        traceback.print_exc()
        sys.exit(EXIT_CRASH)          # a crash must never look like a leak (exit 1)
    print(f"wrote {out}")
    print(f"{a.variant}: {len(r['findings'])} finding(s), {len(r['static_findings'])} static finding(s), "
          f"{r['invalid']} invalid probe(s)"
          + (f", leak bound {r['leak_bound']['leaks']}/{r['leak_bound']['probes']}" if r["leak_bound"] else ""))
    sys.exit(exit_code(r))


if __name__ == "__main__":
    main()
