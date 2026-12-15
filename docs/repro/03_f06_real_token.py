"""F06 with real tokens: can a user put a forged tenant_id into their own JWT?

    uv run python docs/repro/03_f06_real_token.py http://127.0.0.1:54321/auth/v1 <publishable or anon key>

Local stack only: it signs up a throwaway user.
"""
import base64
import json
import sys
import uuid
from urllib.parse import urlsplit

import httpx


def tenant_in(token: str) -> object:
    part = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    return claims.get("user_metadata", {}).get("tenant_id")


base, key = sys.argv[1], sys.argv[2]
if urlsplit(base).hostname not in {"127.0.0.1", "localhost"}:
    sys.exit("local stack only")
with httpx.Client(base_url=base, headers={"apikey": key}) as c:
    r = c.post("/signup", json={"email": f"{uuid.uuid4()}@example.com", "password": uuid.uuid4().hex,
                                "data": {"tenant_id": "1"}}).raise_for_status().json()
    print("after signup:          ", tenant_in(r["access_token"]))
    c.put("/user", json={"data": {"tenant_id": "2"}},
          headers={"Authorization": f"Bearer {r['access_token']}"}).raise_for_status()
    print("old token after update:", tenant_in(r["access_token"]))
    r = c.post("/token", params={"grant_type": "refresh_token"},
               json={"refresh_token": r["refresh_token"]}).raise_for_status().json()
    print("token after refresh:   ", tenant_in(r["access_token"]))
