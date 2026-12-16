"""Static checks: read the Postgres catalog (after migrations are replayed) and the app's
request-scoping setting. They point at the cause; the executed probes prove the effect.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg

RAG_TABLES = ("tenants", "memberships", "documents", "document_sections")
VECTOR_TABLES = ("documents", "document_sections")


@dataclass
class StaticFinding:
    check: str
    target: str
    detail: str


def run(conn: psycopg.Connection, settings: dict[str, Any]) -> list[StaticFinding]:
    out: list[StaticFinding] = []
    q = conn.execute

    # S01 SECURITY DEFINER functions that touch RAG tables.
    for name, src in q("""select p.proname, p.prosrc from pg_proc p join pg_namespace n on n.oid = p.pronamespace
                          where n.nspname = 'public' and p.prosecdef""").fetchall():
        if any(t in src for t in VECTOR_TABLES):
            out.append(StaticFinding("S01", f"function {name}",
                                     "SECURITY DEFINER and reads RAG tables: runs as its owner, so callers' RLS may not apply."))

    # S02 views over RAG tables without security_invoker.
    for name, opts in q("""select c.relname, coalesce(c.reloptions, '{}') from pg_class c
                           join pg_namespace n on n.oid = c.relnamespace
                           where n.nspname = 'public' and c.relkind = 'v'""").fetchall():
        deps = {r[0] for r in q("""select distinct t.relname from pg_depend d join pg_rewrite r on r.oid = d.objid
                                   join pg_class v on v.oid = r.ev_class join pg_class t on t.oid = d.refobjid
                                   where v.relname = %s and t.relkind = 'r'""", (name,)).fetchall()}
        if deps & set(RAG_TABLES) and "security_invoker=true" not in opts and "security_invoker=on" not in opts:
            out.append(StaticFinding("S02", f"view {name}",
                                     f"Reads {', '.join(sorted(deps & set(RAG_TABLES)))} without security_invoker=true."))

    # S03 RLS not enabled or not forced.
    for name, rls, force in q("""select c.relname, c.relrowsecurity, c.relforcerowsecurity from pg_class c
                                 join pg_namespace n on n.oid = c.relnamespace
                                 where n.nspname = 'public' and c.relkind = 'r' and c.relname = any(%s)""",
                              (list(RAG_TABLES),)).fetchall():
        if not rls:
            out.append(StaticFinding("S03", f"table {name}", "Row level security is not enabled."))
        elif not force:
            out.append(StaticFinding("S03", f"table {name}", "RLS not forced: the table owner bypasses every policy."))

    # S04/S05 risky policy expressions.
    for tbl, pol, roles, qual in q("""select tablename, policyname, roles::text[], coalesce(qual, '')
                                     from pg_policies where schemaname = 'public'""").fetchall():
        if tbl in VECTOR_TABLES and qual.strip() == "true":
            out.append(StaticFinding("S04", f"policy {tbl}.{pol}", f"USING (true) for {', '.join(roles)}."))
        if "user_metadata" in qual or "raw_user_meta_data" in qual:
            out.append(StaticFinding("S05", f"policy {tbl}.{pol}",
                                     "Decides access from user_metadata, which users can edit themselves."))

    # S06 anon can read RAG tables at all.
    for (tbl,) in q("""select table_name from information_schema.role_table_grants
                       where grantee = 'anon' and privilege_type = 'SELECT' and table_schema = 'public'""").fetchall():
        if tbl in RAG_TABLES or tbl == "section_catalog":
            out.append(StaticFinding("S06", f"table {tbl}", "anon has SELECT."))

    # S07 chunk table must cascade from its document; S09 the key must also match the tenant.
    fks = q("""select c.confdeltype, exists (select 1 from pg_attribute a where a.attrelid = c.conrelid
                                             and a.attnum = any(c.conkey) and a.attname = 'tenant_id')
               from pg_constraint c where c.contype = 'f'
               and c.conrelid = 'public.document_sections'::regclass
               and c.confrelid = 'public.documents'::regclass""").fetchall()
    if not fks:
        out.append(StaticFinding("S07", "table document_sections", "No foreign key to documents: deleting a document leaves orphan chunks."))
    else:
        if not any(f[0] == "c" for f in fks):
            out.append(StaticFinding("S07", "table document_sections", "Foreign key to documents is not ON DELETE CASCADE."))
        if not any(f[1] for f in fks):
            out.append(StaticFinding("S09", "table document_sections",
                                     "Foreign key to documents leaves out tenant_id: a chunk can point at another tenant's document."))

    # S08 app-layer: claims must be transaction-scoped on pooled connections.
    if settings.get("claims_scope") != "local":
        out.append(StaticFinding("S08", "app request helper",
                                 "JWT claims are set per session, not per transaction (set_config(..., false))."))
    # S10 app-layer: the answer step must not read documents with the service key.
    if settings.get("pinned_documents") == "service_role":
        out.append(StaticFinding("S10", "app context builder", "Pinned documents are read as service_role, which skips RLS."))
    return out
