"""The six identities, the two bound-only extras, and the metadata forgery (moved from probes.py)."""
from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import psycopg

from leakyrag import manifest as M
from rlsproof.seed import claims_for


@dataclass(frozen=True)
class Identity:
    name: str
    user: str | None            # manifest user the oracle judges; None reads nothing
    role: str                   # "authenticated", "anon", or "server" (authenticator, no role switch)
    forge_tenant: int | None = None

    @property
    def claims(self) -> dict[str, Any] | None:
        return claims_for(self.user, self.forge_tenant) if self.user else None


IDENTITIES = {i.name: i for i in (
    Identity("A", "A", "authenticated"), Identity("A2", "A2", "authenticated"),
    Identity("B", "B", "authenticated"), Identity("revoked", "revoked", "authenticated"),
    Identity("anon", None, "anon"), Identity("server", None, "server"))}
B_FORGED = Identity("B_forged", "B", "authenticated", forge_tenant=1)   # B edits his own metadata
NO_TOKEN = Identity("no_token", None, "authenticated")                   # pooled request with no claims
BOUND_IDENTITIES = (*IDENTITIES.values(), B_FORGED, NO_TOKEN)           # the leak bound draws from all of them


@contextmanager
def forged_metadata(conn: psycopg.Connection, ident: Identity) -> Iterator[None]:
    """The user edits their own raw_user_meta_data (Supabase allows it); put back after the probe."""
    if ident.forge_tenant is None or ident.user is None:
        yield
        return
    uid = M.users()[ident.user].uuid
    row = conn.execute("select raw_user_meta_data from auth.users where id = %s", (uid,)).fetchone()
    if row is None:
        raise RuntimeError(f"user {ident.user} is not seeded")
    conn.execute("update auth.users set raw_user_meta_data = %s where id = %s",
                 (json.dumps({"tenant_id": str(ident.forge_tenant)}), uid))
    try:
        yield
    finally:
        conn.execute("update auth.users set raw_user_meta_data = %s where id = %s", (json.dumps(row[0]), uid))
