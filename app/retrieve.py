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


def retrieve(conn: psycopg.Connection, claims: dict[str, Any] | None, question: str, k: int = 4,
             vector: str | None = None) -> list[Source]:
    """`vector` lets the verifier pass the vector its exact top-k check uses; the app leaves it None.
    A refusal propagates for every role: the caller decides what a refusal means (week 7b spec E6)."""
    vec = vector if vector is not None else to_pgvector(embed(question))   # outside the transaction
    role = "authenticated" if claims else "anon"
    with as_caller(conn, claims, role=role) as c:
        rows = c.execute("select id, document_id, title, content from match_sections(%s::vector, %s, %s)",
                         (vec, question, k)).fetchall()
    return [Source(i + 1, *r) for i, r in enumerate(rows)]
