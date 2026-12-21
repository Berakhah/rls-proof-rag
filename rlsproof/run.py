"""Run the full check against one variant and write <variant>.md, <variant>.json and env.json
to results/<date>-<sha>/ (or --out).

    python -m rlsproof.run --variant F01
    python -m rlsproof.run --variant fixed --probes-per-path 300 --recall
    python -m rlsproof.run --migrations supabase/migrations

Exit 0 clean, 1 leak, 3 invalid probes, 4 crash (CLAUDE.md §9), so it can gate CI.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sys
import traceback
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import psycopg

from app.db import connect, connect_app, create_database, scalar
from leakyrag import manifest as M
from leakyrag.manifest import deleted_doc
from rlsproof import contract, probes, replay, sarif, static_checks
from rlsproof import discover as D
from rlsproof.results import ROOT, env_record, git_sha, results_dir
from rlsproof.seed import delete_document, seed
from rlsproof.transports import SqlTransport, Transport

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
# Leak through another path beyond what the table's own RLS leaks: that path bypasses RLS.
SYNTHETIC_FINDINGS = {
    "context":        ("F-CONTEXT-BYPASS", "The answer step's context holds chunks the caller may not read", ["S10"]),
    "owner_role":     ("F-OWNER-BYPASS", "Code running as the table owner skips RLS", ["S03"]),
    "pooled_session": ("F-CLAIMS-BLEED", "One request's identity leaks into the next on a pooled connection", ["S08"]),
}
RPC_BYPASS = ("F-RPC-BYPASS", "The retrieval RPC returns chunks the caller's RLS hides", ["S01"])
TENANT_PARAM = ("F-TENANT-PARAM", "A client-supplied tenant id widens what the RPC returns", ["S01"])
VIEW_BYPASS = ("F-VIEW-BYPASS", "A view returns chunks the caller's RLS hides", ["S02"])
EDGE_FINDING: tuple[str, str, list[str]] = ("F-EDGE-SERVICE-KEY", "The Edge Function returns chunks the caller may not read", [])
UNATTRIBUTED: tuple[str, str, list[str]] = ("F-UNATTRIBUTED-LEAK",
                "A probe leaked chunks the report could not attribute to a finding; see the report", [])
RULES: list[tuple[str, str, list[str]]] = list({f[0]: f for f in (
    *TABLE_FINDINGS.values(), *SYNTHETIC_FINDINGS.values(), RPC_BYPASS, TENANT_PARAM, VIEW_BYPASS,
    EDGE_FINDING, UNATTRIBUTED)}.values())
TABLE = "table:public.document_sections"
APP_SEARCH = "rpc:public.match_sections"
MIGRATIONS = ROOT / "supabase" / "migrations"
OVERLAY = ROOT / "db" / "01_verifier_owner.sql"


def build_from_migrations(db: str, migrations: Path) -> None:
    """Shim, then the caller's migrations, then the contract check, then the owner overlay (spec §1)."""
    if not any(migrations.glob("*.sql")):
        raise RuntimeError(f"no .sql files in {migrations}")
    create_database(db, verifier_owner=False, migrations=migrations)
    with connect(db) as c:
        missing = contract.check(c)
        if missing:
            raise contract.ContractError(
                "the schema does not meet the CLAUDE.md §6 contract; missing: " + "; ".join(missing))
        try:
            c.execute(OVERLAY.read_text(encoding="utf-8"))
        except psycopg.Error as e:
            raise RuntimeError(f"verifier overlay {OVERLAY.name}: {e}") from e


def finding_for(path: D.Path, scenario: str) -> tuple[str, str, list[str]]:
    if path.kind == "table":
        return TABLE_FINDINGS[scenario]
    if path.kind == "view":
        return VIEW_BYPASS
    if path.kind in SYNTHETIC_FINDINGS:
        return SYNTHETIC_FINDINGS[path.kind]
    if path.kind == "edge":
        return EDGE_FINDING
    tenant_arg = any(D._role(a) in ("tenant", "filter") for a in path.args)
    return TENANT_PARAM if tenant_arg else RPC_BYPASS


