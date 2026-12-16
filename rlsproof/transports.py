"""One call of one path as one identity (spec: Transports).

Error rule (D5): a refusal for lack of privilege becomes `Denied`. Everything else propagates and
the run exits 4. Nothing here returns an empty list for an error.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from typing import Any, Protocol

import psycopg
from psycopg import sql as S
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.db import as_caller
from rlsproof.discover import Path
from rlsproof.identities import Identity, forged_metadata


class Denied(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class Transport(Protocol):
    name: str
    identities: frozenset[str] | None
    active_forge: str | None    # the forged identity whose block is open (ruling R8)

    def call(self, ident: Identity, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]: ...

    def forged(self, ident: Identity) -> AbstractContextManager[None]: ...


def statement(path: Path, args: dict[str, Any]) -> tuple[S.Composed, list[Any]]:
    rel = S.Identifier(path.schema, path.obj)
    if path.kind in ("table", "view"):
        return S.SQL("select * from {} where id = %s").format(rel), [args["id"]]
    named = S.SQL(", ").join(S.SQL("{} => %s").format(S.Identifier(k)) for k in args)
    values = [Jsonb(v) if isinstance(v, dict) else v for v in args.values()]
    return S.SQL("select * from {}({})").format(rel, named), values


class SqlTransport:
    def __init__(self, name: str, conn: psycopg.Connection, server_conn: psycopg.Connection | None,
                 server_role: str = "authenticator") -> None:
        self.name, self.conn, self.server_conn, self.server_role = name, conn, server_conn, server_role
        self.identities: frozenset[str] | None = None
        self.active_forge: str | None = None

    @staticmethod
    def _rows(c: psycopg.Connection, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]:
        q, params = statement(path, args)
        try:
            with c.cursor(row_factory=dict_row) as cur:
                return list(cur.execute(q, params))
        except psycopg.errors.InsufficientPrivilege as e:   # only the probed statement's refusal
            raise Denied(e.diag.message_primary or "") from e

    def call(self, ident: Identity, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]:
        if ident.role == "server" and self.server_conn is not None:
            with self.server_conn.transaction():      # the app's login role as itself
                return self._rows(self.server_conn, path, args)
        role = self.server_role if ident.role == "server" else ident.role
        with as_caller(self.conn, ident.claims, role=role) as c:   # a role-switch refusal propagates
            return self._rows(c, path, args)

    def forged(self, ident: Identity) -> AbstractContextManager[None]:
        return self._forged(ident) if ident.forge_tenant is not None else nullcontext()

    @contextmanager
    def _forged(self, ident: Identity) -> Iterator[None]:
        with forged_metadata(self.conn, ident):
            self.active_forge = ident.name
            try:
                yield
            finally:
                self.active_forge = None
