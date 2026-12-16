"""Splinter: one pinned SQL file. Read-only; the transaction is rolled back."""
from __future__ import annotations

import hashlib
import json
from typing import Any

import httpx
import psycopg
from psycopg.rows import dict_row

from baselines.common import Finding, ToolResult
from rlsproof.results import ROOT

PINS = json.loads((ROOT / "baselines" / "pins.json").read_text(encoding="utf-8"))["splinter"]


def sql() -> str:
    cached = ROOT / ".cache" / "baselines" / f"splinter-{PINS['commit'][:7]}.sql"
    if not cached.exists():
        url = f"https://raw.githubusercontent.com/supabase/splinter/{PINS['commit']}/splinter.sql"
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(httpx.get(url, timeout=60).raise_for_status().content)
    data = cached.read_bytes()
    if hashlib.sha256(data).hexdigest() != PINS["sql_sha256"]:
        raise RuntimeError(f"{cached} does not match the pinned sha256")
    return data.decode("utf-8")


def normalize(rows: list[dict[str, Any]]) -> list[Finding]:
    out = []
    for r in rows:
        meta = r.get("metadata") or {}
        obj = f"{meta.get('schema', '')}.{meta.get('name', '')}"
        out.append(Finding("splinter", r["name"], obj, r["level"], r))
    return out


def run(dsn: str) -> ToolResult:
    try:
        text = sql()
        rows: list[dict[str, Any]] | None = None
        with psycopg.connect(dsn) as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(text)
            while True:
                if cur.description:
                    rows = cur.fetchall()
                if not cur.nextset():
                    break
            conn.rollback()
        if rows is None:
            raise RuntimeError("splinter.sql returned no result set")
        return ToolResult("splinter", "ok", normalize(rows), probed=1)
    except Exception as e:  # noqa: BLE001 - any failure is an error cell, never a clean one
        return ToolResult("splinter", "error", error=f"{type(e).__name__}: {e}")
