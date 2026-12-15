"""Demo users and the chunker. The verifier's seed data lives in leakyrag/manifest.json."""
from typing import Any
from uuid import UUID

TENANTS = {1: "Northwind Clinic", 2: "Blue Harbor Logistics"}

USERS = {
    # name: (uuid, real tenant, groups, revoked)
    "alice": (UUID("00000000-0000-4000-8000-00000000a11c"), 1, ["everyone", "clinical"], False),
    "amir":  (UUID("00000000-0000-4000-8000-0000000a2a2a"), 1, ["everyone", "billing"], False),
    "rita":  (UUID("00000000-0000-4000-8000-0000000041fa"), 1, ["everyone", "clinical"], True),   # access revoked
    "bob":   (UUID("00000000-0000-4000-8000-000000000b0b"), 2, ["everyone", "ops"], False),
}

def claims(user: str) -> dict[str, Any]:
    """JWT claims the demo API sends for a demo user. No metadata claims: access comes from memberships."""
    return {"sub": str(USERS[user][0]), "role": "authenticated"}


def _split_long(para: str, max_chars: int) -> list[str]:
    """Greedy split on whitespace. The model truncates long input silently, so nothing may exceed max_chars."""
    out: list[str] = []
    cur = ""
    for word in para.split():
        if cur and len(cur) + 1 + len(word) > max_chars:
            out.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}" if cur else word
    if cur:
        out.append(cur)
    return out


def chunk(text: str, max_chars: int = 600) -> list[str]:
    out: list[str] = []
    cur = ""
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    for para in (piece for p in paras for piece in ([p] if len(p) <= max_chars else _split_long(p, max_chars))):
        if cur and len(cur) + len(para) + 2 > max_chars:
            out.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        out.append(cur)
    return out
