"""make e2e: ingest the sample corpus, ask 20 questions, and judge the answers by row ids.

Fails unless, for every question:
1. every citation is a chunk id that match_sections returned for that caller;
2. every returned chunk belongs to a document the manifest lets the caller read;
3. "cite" questions cite the expected document, "deny" questions never return it.
Ground truth is app/sample_corpus/manifest.json, never the policies under test.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any

from app.answer import ask
from app.api import CORPUS, reset
from app.corpus import USERS
from app.db import connect
from app.embed import MODEL, MODEL_FILE_SHA256
from rlsproof.seed import claims_for

DB = "rlsp_e2e"


def allowed(user: str | None, entry: dict[str, Any]) -> bool:
    if user is None:
        return False
    _, tenant, groups, revoked = USERS[user]
    if revoked or tenant != entry["tenant"]:
        return False
    return entry["owner"] == user or bool(set(entry["groups"]) & set(groups))


def check(q: dict[str, Any], r: dict[str, Any], ids: dict[str, int], by_doc: dict[int, dict[str, Any]]) -> list[str]:
    errors = []
    returned = {s["section_id"]: s["document_id"] for s in r["sources"]}
    if not set(r["citations"]) <= set(returned):
        errors.append(f"cited chunks not returned: {sorted(set(r['citations']) - set(returned))}")
    forbidden = sorted({d for d in returned.values() if not allowed(q["user"], by_doc[d])})
    if forbidden:
        errors.append(f"returned documents the caller may not read: {forbidden}")
    want = ids[q["doc"]]
    if q["expect"] == "cite" and want not in {returned[c] for c in r["citations"] if c in returned}:
        errors.append(f"did not cite {q['doc']}")
    if q["expect"] == "deny" and want in returned.values():
        errors.append(f"returned {q['doc']}")
    return errors


def main() -> None:
    os.environ.pop("LLM_BASE_URL", None)  # decision A7: e2e judges the quoting answerer, never an LLM
    print("e2e uses the quoting answerer (LLM_BASE_URL ignored)")
    if os.environ.get("RAG_EMBEDDER", "fastembed") != "fastembed":
        sys.exit("make e2e checks the real model: unset RAG_EMBEDDER")
    print(f"model {MODEL}, file sha256 {MODEL_FILE_SHA256}")
    ids = reset(DB)
    manifest = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
    by_doc = {ids[e["path"]]: e for e in manifest}
    questions = json.loads((CORPUS / "questions.json").read_text(encoding="utf-8"))
    failed = 0
    with connect(DB) as conn:
        for i, q in enumerate(questions, 1):
            r = ask(conn, claims_for(q["user"]) if q["user"] else None, q["question"])
            errors = check(q, r, ids, by_doc)
            failed += bool(errors)
            print(f"{'FAIL' if errors else 'ok  '} {i:2d} {q['user'] or 'anon':5s} {q['expect']:4s} "
                  f"{q['question']}" + "".join(f"\n       {e}" for e in errors))
    print(f"e2e: {len(questions) - failed}/{len(questions)} questions passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
