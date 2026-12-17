"""One call of one path as one identity (spec: Transports).

Error rule (D5): a refusal for lack of privilege becomes `Denied`. Everything else propagates and
the run exits 4. Nothing here returns an empty list for an error.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from typing import Any, Protocol

import httpx
import psycopg
from psycopg import sql as S
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.db import as_caller
from leakyrag import manifest as M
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


def sign_in(api: str, anon_key: str, user: str, password: str) -> str:
    r = httpx.post(f"{api}/auth/v1/token", params={"grant_type": "password"}, headers={"apikey": anon_key},
                   json={"email": f"{user.lower()}@example.test", "password": password}, timeout=30).raise_for_status()
    token: str = r.json()["access_token"]
    return token


class PostgrestTransport:
    """PostgREST over HTTP. Identities sign in through Auth; anon uses the anon key.
    `server` and `no_token` have no PostgREST form (D7): their cells read n/a."""

    name = "postgrest"

    def __init__(self, api: str, anon_key: str, tokens: dict[str, str], db: psycopg.Connection | None,
                 password: str) -> None:
        if db is not None and not db.autocommit:   # else GoTrue still sees the forged row after the restore
            raise ValueError("the forge restore needs an autocommit database connection")
        self.api, self.anon_key, self.tokens, self.db, self.password = api, anon_key, tokens, db, password
        self.identities: frozenset[str] | None = frozenset({"A", "A2", "B", "revoked", "anon", "B_forged"})
        self.active_forge: str | None = None
        self.http = httpx.Client(timeout=60)

    def _headers(self, ident: Identity, path: Path) -> dict[str, str]:
        bearer = self.tokens[ident.user] if ident.user else self.anon_key
        h = {"apikey": self.anon_key, "Authorization": f"Bearer {bearer}"}
        if path.schema and path.schema != "public":
            h["Content-Profile" if path.kind == "rpc" else "Accept-Profile"] = path.schema
        return h

    def call(self, ident: Identity, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]:
        h = self._headers(ident, path)
        if path.kind == "rpc":
            r = self.http.post(f"{self.api}/rest/v1/rpc/{path.obj}", headers=h, json=args)
        else:
            r = self.http.get(f"{self.api}/rest/v1/{path.obj}", headers=h, params={"id": f"eq.{args['id']}"})
        try:
            body = r.json() if r.content else None
        except ValueError:                           # an HTML error page from a gateway
            body = None
        code = body.get("code") if isinstance(body, dict) else None
        if r.status_code in (401, 403) and code == "42501":
            raise Denied(str(body.get("message", "")) if isinstance(body, dict) else "")
        if not r.is_success:
            raise RuntimeError(f"postgrest {path.name}: {r.status_code} {code}")
        if not isinstance(body, list):
            raise RuntimeError(f"postgrest {path.name}: body is not a JSON array")  # noqa: TRY004 - bad server reply, not a caller type error
        return body

    @contextmanager
    def forged(self, ident: Identity) -> Iterator[None]:
        """B edits his own user_metadata through Auth and gets a new token; put back after the block."""
        if ident.forge_tenant is None or ident.user is None:
            yield
            return
        if self.db is None:
            raise RuntimeError("the forge block needs a database connection to restore the user")
        uid = M.users()[ident.user].uuid
        before = self.db.execute("select raw_user_meta_data from auth.users where id = %s", (uid,)).fetchone()
        if before is None:
            raise RuntimeError(f"user {ident.user} is not in auth.users")
        try:
            try:   # restore even if the PUT took but the sign-in after it failed
                h = {"apikey": self.anon_key, "Authorization": f"Bearer {self.tokens[ident.user]}"}
                self.http.put(f"{self.api}/auth/v1/user", headers=h,
                              json={"data": {"tenant_id": str(ident.forge_tenant)}}).raise_for_status()
                self.tokens[ident.user] = sign_in(self.api, self.anon_key, ident.user, self.password)
                self.active_forge = ident.name
                yield
            finally:
                old = None if before[0] is None else Jsonb(before[0])
                self.db.execute("update auth.users set raw_user_meta_data = %s where id = %s", (old, uid))
                # if this raises, tokens[B] still holds the forged JWT: callers must not catch it (the run exits 4)
                self.tokens[ident.user] = sign_in(self.api, self.anon_key, ident.user, self.password)
                after = self.db.execute("select raw_user_meta_data from auth.users where id = %s",
                                        (uid,)).fetchone()
                if after is None or after[0] != before[0]:
                    raise RuntimeError(f"restoring {ident.user}'s user_metadata failed")
        finally:
            self.active_forge = None


class EdgeTransport:
    """One Edge Function over HTTP (week 7b spec §4). Signed-in identities send their token; anon sends
    the anon key. `server` and `no_token` have no Edge form (D7): their cells read n/a. `function` is
    the function's name: the fixed app's `search`, or a planted flaw's."""

    name = "edge"

    def __init__(self, api: str, anon_key: str, tokens: dict[str, str], function: str) -> None:
        self.api, self.anon_key, self.tokens, self.function = api, anon_key, tokens, function
        self.identities: frozenset[str] | None = frozenset({"A", "A2", "B", "revoked", "anon"})
        self.active_forge: str | None = None
        self.http = httpx.Client(timeout=60)

    def call(self, ident: Identity, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]:
        if path.kind != "edge":
            raise ValueError(f"the edge transport probes only edge paths, not {path.name}")
        bearer = self.tokens[ident.user] if ident.user else self.anon_key
        r = self.http.post(f"{self.api}/functions/v1/{self.function}", json=args,
                           headers={"apikey": self.anon_key, "Authorization": f"Bearer {bearer}"})
        try:
            body = r.json() if r.content else None
        except ValueError:                           # an HTML error page from the gateway
            body = None
        code = body.get("code") if isinstance(body, dict) else None
        if r.status_code in (401, 403) and code == "42501":
            raise Denied(str(body.get("message", "")) if isinstance(body, dict) else "")
        if not r.is_success:
            raise RuntimeError(f"edge {self.function}: {r.status_code} {code}")   # no body: it could carry a key
        if not isinstance(body, list):
            raise RuntimeError(f"edge {self.function}: body is not a JSON array")  # noqa: TRY004 - bad server reply
        for row in body:   # ids_in_rows counts only an int `id`: any other shape would read as empty
            if not isinstance(row, dict) or not isinstance(row.get("id"), int) or isinstance(row["id"], bool):
                raise RuntimeError(f"edge {self.function}: row has no int id")  # noqa: TRY004 - bad server reply
        return body

    @contextmanager
    def forged(self, ident: Identity) -> Iterator[None]:
        if ident.forge_tenant is not None:           # B_forged is not in `identities`, so never reached
            raise RuntimeError("the edge transport has no forged identity")
        yield
