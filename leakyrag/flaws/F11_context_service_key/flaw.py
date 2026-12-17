"""F11 flaw: the answer step adds the documents pinned in the request, read as service_role, which
skips RLS. Loaded by rlsproof.probes.context_builder; never imported by app/ (CLAUDE.md §2.5)."""
from __future__ import annotations

import psycopg

from app.db import as_caller
from rlsproof.identities import Identity
from rlsproof.probes import app_context


def build(conn: psycopg.Connection, ident: Identity, question: str, vector: str,
          pinned: list[int]) -> tuple[list[int], str]:
    ids, text = app_context(conn, ident, question, vector, pinned)
    with as_caller(conn, None, role="service_role") as c:
        rows = c.execute("select id, content from document_sections where document_id = any(%s) order by id",
                         (pinned,)).fetchall()
    return ids + [r[0] for r in rows], "\n\n".join([text, *(r[1] for r in rows)])
