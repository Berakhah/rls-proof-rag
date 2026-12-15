"""The only search path: match_sections, run as the calling user, so RLS decides what comes back."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg

from app.db import as_caller
from app.embed import embed, to_pgvector


@dataclass
class Source:
    n: int
    section_id: int
    document_id: int
    title: str
    content: str


def retrieve(conn: psycopg.Connection, claims: dict[str, Any] | None, question: str, k: int = 4) -> list[Source]:
    vec = to_pgvector(embed(question))   # outside the transaction: no lock held during inference
    role = "authenticated" if claims else "anon"
    try:
        with as_caller(conn, claims, role=role) as c:
            rows = c.execute("select id, document_id, title, content from match_sections(%s::vector, %s, %s)",
                             (vec, question, k)).fetchall()
    except psycopg.errors.InsufficientPrivilege:
        if role != "anon":
            raise   # a signed-in caller without the grant is a bug: surface it, don't answer NOT_FOUND
        return []   # anon has no execute right: no rows, not an error page
    return [Source(i + 1, *r) for i, r in enumerate(rows)]
