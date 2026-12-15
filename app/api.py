"""HTTP API over the ingested sample corpus.

    python -m app.api --reset      # rebuild the database from app/sample_corpus, then serve
    python -m app.api              # serve what is there
    curl -s localhost:8000/ask -H 'X-Demo-User: bob' -H 'content-type: application/json' \
         -d '{"question": "What time do the dock doors open?"}'

DEMO ONLY: X-Demo-User picks the caller, and the server listens on 127.0.0.1 only. A real
deployment verifies a Supabase JWT and builds the claims from it.
"""
from __future__ import annotations

import argparse
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from app.answer import ask
from app.corpus import USERS, claims
from app.db import connect, connect_app, create_database
from app.ingest import add_people, load_corpus

DB = os.environ.get("RAG_APP_DB", "rlsp_app")
CORPUS = Path(__file__).resolve().parent / "sample_corpus"
app = FastAPI(title="RLS-Proof RAG demo")


class Question(BaseModel):
    question: str


def get_conn() -> Iterator[psycopg.Connection]:
    # One connection per request, as `authenticator`: a query outside as_caller is refused.
    # Sync routes run in parallel threads; on a shared connection one request's claims can apply
    # to another's query (docs/repro.md, "One connection shared ...").
    with connect_app(DB) as conn:
        yield conn


@app.post("/ask")
def ask_route(q: Question, conn: Annotated[psycopg.Connection, Depends(get_conn)],
              x_demo_user: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    if x_demo_user and x_demo_user not in USERS:
        raise HTTPException(400, f"unknown demo user; pick one of {sorted(USERS)}")
    return ask(conn, claims(x_demo_user) if x_demo_user else None, q.question)


def reset(db: str = DB) -> dict[str, int]:
    """Drop and rebuild `db` with the fixed schema and the sample corpus. Returns path -> document id."""
    create_database("fixed", db, verifier_owner=False)
    with connect(db) as conn:
        add_people(conn)
        return load_corpus(conn, CORPUS)


if __name__ == "__main__":
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help=f"drop and rebuild {DB} from {CORPUS.name}")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    if a.reset:
        reset()
    uvicorn.run(app, host="127.0.0.1", port=a.port)
