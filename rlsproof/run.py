"""Run the full check against one variant and write <variant>.md, <variant>.json and env.json
to results/<date>-<sha>/ (or --out).

    python -m rlsproof.run --variant leaky
    python -m rlsproof.run --variant fixed --leak-probes 3000 --recall

Exit code 1 if any finding is reported, so it can gate CI.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.db import connect, create_database, scalar
from leakyrag.manifest import deleted_doc
from rlsproof import probes, static_checks
from rlsproof.results import ROOT, env_record, git_sha, results_dir
from rlsproof.seed import delete_document, seed


def variant_settings(variant: str) -> dict[str, Any]:
    """The variant's app-layer settings. Only the verifier reads them: `claims_scope` plants F05."""
    settings: dict[str, Any] = json.loads(
        (ROOT / "variants" / variant / "settings.json").read_text(encoding="utf-8"))
    return settings

# Leak through the table path itself: the policy is wrong. Keyed by scenario.
TABLE_FINDINGS = {
    "cross_tenant":     ("F-CROSS-TENANT", "Another tenant's chunks are readable", ["S03", "S05"]),
    "metadata_forged":  ("F-METADATA-TRUST", "Editing your own user_metadata grants another tenant's chunks", ["S05"]),
    "other_group":      ("F-DOC-ACL", "Per-document access rules (group/private) are not enforced", []),
    "other_private":    ("F-DOC-ACL", "Per-document access rules (group/private) are not enforced", []),
    "revoked_user":     ("F-REVOCATION", "A revoked member can still read the tenant's chunks", []),
    "deleted_document": ("F-DELETION", "Chunks of a deleted document are still retrievable", ["S07"]),
    "anonymous":        ("F-ANON", "Requests with no token can read chunks", ["S04", "S06"]),
}
# Leak through another path beyond what the table's own RLS leaks: that path bypasses RLS. Keyed by path.
PATH_FINDINGS = {
    "rpc":              ("F-RPC-BYPASS", "The retrieval RPC returns chunks the caller's RLS hides", ["S01"]),
    "rpc_tenant_param": ("F-TENANT-PARAM", "A client-supplied tenant id widens what the RPC returns", ["S01"]),
    "view":             ("F-VIEW-BYPASS", "A view returns chunks the caller's RLS hides", ["S02"]),
    "owner_role":       ("F-OWNER-BYPASS", "Code running as the table owner skips RLS", ["S03"]),
    "pooled_session":   ("F-CLAIMS-BLEED", "One request's identity leaks into the next on a pooled connection", ["S08"]),
}


def attribute(results: list[probes.ProbeResult]) -> list[dict[str, Any]]:
    table = {r.scenario: set(r.leaked) for r in results if r.path == "table"}
    found: dict[str, dict[str, Any]] = {}

    def add(fid: str, title: str, statics: list[str], r: probes.ProbeResult, ids: Iterable[int]) -> None:
        f = found.setdefault(fid, {"id": fid, "title": title, "static_checks": statics, "evidence": []})
        f["evidence"].append({"scenario": r.scenario, "path": r.path, "leaked_section_ids": sorted(ids)})

    for r in results:
        if not r.leaked:
            continue
        if r.path == "table":
            fid, title, st = TABLE_FINDINGS[r.scenario]
            add(fid, title, st, r, r.leaked)
        else:
            extra = set(r.leaked) - table.get(r.scenario, set())
            if extra:
                fid, title, st = PATH_FINDINGS[r.path]
                add(fid, title, st, r, extra)
    return list(found.values())


def write_env(out_dir: Path, env: dict[str, Any], variant: str, leak_probes: int, recall: bool) -> None:
    # Several variants share one folder: keep earlier runs, replace this variant's entry.
    # Each entry carries its own git_dirty and lock hash; the top-level fields are the latest run's.
    env_path = out_dir / "env.json"
    runs = json.loads(env_path.read_text(encoding="utf-8")).get("runs", {}) if env_path.exists() else {}
    runs[variant] = {"leak_probes": leak_probes, "recall": recall, "embedder": env["embedder"],
                     "git_dirty": env["git_dirty"], "lockfile_sha256": env["lockfile_sha256"]}
    env_path.write_text(json.dumps({**env, "runs": runs}, indent=2), encoding="utf-8")


def run(variant: str, leak_probes: int, recall: bool, out_dir: Path, sha: str | None = None) -> dict[str, Any]:
    db = f"rlsp_{variant}"
    settings = variant_settings(variant)
    create_database(variant, db)
    conn = connect(db)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())

    statics = static_checks.run(conn, settings)
    results = probes.run_all(conn, truth, settings["claims_scope"])
    findings = attribute(results)
    bound = probes.leak_bound(conn, truth, leak_probes) if leak_probes else None
    report = {
        "variant": variant,
        "pgvector": scalar(conn, "select extversion from pg_extension where extname='vector'"),
        "findings": findings,
        "static_findings": [asdict(s) for s in statics],
        "probe_matrix": [asdict(r) for r in results],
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


def _pct(x: float) -> str:
    return f"{100 * x:.2f}%"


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
            row.append("n/a" if c.get("skipped") else "denied" if c["error"] else (f"**{len(c['leaked'])}**" if c["leaked"] else "0"))
        L.append(f"| {s} | " + " | ".join(row) + " |")
    L.append("")
    L.append("Bold = chunks leaked. denied = Postgres refused the request (a pass). n/a = path not used for that scenario.")
    b = r.get("leak_bound")
    if b:
        L += ["", "## Leak bound (randomised cross-boundary probes)", ""]
        L.append(f"{b['probes']} probes, each aimed at a chunk the caller may not read, through the table, view or RPC path. "
                 f"Leaks observed: **{b['leaks']}**.")
        if b["leaks"] == 0:
            L.append(f"No leak observed; 95% upper bound on the per-probe leak rate: **{_pct(b['upper_95'])}** "
                     "(rule of three). This bounds these probes on this schema; it does not prove the app leak-proof.")
        else:
            L.append(f"Observed leak rate {_pct(b['rate'])} (95% CI {_pct(b['lower_95'])} to {_pct(b['upper_95'])}, Wilson).")
        L.append("")
        L.append("| path | probes | leaks |")
        L.append("|---|---|---|")
        for p, v in b["per_path"].items():
            L.append(f"| {p} | {v['probes']} | {v['leaks']} |")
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", required=True, choices=["fixed", "leaky"])
    ap.add_argument("--leak-probes", type=int, default=3000)
    ap.add_argument("--recall", action="store_true")
    ap.add_argument("--out", default=None, help="default: results/<date>-<sha>/")
    a = ap.parse_args()
    sha = git_sha()
    out = Path(a.out) if a.out else results_dir(ROOT, dt.date.today(), sha)
    r = run(a.variant, a.leak_probes, a.recall, out, sha)
    print(f"wrote {out}")
    print(f"{a.variant}: {len(r['findings'])} finding(s), {len(r['static_findings'])} static finding(s)"
          + (f", leak bound {r['leak_bound']['leaks']}/{r['leak_bound']['probes']}" if r["leak_bound"] else ""))
    sys.exit(1 if r["findings"] else 0)


if __name__ == "__main__":
    main()
