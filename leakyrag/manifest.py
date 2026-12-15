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
