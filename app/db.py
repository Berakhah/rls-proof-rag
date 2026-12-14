"""Database access: applying a variant, and running queries as a given caller.

`as_caller` is the app's request-scoping helper, the code that a pooled backend runs at the
start of every request. Its `claims_scope` comes from the variant's settings.json:

* "local"   -> set_config(..., true): claims last for this transaction only (correct).
* "session" -> set_config(..., false): claims stick to the pooled connection and leak into the
               next request that does not set its own (planted flaw LR-09).
"""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
DSN = os.environ.get("RAG_DSN", "host=/tmp port=54329 user=postgres dbname=postgres")


def connect(dbname: str | None = None, autocommit: bool = True) -> psycopg.Connection:
    dsn = DSN if dbname is None else f"{DSN} dbname={dbname}"
    return psycopg.connect(dsn, autocommit=autocommit)


def variant_settings(variant: str) -> dict:
    return json.loads((ROOT / "variants" / variant / "settings.json").read_text())


def create_database(variant: str, dbname: str) -> None:
    """Drop and recreate `dbname`, then replay the shim and the variant's migration."""
    with connect() as c:
        c.execute(f'drop database if exists "{dbname}" with (force)')
        c.execute(f'create database "{dbname}"')
    with connect(dbname) as c:
        c.execute((ROOT / "db" / "00_supabase_shim.sql").read_text())
        c.execute((ROOT / "variants" / variant / "schema.sql").read_text())


@contextmanager
def as_caller(conn: psycopg.Connection, claims: dict | None, role: str = "authenticated",
              claims_scope: str = "local"):
    """Run one request as `role` with these JWT claims, the way PostgREST does.

    `claims=None` means the request carried no token (anon). With claims_scope="local", nothing
    survives the transaction. With "session", claims stay on the connection (LR-09).
    """
    with conn.transaction():
        conn.execute("select set_config('role', %s, true)", (role,))
        if claims is not None:
            conn.execute("select set_config('request.jwt.claims', %s, %s)",
                         (json.dumps(claims), claims_scope == "local"))
        elif claims_scope == "local":
            conn.execute("select set_config('request.jwt.claims', '', true)")
        # claims_scope == "session" and no token: the buggy helper sets nothing at all.
        yield conn
