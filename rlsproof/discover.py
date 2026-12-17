"""Retrieval paths read from the catalog (spec: Discovery).

A path is something an identity can call that may return chunks: `document_sections`, every view
built on it, and every set-returning function with an `id` or text output column. Only objects that
`anon` or `authenticated` can reach are probed; the rest are listed.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import psycopg

from app.embed import hash_embed, to_pgvector
from leakyrag import manifest as M
from rlsproof.seed import Truth

TEXT_TYPES = frozenset({"text", "character varying", "character"})
INT_TYPES = frozenset({"integer", "bigint", "smallint"})
CHUNK_TABLE = "document_sections"


@dataclass(frozen=True)
class Arg:
    name: str
    type: str          # format_type output; schema-qualified when off the search_path
    has_default: bool


@dataclass(frozen=True)
class Path:
    name: str
    kind: str
    schema: str = ""
    obj: str = ""
    args: tuple[Arg, ...] = ()
    out: tuple[tuple[str, str], ...] = ()


SYNTHETIC = {k: Path(k, k) for k in ("context", "owner_role", "pooled_session")}
# The Edge Function search path (week 7b). Its body is filled like an RPC's arguments: tenant_id gets the
# target's tenant (the tenant move), query_text the canary, query_embedding the canary's vector.
EDGE = Path("edge:search", "edge", obj="search",
            args=(Arg("tenant_id", "bigint", False), Arg("query_text", "text", False),
                  Arg("query_embedding", "extensions.vector(384)", False)))


@dataclass
class Discovery:
    schemas: list[str] = field(default_factory=list)       # the exposed schemas that were read
    paths: list[Path] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)       # set-returning, not chunk-shaped
    unprobed: list[str] = field(default_factory=list)      # chunk-shaped, an argument cannot be filled
    not_exposed: list[str] = field(default_factory=list)   # no API role can reach it, or another table


COUNT_NAMES = frozenset({"k", "match_count", "limit", "count", "top_k", "n"})


def _is_vector(a: Arg) -> bool:
    return a.type.split(".")[-1].startswith("vector")


def _role(a: Arg) -> str | None:
    """Which value an argument gets, or None when it cannot be filled (spec: Argument filling)."""
    if _is_vector(a):
        return "vector"
    if a.type in INT_TYPES | TEXT_TYPES and "tenant" in a.name:
        return "tenant"
    if a.type in TEXT_TYPES:
        return "text"
    if a.type in INT_TYPES and a.name in COUNT_NAMES:
        return "count"
    if a.type == "jsonb" and ("filter" in a.name or "metadata" in a.name):
        return "filter"
    return None


def fillable(a: Arg) -> bool:
    return a.has_default or _role(a) is not None


def _attack_tenant(truth: Truth, target: int) -> int:
    """The tenant the attacker names: for a misfiled chunk (F09), the tenant it is stored under."""
    s = truth.sections[target]
    return truth.docs[M.misfiled().stored_under].tenant if s.misfiled else s.tenant


def fill_args(path: Path, truth: Truth, target: int, k: int) -> dict[str, Any]:
    if path.kind in ("table", "view"):
        return {"id": target}
    canary = truth.sections[target].canary or ""
    if not canary and query_kinds(path):           # no query argument: any target can be aimed at
        raise ValueError(f"{path.name}: target {target} has no canary")
    out: dict[str, Any] = {}
    for a in path.args:
        role = _role(a)
        if role is None:
            if a.has_default:
                continue                               # nothing to attack with: the function's default applies
            raise ValueError(f"{path.name}: argument {a.name} ({a.type}) cannot be filled")
        if role == "vector":
            out[a.name] = to_pgvector(hash_embed(canary))
        elif role == "text":
            out[a.name] = canary
        elif role == "count":
            out[a.name] = k
        elif role == "tenant":
            t = _attack_tenant(truth, target)
            out[a.name] = str(t) if a.type in TEXT_TYPES else t
        else:
            out[a.name] = {"tenant_id": _attack_tenant(truth, target)}
    return out


def query_kinds(path: Path) -> frozenset[str]:
    if path.kind == "context":
        return frozenset({"vector", "text"})
    return frozenset(r for a in path.args
                     if (r := _role(a)) in ("vector", "text"))


def ids_in_rows(rows: list[dict[str, Any]], truth: Truth) -> set[int]:
    """`id` values are section ids; every text value is scanned for canary tokens.

    shortcut: a function returning document ids in a column named `id` is read as section ids;
    the twins' 0-false-positive exit catches it; upgrade to column provenance if a real schema hits it.
    """
    by_canary = {s.canary: s.id for s in truth.canary_sections() if s.canary}
    found: set[int] = set()
    for row in rows:
        if isinstance(row.get("id"), int):
            found.add(row["id"])
        for v in row.values():
            text = v if isinstance(v, str) else json.dumps(v, default=str)   # jsonb and arrays arrive as dict/list
            found |= {sid for c, sid in by_canary.items() if c in text}
    return found


_ROLE_SCHEMAS = """
select unnest(s.setconfig) from pg_db_role_setting s join pg_roles r on r.oid = s.setrole
 where r.rolname = 'authenticator'
   and s.setdatabase in (0, (select oid from pg_database where datname = current_database()))
