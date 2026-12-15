"""Load Markdown and PDF files into the fixed schema as documents of one tenant.

    python -m app.ingest notes.md --tenant 2 --owner bob --groups everyone,ops
    python -m app.ingest some/folder --tenant 1 --owner alice          # owner only

Ingest is a write path, so it runs as service_role. Search never does.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from uuid import UUID

import psycopg
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.corpus import TENANTS, USERS, chunk
from app.db import connect
from app.embed import embed, to_pgvector

SUFFIXES = (".md", ".pdf")
DEFAULT_DB = "rlsp_app"


class IngestError(ValueError):
    pass


def read_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".md":
        text = path.read_text(encoding="utf-8")
    elif suffix == ".pdf":
        try:
            text = "\n\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
        except PyPdfError as e:   # encrypted, damaged or empty: say which file, not a stack trace
            raise IngestError(f"{path}: cannot read this PDF ({type(e).__name__}: {e})") from e
    else:
        raise IngestError(f"{path}: unsupported file type {suffix or '(none)'}; use .md or .pdf")
    if not text.strip():
        raise IngestError(f"{path}: no text found (a scanned PDF needs OCR, which ingest does not do)")
    return text


def title_of(text: str, path: Path) -> str:
    first = next((line.strip().lstrip("#").strip() for line in text.splitlines() if line.strip()), "")
    return first[:120] or path.stem


def add_people(conn: psycopg.Connection) -> None:
    """Tenants, users and memberships of the demo. A revoked user keeps the login, not the membership."""
    with conn.transaction():
        for tid, name in TENANTS.items():
            conn.execute("insert into tenants values (%s, %s)", (tid, name))
        for name, (uid, tenant, groups, revoked) in USERS.items():
            conn.execute("insert into auth.users (id, email) values (%s, %s)", (uid, f"{name}@example.test"))
            if not revoked:
                conn.execute("insert into memberships (user_id, tenant_id, group_ids) values (%s, %s, %s)",
                             (uid, tenant, groups))


def ingest_file(conn: psycopg.Connection, path: Path, tenant: int, owner: UUID, groups: list[str]) -> int:
    text = read_text(path)
    pieces = chunk(text)
    vectors = [to_pgvector(embed(p)) for p in pieces]   # before the transaction: no lock held during inference
    with conn.transaction():
        conn.execute("set local role service_role")
        if conn.execute("select 1 from memberships where user_id = %s and tenant_id = %s",
                        (owner, tenant)).fetchone() is None:
            raise IngestError(f"owner {owner} is not a member of tenant {tenant}")
        row = conn.execute("insert into documents (tenant_id, owner_id, title, acl_groups) "
                           "values (%s, %s, %s, %s) returning id",
                           (tenant, owner, title_of(text, path), groups)).fetchone()
        if row is None:
            raise RuntimeError("insert into documents returned no id")
        for content, vec in zip(pieces, vectors, strict=True):
            conn.execute("insert into document_sections (document_id, tenant_id, content, embedding) "
                         "values (%s, %s, %s, %s)", (row[0], tenant, content, vec))
    doc_id: int = row[0]
    return doc_id


def load_corpus(conn: psycopg.Connection, root: Path) -> dict[str, int]:
    """Ingest every file listed in root/manifest.json. Returns manifest path -> document id."""
    entries = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    return {e["path"]: ingest_file(conn, root / e["path"], e["tenant"], USERS[e["owner"]][0], e["groups"])
            for e in entries}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--tenant", type=int, required=True)
    ap.add_argument("--owner", required=True, choices=sorted(USERS))
    ap.add_argument("--groups", default="", help="comma-separated; empty means owner only")
    a = ap.parse_args()
    groups = [g for g in a.groups.split(",") if g]
    files = [f for p in a.paths for f in (sorted(x for x in p.rglob("*") if x.suffix.lower() in SUFFIXES)
                                           if p.is_dir() else [p])]
    try:
        with connect(a.db) as conn:
            for f in files:
                print(f"{f}: document {ingest_file(conn, f, a.tenant, USERS[a.owner][0], groups)}")
    except IngestError as e:
        sys.exit(f"ingest: {e}")


if __name__ == "__main__":
    main()