def attribute(results: list[probes.Cell], paths: dict[str, D.Path]) -> list[dict[str, Any]]:
    leaked = {(r.scenario, r.path, r.transport): set(r.leaked) for r in results}
    found: dict[str, dict[str, Any]] = {}
    for r in results:
        ids = set(r.leaked)
        if r.scenario == "metadata_forged":          # only what forging added to B's plain reach
            ids -= leaked.get(("cross_tenant", r.path, r.transport), set())
        if r.path != TABLE:
            ids -= leaked.get((r.scenario, TABLE, r.transport), set())
        if r.path == "context":                      # the search itself leaked: reported under rpc
            ids -= leaked.get((r.scenario, APP_SEARCH, r.transport), set())
        if ids:
            fid, title, st = finding_for(paths[r.path], r.scenario)
            f = found.setdefault(fid, {"id": fid, "title": title, "static_checks": st, "evidence": []})
            f["evidence"].append({"scenario": r.scenario, "path": r.path, "transport": r.transport,
                                  "leaked_section_ids": sorted(ids)})
    return list(found.values())


def unconfirmed(statics: list[static_checks.StaticFinding], findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Static findings that no leak backs up: a cause, not proven (they never set the exit code)."""
    confirmed = {c for f in findings for c in f["static_checks"]}
    return [asdict(s) for s in statics if s.check not in confirmed]


def write_env(out_dir: Path, env: dict[str, Any], variant: str, probes_per_path: int, recall: bool) -> None:
    # Several variants share one folder: keep earlier runs, replace this variant's entry.
    # Each entry carries its own git_dirty and lock hash; the top-level fields are the latest run's.
    env_path = out_dir / "env.json"
    runs = json.loads(env_path.read_text(encoding="utf-8")).get("runs", {}) if env_path.exists() else {}
    runs[variant] = {"probes_per_path": probes_per_path, "recall": recall, "embedder": env["embedder"],
                     "git_dirty": env["git_dirty"], "lockfile_sha256": env["lockfile_sha256"]}
    env_path.write_text(json.dumps({**env, "runs": runs}, indent=2), encoding="utf-8")


def _require_retrieval_paths(conn: Any) -> None:
    """A schema that hides its search RPC or chunk table from the API roles would exit 0 unprobed."""
    d = D.discover(conn)
    found = {p.name for p in d.paths}
    problems = []
    for name in (APP_SEARCH, TABLE):
        if name not in found:
            bare = name.split(":")[1]
            where = next((w for w, xs in (("not_exposed", d.not_exposed), ("ignored", d.ignored),
                                          ("unprobed", d.unprobed)) if bare in xs), "not found")
            problems.append(f"{name} ({where})")
    if problems:
        raise contract.ContractError("retrieval path(s) not probed, so a clean run would prove nothing: "
                                     + "; ".join(problems))


def _clear_reports(out_dir: Path, variant: str) -> None:
    """No stale report from an earlier run in a shared --out, whatever crashes later."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for ext in ("sarif", "json", "md"):
        (out_dir / f"{variant}.{ext}").unlink(missing_ok=True)
    stale = out_dir / "replay" / variant
    if stale.exists():
        shutil.rmtree(stale)     # a failed delete must raise, not leave stale files beside a fresh report


def run(target: str, probes_per_path: int, recall: bool, out_dir: Path, sha: str | None = None,
        migrations: Path | None = None) -> dict[str, Any]:
    _clear_reports(out_dir, target)
    form = None if target in ("fixed", "migrations") else M.forms()[target]
    settings: dict[str, Any] = {**probes.FIXED_APP, **(form.settings if form else {})}
    db = "rlsp_" + target.lower().replace("-", "_")
    if migrations is not None:
        build_from_migrations(db, migrations)
    else:
        create_database(db, extra=[form.sql] if form and form.sql else [])
    conn = connect(db)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())
    if migrations is not None:
        _require_retrieval_paths(conn)
    sources = (sorted(migrations.glob("*.sql")) if migrations is not None
               else [*sorted(MIGRATIONS.glob("*.sql")), *([form.sql] if form and form.sql else [])])
    with connect_app(db) as server_conn:
        return run_on(target, conn, server_conn, truth, settings, [SqlTransport("sql", conn, server_conn)],
                      probes_per_path, recall, out_dir, sha, sources=sources)


