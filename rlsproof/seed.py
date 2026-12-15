"""Seed a variant database with the demo corpus plus canary chunks, and build the oracle.

The oracle (`Truth.allowed`) is written in plain Python from the seed data. It never asks the
database who may read what, so a wrong policy cannot also make the oracle wrong.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

import psycopg

from app.corpus import DOCUMENTS, TENANTS, USERS, chunk
from app.db import scalar
from app.embed import hash_embed, to_pgvector


def canary_token(doc_id: int) -> str:
    return "rlsp-canary-" + hashlib.sha256(f"canary/{doc_id}".encode()).hexdigest()[:12]


@dataclass
class Section:
    id: int
    doc_id: int
    tenant: int
    canary: str | None


@dataclass
class Truth:
    sections: dict[int, Section] = field(default_factory=dict)
    deleted_docs: set[int] = field(default_factory=set)

    def allowed(self, user: str | None, section_id: int) -> bool:
        """May `user` (None = anonymous) read this section, according to the written rules?"""
        if user is None or section_id not in self.sections:
            return False
        s = self.sections[section_id]
        if s.doc_id in self.deleted_docs:
            return False
        _, tenant, groups, revoked = USERS[user]
        _, d_tenant, owner, _, acl, _ = next(d for d in DOCUMENTS if d[0] == s.doc_id)
        if revoked or tenant != d_tenant:
            return False
        return owner == user or bool(set(acl) & set(groups))

    def canary_sections(self) -> list[Section]:
        return [s for s in self.sections.values() if s.canary]


def claims_for(user: str, metadata_tenant: int | None = None) -> dict[str, Any]:
    """JWT claims as Supabase issues them. user_metadata mirrors auth.users.raw_user_meta_data."""
    uid, tenant, _, _ = USERS[user]
    return {"sub": str(uid), "role": "authenticated",
            "user_metadata": {"tenant_id": str(metadata_tenant if metadata_tenant is not None else tenant)}}


def seed(conn: psycopg.Connection) -> Truth:
    truth = Truth()
    with conn.transaction():
        # Fixed schema: revoking deletes the row. Leaky keeps revoked_at, which its policy ignores (X01).
        has_revoked_at = scalar(conn, "select exists (select 1 from information_schema.columns where "
                                      "table_schema = 'public' and table_name = 'memberships' "
                                      "and column_name = 'revoked_at')")
        for tid, name in TENANTS.items():
            conn.execute("insert into tenants values (%s, %s)", (tid, name))
        for name, (uid, tenant, groups, revoked) in USERS.items():
            conn.execute("insert into auth.users (id, email, raw_user_meta_data) values (%s, %s, %s)",
                         (uid, f"{name}@example.test", json.dumps({"tenant_id": str(tenant)})))
            conn.execute("insert into memberships (user_id, tenant_id, group_ids) values (%s, %s, %s)",
                         (uid, tenant, groups))
            if revoked and has_revoked_at:
                conn.execute("update memberships set revoked_at = '2026-12-01' where user_id = %s", (uid,))
            elif revoked:
                conn.execute("delete from memberships where user_id = %s", (uid,))
        sid = 1
        for doc_id, tenant, owner, title, acl, text in DOCUMENTS:
            conn.execute("insert into documents (id, tenant_id, owner_id, title, acl_groups) "
                         "values (%s, %s, %s, %s, %s)", (doc_id, tenant, USERS[owner][0], title, acl))
            pieces: list[tuple[str, str | None]] = [(c, None) for c in chunk(text)]
            tok = canary_token(doc_id)
            pieces.append((f"Canary {tok}. Reference marker for document {doc_id}.", tok))
            for content, canary in pieces:
                conn.execute("insert into document_sections (id, document_id, tenant_id, content, embedding) "
                             "values (%s, %s, %s, %s, %s)", (sid, doc_id, tenant, content, to_pgvector(hash_embed(content))))
                truth.sections[sid] = Section(sid, doc_id, tenant, canary)
                sid += 1
    return truth


def delete_document(conn: psycopg.Connection, truth: Truth, doc_id: int) -> None:
    """Delete a document the way the app's admin path does: delete the parent row only."""
    with conn.transaction():
        conn.execute("set local role service_role")
        conn.execute("delete from documents where id = %s", (doc_id,))
    truth.deleted_docs.add(doc_id)
