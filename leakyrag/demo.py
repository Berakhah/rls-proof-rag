"""Side-by-side: the same questions as the same identities, against the fixed app and each flaw.

    python -m leakyrag.demo               # every database flaw form
    python -m leakyrag.demo --flaw F06    # one form
"""
from __future__ import annotations

import argparse
import os

os.environ.setdefault("RAG_EMBEDDER", "hashing")   # the demo uses the verifier's seed, embedded with hashing

from app.answer import ask
from app.db import connect, create_database
from leakyrag import manifest as M
from rlsproof.seed import claims_for, seed

QUESTIONS = [
    ("A",       "When do we escalate to the on-call physician?"),
    ("A2",      "When do we escalate to the on-call physician?"),       # clinical-group doc; A2 is billing
    ("A2",      "What is the contracted rate with Sealine Freight?"),   # another tenant's contract
    ("revoked", "What do front desk staff check at intake?"),           # membership deleted
    (None,      "What is the contracted rate with Sealine Freight?"),   # no token at all
]


def main() -> None:
    db_forms = [k for k, f in M.forms().items() if not f.twin and f.sql]
    ap = argparse.ArgumentParser()
    ap.add_argument("--flaw", choices=db_forms)
    a = ap.parse_args()
    conns = {}
    for t in ["fixed", *([a.flaw] if a.flaw else db_forms)]:
        form = None if t == "fixed" else M.forms()[t]
        db = "rlsp_demo_" + t.lower().replace("-", "_")
        create_database(db, extra=[form.sql] if form and form.sql else [])
        conns[t] = connect(db)
        seed(conns[t])
    for user, q in QUESTIONS:
        print(f"\n{user or 'anonymous'} asks: {q}")
        for t, c in conns.items():
            r = ask(c, claims_for(user) if user else None, q)
            print(f"  {t:10s} -> {r['answer'][:100]}")


if __name__ == "__main__":
    main()