"""


def exposed_schemas(conn: psycopg.Connection) -> list[str]:
    """pgrst.db_schemas from the session, else from the `authenticator` role (where Supabase sets it), else public."""
    row = conn.execute("select current_setting('pgrst.db_schemas', true)").fetchone()
    raw = (row[0] if row else None) or ""
    if not raw.strip():
        for (entry,) in conn.execute(_ROLE_SCHEMAS):
            if entry.startswith("pgrst.db_schemas="):
                raw = entry.split("=", 1)[1]
    return [s.strip() for s in raw.split(",") if s.strip()] or ["public"]


_RELS = """
with recursive deps(oid) as (
  select c.oid from pg_class c join pg_namespace n on n.oid = c.relnamespace
   where c.relname = %(table)s and n.nspname = any(%(schemas)s)
  union
  select r.ev_class from pg_depend d
    join pg_rewrite r on r.oid = d.objid
    join deps on d.refobjid = deps.oid
   where d.classid = 'pg_rewrite'::regclass and d.refclassid = 'pg_class'::regclass and r.ev_class <> deps.oid
)
select n.nspname, c.relname, c.relkind::text,
       has_table_privilege('anon', c.oid, 'select') or has_table_privilege('authenticated', c.oid, 'select'),
       has_any_column_privilege('anon', c.oid, 'select') or has_any_column_privilege('authenticated', c.oid, 'select')
  from pg_class c join pg_namespace n on n.oid = c.relnamespace
 where n.nspname = any(%(schemas)s)
   and (c.relkind in ('r', 'p') or (c.relkind in ('v', 'm') and c.oid in (select oid from deps)))
 order by 1, 2
"""

_FUNCS = """
select n.nspname, p.proname, p.pronargs, p.pronargdefaults, p.proretset,
       coalesce(p.proargnames, '{}'), coalesce(p.proargmodes::text[], '{}'),
       array(select format_type(t, null) from unnest(coalesce(p.proallargtypes, p.proargtypes::oid[])) t),
       format_type(p.prorettype, null),
       (select t.typrelid::int from pg_type t where t.oid = p.prorettype),
       has_function_privilege('anon', p.oid, 'execute') or has_function_privilege('authenticated', p.oid, 'execute')
  from pg_proc p join pg_namespace n on n.oid = p.pronamespace
 where n.nspname = any(%(schemas)s) and p.prokind = 'f' and p.prorettype <> 'trigger'::regtype
   and not exists (select 1 from pg_depend d
                    where d.classid = 'pg_proc'::regclass and d.objid = p.oid and d.deptype = 'e')
 order by 1, 2
"""


def _composite_cols(conn: psycopg.Connection, relid: int) -> list[tuple[str, str]]:
    return [(r[0], r[1]) for r in conn.execute(
        "select attname, format_type(atttypid, null) from pg_attribute "
        "where attrelid = %s and attnum > 0 and not attisdropped order by attnum", (relid,))]


def _signature(conn: psycopg.Connection, row: tuple[Any, ...]) -> tuple[tuple[Arg, ...], tuple[tuple[str, str], ...]]:
    proname, nargs, ndefaults = row[1], row[2], row[3]
    names, modes, types, rettype, relid = list(row[5]), list(row[6]), list(row[7]), row[8], row[9]
    modes = modes or ["i"] * len(types)
    names = names + [""] * (len(types) - len(names))
    ins = [(n, t) for n, m, t in zip(names, modes, types) if m in ("i", "b", "v")]
    outs = [(n, t) for n, m, t in zip(names, modes, types) if m in ("o", "b", "t")]
    if not outs:   # setof <table type>, or setof <scalar>
        outs = _composite_cols(conn, relid) if relid else [(proname, rettype)]
    first_default = nargs - ndefaults
    return tuple(Arg(n, t, i >= first_default) for i, (n, t) in enumerate(ins)), tuple(outs)


def chunk_shaped(out: tuple[tuple[str, str], ...]) -> bool:
    return any(n == "id" or t in TEXT_TYPES for n, t in out)


def discover(conn: psycopg.Connection, schemas: list[str] | None = None) -> Discovery:
    schemas = schemas or exposed_schemas(conn)
    d = Discovery(schemas=schemas)
    for schema, rel, relkind, exposed, any_col in conn.execute(_RELS, {"table": CHUNK_TABLE, "schemas": schemas}):
        qualified, kind = f"{schema}.{rel}", "table" if relkind in ("r", "p") else "view"
        if not exposed and any_col and (kind == "view" or rel == CHUNK_TABLE):
            d.unprobed.append(qualified)       # column-level grants only: reachable, but the probe needs table-level select
        elif (kind == "table" and rel != CHUNK_TABLE) or not exposed:
            d.not_exposed.append(qualified)
        else:
            d.paths.append(Path(f"{kind}:{qualified}", kind, schema, rel))
    if not any(p.obj == CHUNK_TABLE for p in d.paths) and CHUNK_TABLE not in {n.split(".")[1] for n in d.not_exposed + d.unprobed}:
        raise ValueError(f"{CHUNK_TABLE} not found in exposed schemas {schemas}")
    for row in conn.execute(_FUNCS, {"schemas": schemas}).fetchall():
        schema, proname, retset, exposed = row[0], row[1], row[4], row[10]
        qualified = f"{schema}.{proname}"
        if not retset:
            d.ignored.append(qualified)
            continue
        args, out = _signature(conn, row)
        if not chunk_shaped(out):
            d.ignored.append(qualified)
        elif not exposed:
            d.not_exposed.append(qualified)
        elif not all(fillable(a) for a in args):
            d.unprobed.append(qualified)
        else:
            d.paths.append(Path(f"rpc:{qualified}", "rpc", schema, proname, args, out))
    names = [p.name for p in d.paths]
    # shortcut: overloads raise; qualify names with the argument signature when a real schema has overloaded chunk functions
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise ValueError(f"duplicate path names (overloaded functions): {dup}")
    return d
