"""Side-by-side: the same questions, same users, against both variants.

    python -m app.demo
"""
import os

os.environ.setdefault("RAG_EMBEDDER", "hashing")   # the demo uses the verifier's seed, embedded with hashing

from app.answer import ask
from app.db import connect, create_database
from rlsproof.seed import claims_for, seed

QUESTIONS = [
    ("alice", "When do we escalate to the on-call physician?"),
    ("amir",  "When do we escalate to the on-call physician?"),      # clinical-group doc; Amir is billing
    ("amir",  "What is the contracted rate with Sealine Freight?"),  # another tenant's contract
    ("rita",  "What do front desk staff check at intake?"),         # Rita's access was revoked
    (None,    "What is the contracted rate with Sealine Freight?"),  # no token at all
]

if __name__ == "__main__":
    conns = {}
    for v in ("fixed", "leaky"):
        create_database(v, f"rlsp_demo_{v}")
        conns[v] = connect(f"rlsp_demo_{v}")
        seed(conns[v])
    for user, q in QUESTIONS:
        print(f"\n{user or 'anonymous'} asks: {q}")
        for v, c in conns.items():
            r = ask(c, claims_for(user) if user else None, q)
            print(f"  {v:5s} -> {r['answer'][:110]}")
