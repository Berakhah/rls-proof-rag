"""Small HTTP API for the demo.

    python -m app.app --variant fixed          # builds rlsp_app_fixed, seeds it, serves :8000
    curl -s localhost:8000/ask -H 'X-Demo-User: amir' -d '{"question":"when do we escalate to the physician?"}'

DEMO ONLY: the caller is picked with an X-Demo-User header so you can switch users quickly.
A real deployment verifies a Supabase JWT and builds the claims from it.
"""
from __future__ import annotations

import argparse

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from rlsproof.seed import claims_for, seed
from app.answer import ask
from app.corpus import USERS
from app.db import connect, create_database

app = FastAPI(title="RLS-Proof RAG demo")
_state: dict = {}


class Question(BaseModel):
    question: str


@app.post("/ask")
def ask_route(q: Question, x_demo_user: str | None = Header(default=None)):
    if x_demo_user and x_demo_user not in USERS:
        raise HTTPException(400, f"unknown demo user; pick one of {sorted(USERS)}")
    claims = claims_for(x_demo_user) if x_demo_user else None
    return ask(_state["conn"], claims, q.question)


def setup(variant: str) -> None:
    db = f"rlsp_app_{variant}"
    create_database(variant, db)
    conn = connect(db)
    seed(conn)
    _state["conn"] = conn


if __name__ == "__main__":
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="fixed", choices=["fixed", "leaky"])
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    setup(a.variant)
    uvicorn.run(app, host="127.0.0.1", port=a.port)