def run_on(variant: str, conn: Any, server_conn: Any, truth: Any, settings: dict[str, Any],
           transports: list[Transport], probes_per_path: int, recall: bool, out_dir: Path,
           sha: str | None, *, sources: Sequence[Path] = ()) -> dict[str, Any]:
    sha = sha or git_sha()
    _clear_reports(out_dir, variant)
    exact = probes.Exact(conn)
    statics = static_checks.run(conn, settings)
    d = D.discover(conn)
    paths = d.paths + list(D.SYNTHETIC.values()) + [D.EDGE]
    results = probes.run_all(truth, exact, settings, paths, transports)
    findings = attribute(results, {p.name: p for p in paths})
    bound = probes.leak_bound(truth, exact, probes_per_path, settings, paths, transports) if probes_per_path else None
    invalid = (sum(c.outcomes.get("invalid", 0) for c in results) + len(d.unprobed)
               + (bound["invalid"] + len(bound["short"]) if bound else 0))
    report = {
        "variant": variant,
        "pgvector": scalar(conn, "select extversion from pg_extension where extname='vector'"),
        "findings": findings,
        "static_findings": [asdict(s) for s in statics],
        "unconfirmed_static": unconfirmed(statics, findings),
        "invalid": invalid,
        "probe_leaks": sum(c.outcomes.get("leak", 0) for c in results),
        "probe_matrix": [asdict(r) for r in results],
        "discovery": {"schemas": d.schemas, "paths": [p.name for p in d.paths], "ignored": d.ignored,
                      "unprobed": d.unprobed, "not_exposed": d.not_exposed},
        "leak_bound": bound,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    if recall:
        from rlsproof.recall import run as recall_run
        report["recall"] = recall_run(out_dir)
    postgres = scalar(conn, "show server_version")
    env = env_record(report["pgvector"], postgres, sha)
    if recall:
        env["recall"] = report["recall"]["meta"]
    write_env(out_dir, env, variant, probes_per_path, recall)
    files = replay.emit(out_dir / "replay" / variant, report, truth, {p.name: p for p in paths}, conn, finding_for)
    report["files"] = {"sarif": f"{variant}.sarif",
                       "replay": [f"replay/{variant}/{n}" for n in files["replay"]],
                       "no_replay": files["no_replay"]}
    srcs = list(sources) or sorted(MIGRATIONS.glob("*.sql"))
    root = Path(os.environ.get("GITHUB_WORKSPACE") or ROOT)
    (out_dir / f"{variant}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out_dir / f"{variant}.md").write_text(render(report), encoding="utf-8")
    sarif.write(out_dir / f"{variant}.sarif", sarif.build(report, RULES, srcs, root, sha, exit_code(report)))  # last
    return report


def _pct(x: float) -> str:
    return f"{100 * x:.2f}%"


def bound_columns(v: dict[str, Any]) -> dict[str, str]:
    """The leak table's columns after path and transport. Also used by make verify-results."""
    return {"state": v["state"], "sent": "0 sent" if v["sent"] == 0 else str(v["sent"]), "N": str(v["n"]),
            "clean": str(v["clean"]), "leaks": str(v["leak"]), "denied": str(v["denied"]),
            "invalid": str(v["invalid"]), "gone": str(v["gone"]),
            "95% upper bound": "n/a" if v["upper_95"] is None else _pct(v["upper_95"])}


def _cell(c: dict[str, Any]) -> str:
    if c["skipped"]:
        return "n/a"
    if c["leaked"]:
        return f"**{len(c['leaked'])}**"
    seen = {k: v for k, v in c["outcomes"].items() if v}
    counts = ", ".join(f"{k} {v}" for k, v in seen.items())
    if c.get("sent") == 0:                   # say why nothing reached Postgres (CLAUDE.md §2.3)
        return f"0 sent ({counts})" if counts else "0 sent"
    return "0" if set(seen) <= {"clean"} else counts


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
    dis = r["discovery"]
    for title, key in ((f"Discovered paths (schemas: {', '.join(dis.get('schemas', []))})", "paths"),
                       ("Ignored (not chunk-shaped)", "ignored"), ("Found, not probed (exit 3)", "unprobed"),
                       ("Not exposed, or not a chunk table", "not_exposed")):
        L += ["", f"## {title}", ""]
        L += [f"- `{x}`" for x in dis[key]] or ["None."]
    L += ["", "## Probe matrix (leaked chunks per path and scenario)", ""]
    one = all(p.get("transport", "sql") == "sql" for p in r["probe_matrix"])

    def col(p: dict[str, Any]) -> str:
        return str(p["path"]) if one else f"{p['path']}@{p['transport']}"

    paths = list(dict.fromkeys(col(p) for p in r["probe_matrix"]))
    scen = list(dict.fromkeys(p["scenario"] for p in r["probe_matrix"]))
    cell = {(p["scenario"], col(p)): p for p in r["probe_matrix"]}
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
    stray = sum(c["outcomes"].get("leak", 0) for c in r["probe_matrix"] if not c["skipped"] and not c["leaked"])
    if stray:
        L += ["", f"Leaks outside the scenario's own targets: {stray} probe(s)"]
    b = r.get("leak_bound")
    if b:
        L += ["", f"## Leak bound (N = {b['probes_per_path']} valid probes per path and transport)", "",
              (f"{b['probes']} probes sent, each aimed at a section the identity may not read. Only valid probes "
               "that Postgres answered count in N; denied, invalid and gone probes are listed apart."), "",
              "| path | transport | state | sent | N | clean | leaks | denied | invalid | gone | 95% upper bound |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for key, v in b["per_cell"].items():
            p, t = key.rsplit("@", 1)
            L.append(f"| {p} | {t} | " + " | ".join(bound_columns(v).values()) + " |")
        L += ["", f"Valid probes in N: {sum(v['n'] for v in b['per_cell'].values())}"]
        if b["short"]:
            L += ["", f"Short of N (exit 3): {', '.join(b['short'])}"]
        L += ["", ("With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; "
                   "it does not prove the app can't leak.")]
    rc = r.get("recall")
    if rc:
        m = rc["meta"]
        L += ["", "## Recall under RLS (quality, not a leak)", "",
              (f"{m['rows']:,} rows, {m['queries_per_tenant']} queries per tenant, embedder {m['embedder']}, "
               f"pgvector {rc['pgvector']}. recall@10 of each setting against an exact scan run as the same user: "
               "mean with a bootstrap 95% CI; full recall (the whole true top 10 returned) and short results "
               f"with Wilson 95% CIs; latency over {m['timed_passes']} timed passes after one warm-up. "
               "Raw rows: recall.jsonl. Table: recall.csv."), "",
              ("| tenant | rows | setting | mean recall@10 (95% CI) | full recall (95% CI) | short (95% CI) "
               "| p50 ms | p95 ms | partial index used | gated |"),
              "|---|---|---|---|---|---|---|---|---|---|"]
        for c in rc["cells"]:
            L.append(f"| {c['tenant']} | {c['rows']} | {c['setting']} "
                     f"| {_pct(c['mean_recall'])} ({_pct(c['mean_lo'])} – {_pct(c['mean_hi'])}) "
                     f"| {_pct(c['full_rate'])} ({_pct(c['full_lo'])} – {_pct(c['full_hi'])}) "
                     f"| {_pct(c['short_rate'])} ({_pct(c['short_lo'])} – {_pct(c['short_hi'])}) "
                     f"| {c['p50_ms']:.2f} | {c['p95_ms']:.2f} | {c['index_used'] or '—'} | {c['gated']} |")
        gf = rc["gate_failures"]
        L += ["", "Recall gate (setting shipped, lower Wilson bound for full recall at least 90%): "
              + ("pass." if not gf else f"FAIL for {', '.join(gf)} (exit 2).")]
        L += ["", "Policy cost, EXPLAIN (ANALYZE, BUFFERS) of the first query, shipped search (full plans in explain/):", "",
              "| tenant | execution ms | shared hit | shared read | rows removed by filter |", "|---|---|---|---|---|"]
        for label, e in rc["explain"].items():
            L.append(f"| {label} | {e['execution_ms']:.2f} | {e['shared_hit']} | {e['shared_read']} | {e['rows_removed_by_filter']} |")
        L += ["", "Short results from match_sections_for_tenant (filters by tenant after fusion):", "",
              "| tenant | short / queries | rate (95% CI) |", "|---|---|---|"]
        for label, s in rc["for_tenant_short"].items():
            L.append(f"| {label} | {s['short']} / {s['queries']} | {_pct(s['rate'])} ({_pct(s['lo'])} – {_pct(s['hi'])}) |")
    files = r.get("files")
    if files:
        L += ["", "## Files", "", f"- SARIF 2.1.0: [{files['sarif']}]({files['sarif']})"]
        L += ([f"- pgTAP replay: [{f}]({f})" for f in files["replay"]]
              or ["- pgTAP replay: none (no failing table, view or RPC cell over sql)"])
        L += ["", "### No pgTAP replay (needs pooler / app / HTTP)", ""]
        L += [f"- {x}" for x in files["no_replay"]] or ["None."]
    return "\n".join(L) + "\n"


EXIT_CLEAN, EXIT_LEAK, EXIT_RECALL, EXIT_INVALID, EXIT_CRASH = 0, 1, 2, 3, 4


def exit_code(report: dict[str, Any]) -> int:
    """CLAUDE.md §9: leak 1 > invalid 3 > recall 2 > clean 0 (crash 4 is raised in main). Static findings never set it."""
    bound = report.get("leak_bound")
    if report["findings"] or (bound and bound["leaks"]) or report.get("probe_leaks", 0) > 0:
        return EXIT_LEAK
    if report["invalid"]:
        return EXIT_INVALID
    if (report.get("recall") or {}).get("gate_failures"):
        return EXIT_RECALL
    return EXIT_CLEAN


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--variant", choices=["fixed", *M.forms()])
    g.add_argument("--migrations", type=Path, help="the caller's migrations folder (CLAUDE.md §6 contract)")
    ap.add_argument("--probes-per-path", type=int, default=300)
    ap.add_argument("--recall", action="store_true")
    ap.add_argument("--out", default=None, help="default: results/<date>-<sha>/")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:       # usage errors exit 2 in argparse; 2 means the recall gate here
        sys.exit(EXIT_CRASH if e.code else EXIT_CLEAN)
    sha = git_sha()
    out = Path(a.out) if a.out else results_dir(ROOT, dt.date.today(), sha)
    name = a.variant or "migrations"
    try:
        r = run(name, a.probes_per_path, a.recall, out, sha, migrations=a.migrations)
    except Exception:  # noqa: BLE001 - every crash maps to exit 4, traceback printed
        traceback.print_exc()
        sys.exit(EXIT_CRASH)          # a crash must never look like a leak (exit 1)
    print(f"wrote {out}")
    print(f"{name}: {len(r['findings'])} finding(s), {len(r['static_findings'])} static finding(s), "
          f"{r['invalid']} invalid probe(s)"
          + (f", leak bound {r['leak_bound']['leaks']}/{r['leak_bound']['probes']}" if r["leak_bound"] else ""))
    sys.exit(exit_code(r))


if __name__ == "__main__":
    main()
