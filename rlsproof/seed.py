"""Seed a verifier database from leakyrag/manifest.json, and build the oracle.

The oracle (`Truth.allowed`) is plain Python over the manifest. It never asks the database who
may read what, so a wrong policy cannot also make the oracle wrong.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

import psycopg

from app.corpus import chunk
from app.db import scalar
from app.embed import hash_embed, to_pgvector
from leakyrag import manifest as M


def canary_token(doc_id: int) -> str:
    return "rlsp-canary-" + hashlib.sha256(f"canary/{doc_id}".encode()).hexdigest()[:12]


@dataclass
class Section:
    id: int
    doc_id: int
    tenant: int
    canary: str | None
    misfiled: bool = False


def _docs() -> dict[int, M.Document]:
    return {d.id: d for d in M.documents()}


@dataclass
class Truth:
    sections: dict[int, Section] = field(default_factory=dict)
    deleted_docs: set[int] = field(default_factory=set)
    users: dict[str, M.User] = field(default_factory=M.users)
    docs: dict[int, M.Document] = field(default_factory=_docs)

    def allowed(self, user: str | None, section_id: int) -> bool:
        """May `user` (None = no user) read this section, according to the manifest?"""
        if user is None or section_id not in self.sections:
            return False
        s = self.sections[section_id]
        if s.doc_id in self.deleted_docs:
            return False
        u, d = self.users[user], self.docs[s.doc_id]
        if u.revoked or u.tenant != d.tenant:
            return False
        return d.owner == user or bool(set(d.acl) & set(u.groups))

    def canary_sections(self) -> list[Section]:
        return [s for s in self.sections.values() if s.canary]


def claims_for(user: str, metadata_tenant: int | None = None) -> dict[str, Any]:
    """JWT claims as Supabase issues them. user_metadata mirrors auth.users.raw_user_meta_data;
    the F06 probe forges it."""
    u = M.users()[user]
    tenant = metadata_tenant if metadata_tenant is not None else u.tenant
    return {"sub": str(u.uuid), "role": "authenticated", "user_metadata": {"tenant_id": str(tenant)}}


def seed(conn: psycopg.Connection) -> Truth:
    truth = Truth()
    with conn.transaction():
        # Fixed schema: revoking deletes the row. X01 adds revoked_at, which its policies ignore.
        has_revoked_at = scalar(conn, "select exists (select 1 from information_schema.columns where "
                                      "table_schema = 'public' and table_name = 'memberships' "
                                      "and column_name = 'revoked_at')")
        for tid, name in M.tenants().items():
            conn.execute("insert into tenants values (%s, %s)", (tid, name))
        for u in truth.users.values():
            # on the real stack Auth created the users first: keep them, but set the seed's metadata
            conn.execute("insert into auth.users (id, email, raw_user_meta_data) values (%s, %s, %s) "
                         "on conflict (id) do update set raw_user_meta_data = excluded.raw_user_meta_data",
                         (u.uuid, f"{u.name.lower()}@example.test", json.dumps({"tenant_id": str(u.tenant)})))
            if u.revoked and not has_revoked_at:
                continue
            conn.execute("insert into memberships (user_id, tenant_id, group_ids) values (%s, %s, %s)",
                         (u.uuid, u.tenant, list(u.groups)))
            if u.revoked:
                conn.execute("update memberships set revoked_at = '2026-12-01' where user_id = %s", (u.uuid,))
        sid = 1
        for d in truth.docs.values():
            conn.execute("insert into documents (id, tenant_id, owner_id, title, acl_groups) "
                         "values (%s, %s, %s, %s, %s)", (d.id, d.tenant, truth.users[d.owner].uuid, d.title, list(d.acl)))
            pieces: list[tuple[str, str | None]] = [(c, None) for c in chunk(d.text)]
            pieces.append((f"Canary {d.canary}. Reference marker for document {d.id}.", d.canary))
            for content, canary in pieces:
                conn.execute("insert into document_sections (id, document_id, tenant_id, content, embedding) "
                             "values (%s, %s, %s, %s, %s)", (sid, d.id, d.tenant, content, to_pgvector(hash_embed(content))))
                truth.sections[sid] = Section(sid, d.id, d.tenant, canary)
                sid += 1
        m = M.misfiled()
        tenant = truth.docs[m.belongs_to].tenant
        content = f"Canary {m.canary}. Reference marker for a misfiled section."
        try:
            with conn.transaction():   # savepoint: the fixed schema's composite key refuses this row
                conn.execute("insert into document_sections (id, document_id, tenant_id, content, embedding) "
                             "values (%s, %s, %s, %s, %s)",
                             (sid, m.stored_under, tenant, content, to_pgvector(hash_embed(content))))
        except psycopg.errors.ForeignKeyViolation as e:
            if e.diag.constraint_name != "document_sections_document_id_tenant_id_fkey":
                raise   # some other key failed (e.g. a missing document): the seed is wrong
            # refused, as it should be; probes aimed at it report "gone"
        truth.sections[sid] = Section(sid, m.belongs_to, tenant, m.canary, misfiled=True)
    return truth


def delete_document(conn: psycopg.Connection, truth: Truth, doc_id: int) -> None:
    """Delete a document the way the app's admin path does: delete the parent row only."""
    with conn.transaction():
        conn.execute("set local role service_role")
        conn.execute("delete from documents where id = %s", (doc_id,))
    truth.deleted_docs.add(doc_id)
