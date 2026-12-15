"""Database access: applying a variant, and running queries as a given caller."""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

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


APP_ROLE = "authenticator"
# Local stacks only: the Supabase CLI's authenticator password (docs/repro.md, "The authenticator role").
APP_PASSWORD = "postgres"


def app_dsn(dbname: str) -> str:
    """The API's request-path DSN: RAG_APP_DSN, or RAG_DSN's host as `authenticator`."""
    base = os.environ.get("RAG_APP_DSN") or make_conninfo(DSN, user=APP_ROLE, password=APP_PASSWORD)
    return make_conninfo(base, dbname=dbname)


def connect_app(dbname: str) -> psycopg.Connection:
    """Connect as the API's login role. It reads nothing until as_caller switches role."""
    dsn = app_dsn(dbname)
    check_target(dsn)
    return psycopg.connect(dsn, autocommit=True)


def scalar(conn: psycopg.Connection, query: str) -> Any:
    """First column of the first row. An empty result is an error, never a silent None."""
    row = conn.execute(query).fetchone()
    if row is None:
        raise RuntimeError(f"query returned no row: {query}")
    return row[0]


def schema_files(variant: str, verifier_owner: bool = True) -> list[Path]:
    """The SQL files that build a variant, in order. `fixed` is the real migrations, plus the verifier's owner overlay unless `verifier_owner` is False."""
    shim = ROOT / "db" / "00_supabase_shim.sql"
    if variant == "fixed":
        migrations = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
        overlay = [ROOT / "db" / "01_verifier_owner.sql"] if verifier_owner else []
        return [shim, *migrations, *overlay]
    return [shim, ROOT / "variants" / variant / "schema.sql"]


def create_database(variant: str, dbname: str, *, verifier_owner: bool = True) -> None:
    """Drop and recreate `dbname`, then replay the variant's schema files."""
    with connect() as c:
        c.execute(f'drop database if exists "{dbname}" with (force)')
        c.execute(f'create database "{dbname}"')
    with connect(dbname) as c:
        for path in schema_files(variant, verifier_owner):
            c.execute(path.read_text(encoding="utf-8"))


@contextmanager
def as_caller(conn: psycopg.Connection, claims: dict[str, Any] | None,
              role: str = "authenticated") -> Iterator[psycopg.Connection]:
    """Run one request as `role` with these JWT claims, the way PostgREST does.

    Both settings are transaction-local, so nothing survives the request. `claims=None` means the
    request carried no token.
    """
    with conn.transaction():
        conn.execute("select set_config('role', %s, true)", (role,))
        conn.execute("select set_config('request.jwt.claims', %s, true)",
                     ("" if claims is None else json.dumps(claims),))
        yield conn
