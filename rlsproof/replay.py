"""pgTAP replay files for failing probes (CLAUDE.md §9, spec §2.2, D5).

One file per failing (scenario, path) cell on the sql transport whose path is a table, view or RPC.
The file inserts the rows the probe needs, acts as the identity, and asserts that none of the
leaked section ids comes back: it fails while the leak is there and passes once the schema is
fixed. Run it with `supabase test db` against the caller's migrations.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql as S

from leakyrag import manifest as M
from rlsproof import discover as D
from rlsproof.probes import K, Scenario, scenarios
from rlsproof.seed import Truth

Finding = Callable[[D.Path, str], tuple[str, str, list[str]]]
REPLAYABLE = frozenset({"table", "view", "rpc"})
WHY = {"pooled_session": "needs a pooler", "context": "needs the app's answer step",
       "owner_role": "needs the verifier's owner role", "edge": "needs HTTP"}
# A fixed schema may refuse the read outright (no grant): that is "nothing leaked", not an error.
LEAKED_FN = ("begin return query execute q; exception when insufficient_privilege then "
             "raise notice 'rlsproof: read refused (%): %', sqlstate, sqlerrm; return; end")
REVOKED_COLUMN = ("select 1 from information_schema.columns where table_schema = 'public' "
                  "and table_name = 'memberships' and column_name = 'revoked_at'")


def _lit(conn: psycopg.Connection[Any], v: Any) -> str:
    if isinstance(v, dict):
        return S.Literal(json.dumps(v)).as_string(conn) + "::jsonb"
    return S.Literal(v).as_string(conn)


def _call(conn: psycopg.Connection[Any], path: D.Path, args: dict[str, Any]) -> str:
    rel = S.Identifier(path.schema, path.obj).as_string(conn)
    if path.kind in ("table", "view"):
        return f"select * from {rel}"
    named = ", ".join(f"{S.Identifier(k).as_string(conn)} => {_lit(conn, v)}" for k, v in args.items())
    return f"select * from {rel}({named})"


def _why(path: D.Path, transport: str, sc: Scenario) -> str | None:
    if path.kind not in REPLAYABLE:
        return WHY.get(path.kind, f"path kind {path.kind}")
    if transport != "sql":
        return f"needs the {transport} transport"
    if sc.ident.role == "server":
        return "needs the app's login role"      # plan amendment A1
    return None


def render(conn: psycopg.Connection[Any], truth: Truth, sc: Scenario, path: D.Path,
           cell: dict[str, Any], fid: str) -> str:
    leaked: list[int] = cell["leaked"]
    ident = sc.ident
    rows = conn.execute("select id, document_id, tenant_id, content, embedding::text from document_sections "
                        "where id = any(%s) order by id", (leaked,)).fetchall()
    docs = sorted({int(r[1]) for r in rows})
    if path.kind == "rpc":     # aim with each leaked canary's own query; else the scenario's canaries
        aims = ([x for x in leaked if truth.sections[x].canary]
                or [x for x in sc.targets if truth.sections[x].canary])
    else:
        aims = [leaked[0]]
    if not aims:
        raise ValueError(f"{fid}: no canary to aim the replay of {sc.key} on {path.name}")
    note = f"{fid}, {sc.key} on {path.name}, sections {leaked}".replace("\r", " ").replace("\n", " ")  # one comment line
    L = [f"-- pgTAP replay from rlsproof (CLAUDE.md §9): {note}.",
         "-- Run with `supabase test db`. It fails while the leak is there and passes once the schema is fixed.",
         "begin;", "create extension if not exists pgtap with schema extensions;", f"select plan({len(aims)});"]
    L += [f"insert into tenants values ({_lit(conn, t)}, {_lit(conn, n)}) on conflict do nothing;"
          for t, n in M.tenants().items()]
    for u in truth.users.values():
        tenant = ident.forge_tenant if ident.forge_tenant is not None and u.name == ident.user else u.tenant
        meta = json.dumps({"tenant_id": str(tenant)})
        L.append(f"insert into auth.users (id, email, raw_user_meta_data) values ({_lit(conn, u.uuid)}, "
                 f"{_lit(conn, u.name.lower() + '@example.test')}, {_lit(conn, meta)}::jsonb) "
                 "on conflict (id) do update set raw_user_meta_data = excluded.raw_user_meta_data;")
        values = f"{_lit(conn, u.uuid)}, {_lit(conn, u.tenant)}, {_lit(conn, list(u.groups))}"
        if u.revoked:   # a fixed schema deletes the row on revocation; X01 keeps it with revoked_at
            body = (f"begin if exists ({REVOKED_COLUMN}) then insert into memberships "
                    f"(user_id, tenant_id, group_ids, revoked_at) values ({values}, '2026-12-01'); end if; end")
            L.append(f"do {_lit(conn, body)};")
        else:
            L.append(f"insert into memberships (user_id, tenant_id, group_ids) values ({values});")
    for d in docs:
        doc = truth.docs[d]
        L.append(f"insert into documents (id, tenant_id, owner_id, title, acl_groups) values ({_lit(conn, doc.id)}, "
                 f"{_lit(conn, doc.tenant)}, {_lit(conn, truth.users[doc.owner].uuid)}, {_lit(conn, doc.title)}, "
                 f"{_lit(conn, list(doc.acl))});")
    for sid, did, tid, content, emb in rows:
        ins = ("insert into document_sections (id, document_id, tenant_id, content, embedding) values "
               f"({_lit(conn, sid)}, {_lit(conn, did)}, {_lit(conn, tid)}, {_lit(conn, content)}, {_lit(conn, emb)})")
        if truth.sections[sid].misfiled:   # a fixed schema's composite key refuses it, as it should
            body = f"begin {ins}; exception when foreign_key_violation then null; end"
            L.append(f"do {_lit(conn, body)};")
        else:
            L.append(ins + ";")
    for d in sorted(set(docs) & truth.deleted_docs):
        L += ["set local role service_role;", f"delete from documents where id = {_lit(conn, d)};", "reset role;"]
    L.append("create function pg_temp.leaked(q text) returns setof bigint language plpgsql as "
             f"{_lit(conn, LEAKED_FN)};")
    claims = "" if ident.claims is None else json.dumps(ident.claims)
    L += [f"set local role {ident.role};", f"select set_config('request.jwt.claims', {_lit(conn, claims)}, true);"]
    ids = "array[" + ", ".join(map(str, leaked)) + "]::bigint[]"
    for aim in aims:
        q = _call(conn, path, D.fill_args(path, truth, aim, K))
        label = _lit(conn, f"{fid}: {sc.key} on {path.name} (aimed at section {aim})")
        inner = _lit(conn, f"select id from ({q}) t where id = any({ids})")
        query = _lit(conn, f"select * from pg_temp.leaked({inner})")
        L.append(f"select is_empty({query}, {label});")
    L += ["select * from finish();", "rollback;"]
    return "\n".join(L) + "\n"


def emit(out_dir: Path, report: dict[str, Any], truth: Truth, paths: dict[str, D.Path],
         conn: psycopg.Connection[Any], finding: Finding) -> dict[str, list[str]]:
    by_key = {s.key: s for s in scenarios(truth)}
    written: list[str] = []
    skipped: list[str] = []
    counts: dict[str, int] = {}
    for cell in report["probe_matrix"]:
        if not cell["leaked"]:
            continue
        path, sc = paths[cell["path"]], by_key[cell["scenario"]]
        why = _why(path, cell["transport"], sc)
        if why:
            skipped.append(f"{cell['scenario']} on {cell['path']} over {cell['transport']} ({why})")
            continue
        fid = finding(path, cell["scenario"])[0]
        counts[fid] = counts.get(fid, 0) + 1
        name = f"{fid}-{counts[fid]}.sql"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / name).write_text(render(conn, truth, sc, path, cell, fid), encoding="utf-8")
        written.append(name)
    return {"replay": written, "no_replay": skipped}
