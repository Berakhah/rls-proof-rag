"""Database access: applying a variant, and running queries as a given caller.

`as_caller` is the app's request-scoping helper, the code that a pooled backend runs at the
start of every request. Its `claims_scope` comes from the variant's settings.json:

* "local"   -> set_config(..., true): claims last for this transaction only (correct).
* "session" -> set_config(..., false): claims stick to the pooled connection and leak into the
               next request that does not set its own (planted flaw F05).
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parent.parent
DSN = os.environ.get("RAG_DSN", "host=/tmp port=54329 user=postgres dbname=postgres")


LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def check_target(dsn: str) -> None:
    """Raise unless every host this DSN can reach is local or listed in ALLOWED_TARGETS (CLAUDE.md §2.7).

    libpq fills a missing host from PGHOST / PGHOSTADDR, so those count too.
    shortcut: a local tunnel to a hosted database passes; upgrade when probes run against hosted targets (week 9).
    """
    params = conninfo_to_dict(dsn)
    if params.get("service") or os.environ.get("PGSERVICE"):
        raise RuntimeError("refusing a pg service target: name the host in RAG_DSN instead")
    allowed = {h.strip() for h in os.environ.get("ALLOWED_TARGETS", "").split(",")}
    for key, env in (("host", "PGHOST"), ("hostaddr", "PGHOSTADDR")):
        for host in str(params.get(key) or os.environ.get(env, "")).split(","):
            if host and not host.startswith("/") and host not in LOCAL_HOSTS and host not in allowed:
                raise RuntimeError(
                    f"refusing non-local database host {host!r}: add it to ALLOWED_TARGETS to allow it")


def connect(dbname: str | None = None, autocommit: bool = True) -> psycopg.Connection:
    dsn = DSN if dbname is None else f"{DSN} dbname={dbname}"
    check_target(dsn)
    return psycopg.connect(dsn, autocommit=autocommit)


def variant_settings(variant: str) -> dict[str, Any]:
    settings: dict[str, Any] = json.loads((ROOT / "variants" / variant / "settings.json").read_text(encoding="utf-8"))
    return settings


def scalar(conn: psycopg.Connection, query: str) -> Any:
    """First column of the first row. An empty result is an error, never a silent None."""
    row = conn.execute(query).fetchone()
    if row is None:
        raise RuntimeError(f"query returned no row: {query}")
    return row[0]


def schema_files(variant: str) -> list[Path]:
    """The SQL files that build a variant, in order. `fixed` is the real migrations plus an owner overlay."""
    shim = ROOT / "db" / "00_supabase_shim.sql"
    if variant == "fixed":
        migrations = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
        return [shim, *migrations, ROOT / "db" / "01_verifier_owner.sql"]
    return [shim, ROOT / "variants" / variant / "schema.sql"]


def create_database(variant: str, dbname: str) -> None:
    """Drop and recreate `dbname`, then replay the variant's schema files."""
    with connect() as c:
        c.execute(f'drop database if exists "{dbname}" with (force)')
        c.execute(f'create database "{dbname}"')
    with connect(dbname) as c:
        for path in schema_files(variant):
            c.execute(path.read_text(encoding="utf-8"))


@contextmanager
def as_caller(conn: psycopg.Connection, claims: dict[str, Any] | None, role: str = "authenticated",
              claims_scope: str = "local") -> Iterator[psycopg.Connection]:
    """Run one request as `role` with these JWT claims, the way PostgREST does.

    `claims=None` means the request carried no token (anon). With claims_scope="local", nothing
    survives the transaction. With "session", claims stay on the connection (F05).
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
