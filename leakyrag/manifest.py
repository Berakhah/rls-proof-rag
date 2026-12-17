"""leakyrag/manifest.json: the seed data the oracle reads, and the planted flaws.

The oracle reads only this file, never the policies under test (CLAUDE.md §2.1).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any
from uuid import UUID

ROOT = Path(__file__).resolve().parent
FLAWS = ROOT / "flaws"
STACK_TRANSPORTS = ("postgrest", "supavisor-tx", "supavisor-session")


@dataclass(frozen=True)
class User:
    name: str
    uuid: UUID
    tenant: int
    groups: tuple[str, ...]
    revoked: bool


@dataclass(frozen=True)
class Document:
    id: int
    tenant: int
    owner: str
    title: str
    acl: tuple[str, ...]   # () means owner only; "everyone" is the whole tenant
    canary: str
    text: str


@cache
def _data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    return data


def tenants() -> dict[int, str]:
    return {t["id"]: t["name"] for t in _data()["seed"]["tenants"]}


def users() -> dict[str, User]:
    return {name: User(name, UUID(u["uuid"]), u["tenant"], tuple(u["groups"]), u["revoked"])
            for name, u in _data()["seed"]["users"].items()}


def documents() -> list[Document]:
    return [Document(d["id"], d["tenant"], d["owner"], d["title"], tuple(d["acl"]), d["canary"], d["text"])
            for d in _data()["seed"]["documents"]]


def deleted_doc() -> int:
    deleted: int = _data()["seed"]["deleted_doc"]
    return deleted


@dataclass(frozen=True)
class Misfiled:
    """A chunk of one tenant's document, stored under another tenant's document id (F09)."""
    belongs_to: int
    stored_under: int
    canary: str


def misfiled() -> Misfiled:
    return Misfiled(**_data()["seed"]["misfiled"])


@dataclass(frozen=True)
class Form:
    id: str                    # "F01", "F06-helper", "F01-twin"
    flaw: str                  # "F01"
    twin: bool
    path: str                  # the retrieval path this form is judged on
    sql: Path | None           # None for an app-layer form (settings only)
    settings: dict[str, Any]   # app-layer settings, e.g. {"claims_scope": "session"}
    findings: frozenset[str]   # what the verifier must report; empty for a twin
    static: frozenset[str]     # static checks that must fire; empty for a twin
    transports: tuple[str, ...] = ("sql",)   # how the path is reached: "sql" (shim) or a STACK_TRANSPORTS entry


def flaws() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = _data()["flaws"]
    return out


def stack_flaws() -> list[dict[str, Any]]:
    """Flaws that need the real Supabase stack: `make leakyrag-stack`, not the self-test."""
    return [f for f in flaws() if f.get("stack")]


def edge_forms() -> dict[str, Form]:
    """Stack-only flaws' forms (F04), probed on the edge transport by make leakyrag-stack. The setting
    names the function to call; the twin is the fixed app's own `search` (supabase/functions/search)."""
    out: dict[str, Form] = {}
    for f in stack_flaws():
        for fid, spec in f["forms"].items():
            out[fid] = Form(fid, f["id"], False, f["path"], None, {"edge_function": spec["function"]},
                            frozenset(f["findings"]), frozenset(spec["static"]), ("edge",))
        out[f"{f['id']}-twin"] = Form(f"{f['id']}-twin", f["id"], True, f["path"], None,
                                      {"edge_function": f["twin_function"]}, frozenset(), frozenset(), ("edge",))
    return out


def _form(fid: str, flaw: str, twin: bool, path: str, file: Path, findings: frozenset[str],
          static: frozenset[str], transports: tuple[str, ...]) -> Form:
    if file.suffix == ".json":
        return Form(fid, flaw, twin, path, None, json.loads(file.read_text(encoding="utf-8")), findings, static,
                    transports)
    return Form(fid, flaw, twin, path, file, {}, findings, static, transports)


def forms() -> dict[str, Form]:
    out: dict[str, Form] = {}
    for f in flaws():
        if f.get("stack"):
            continue
        d = FLAWS / f["dir"]
        for fid, spec in f["forms"].items():
            out[fid] = _form(fid, f["id"], False, spec.get("path", f["path"]), d / spec["file"],
                             frozenset(f["findings"]), frozenset(spec["static"]),
                             tuple(spec.get("transports", f.get("transports", ["sql"]))))
        out[f"{f['id']}-twin"] = _form(f"{f['id']}-twin", f["id"], True, f["path"], d / f["twin"],
                                       frozenset(), frozenset(), tuple(f.get("transports", ["sql"])))
    return out
