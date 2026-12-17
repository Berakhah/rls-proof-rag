"""The schema contract that --migrations needs (CLAUDE.md §6), read from the catalog."""
from __future__ import annotations

from typing import Any

import psycopg

TABLES: dict[str, tuple[str, ...]] = {
    "tenants": ("id", "name"),          # rlsproof.seed inserts (id, name) positionally (plan A2)
    "memberships": ("user_id", "tenant_id", "group_ids"),
    "documents": ("id", "tenant_id", "owner_id", "title", "acl_groups"),
    "document_sections": ("id", "document_id", "tenant_id", "content", "embedding", "fts"),
}
SEARCH = "match_sections(vector, text, integer)"


class ContractError(RuntimeError):
    """The caller's schema does not meet the contract: nothing is seeded into it."""


def check(conn: psycopg.Connection[Any]) -> list[str]:
    """Every missing contract item, by name; empty when the schema meets the contract."""
    cols = {(t, c) for t, c in conn.execute(
        "select table_name, column_name from information_schema.columns where table_schema = 'public'")}
    missing = [f"public.{t}.{c}" for t, cs in TABLES.items() for c in cs if (t, c) not in cols]
    row = conn.execute("select format_type(a.atttypid, a.atttypmod) from pg_attribute a "
                       "where a.attrelid = to_regclass('public.document_sections') "
                       "and a.attname = 'embedding' and not a.attisdropped").fetchone()
    if row is not None and not str(row[0]).endswith("vector(384)"):
        missing.append(f"public.document_sections.embedding as vector(384) (found {row[0]})")
    sigs = {str(s).replace("extensions.", "") for (s,) in conn.execute(
        "select oidvectortypes(p.proargtypes) from pg_proc p join pg_namespace n on n.oid = p.pronamespace "
        "where n.nspname = 'public' and p.proname = 'match_sections'")}
    if "vector, text, integer" not in sigs:
        missing.append(f"function public.{SEARCH}")
    return missing
