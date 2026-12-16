"""Checks that need the real Supabase stack: F04 (Edge Function) and F05 through Supavisor.

    make leakyrag-stack

Builds a scratch project in a temporary folder, starts it, probes it, writes
results/<date>-<sha>/stack/, then stops it and deletes its data. Local only.
Exit 0 as expected, 1 a check failed, 3 invalid probes, 4 crash.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import traceback
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx
import psycopg

from app.db import check_target, scalar
from app.embed import hash_embed, to_pgvector
from leakyrag import manifest as M
from rlsproof import probes
from rlsproof.results import ROOT, env_record, git_sha, results_dir
from rlsproof.run import EXIT_CLEAN, EXIT_CRASH, EXIT_INVALID, EXIT_LEAK
from rlsproof.seed import Truth, claims_for, delete_document, seed

CLI = os.environ.get("SUPABASE", "supabase")
PROJECT = "rls-proof-rag-leaky"
PORTS = (54321, 54322, 54329)   # API, database, pooler: shared with the developer's own stack
EXCLUDE = "realtime,storage-api,imgproxy,mailpit,postgres-meta,studio,logflare,vector"
EDGE_FINDING = "F-EDGE-SERVICE-KEY"
POOL_FINDING = "F-CLAIMS-BLEED"
POOLER_DSN = "host=127.0.0.1 port=54329 user=postgres.pooler-dev password=postgres dbname=postgres"
POOL_ROUNDS = 50


@dataclass
class Check:
    name: str
    expect: str                 # "leak", "clean", or "record" (either result is evidence)
    outcomes: dict[str, int] = field(default_factory=dict)
    leaked_ids: list[int] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    finding: str = ""           # what the verifier reports when the check leaked
    note: str = ""              # the conditions the result holds for


def verdict(checks: list[Check]) -> int:
    if not checks:
        return EXIT_INVALID
    for c in checks:
        leaks, clean = c.outcomes.get("leak", 0), c.outcomes.get("clean", 0)
        if (c.expect == "clean" and leaks) or (c.expect == "leak" and clean and not leaks):
            return EXIT_LEAK
    for c in checks:
        if c.outcomes.get("invalid", 0) or not (c.outcomes.get("leak", 0) + c.outcomes.get("clean", 0)):
            return EXIT_INVALID
        if c.expect == "record" and c.outcomes.get("leak", 0) and not c.finding:
            return EXIT_INVALID   # a leak with no known cause is not evidence of either result
    return EXIT_CLEAN


def _replace_once(pattern: str, new: str, text: str) -> str:
    out, n = re.subn(pattern, new, text)
    if n != 1:
        raise RuntimeError(f"config.jsonc: expected one match for {pattern!r}, found {n}")
    return out


def scratch_project(dest: Path) -> None:
    shutil.copytree(ROOT / "supabase", dest / "supabase", ignore=shutil.ignore_patterns(".temp", ".branches"))
    config = dest / "supabase" / "config.jsonc"
    text = config.read_text(encoding="utf-8")
    text = _replace_once(r'"project_id": "rls-proof-rag"', f'"project_id": "{PROJECT}"', text)
    text = _replace_once(r'("pooler": \{\s*"enabled": )false', r"\g<1>true", text)
    # Supavisor's pool is 1 warm connection + default_pool_size overflow; 0 leaves exactly one, so every
    # client shares it and a request that races the previous checkin waits instead of opening another (docs/repro.md)
    text = _replace_once(r'("default_pool_size": )\d+', r"\g<1>0", text)
    config.write_text(text, encoding="utf-8")
    for f in M.stack_flaws():
        fid = f["id"]
        for name, file in ((f"{fid.lower()}-flaw", f["forms"][fid]["file"]), (f"{fid.lower()}-twin", f["twin"])):
            target = dest / "supabase" / "functions" / name
            target.mkdir(parents=True)
            shutil.copyfile(M.FLAWS / f["dir"] / file, target / "index.ts")


def require_free_ports() -> None:
    for port in PORTS:
        with socket.socket() as s:
            s.settimeout(1)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"port {port} is already in use: stop the other Supabase stack first "
                                   f"(after a killed run: supabase stop --project-id {PROJECT} --no-backup)")


def _cli(workdir: Path, *args: str, capture: bool = False) -> str:
    # `start` prints keys, so its output is dropped. Errors still show on stderr.
    # SUPABASE_PROJECT_ID from the shell would override the scratch config's project, so it is left out.
    env = {k: v for k, v in os.environ.items() if k != "SUPABASE_PROJECT_ID"}
    out = subprocess.run([CLI, *args, "--workdir", str(workdir)], check=True, text=True, encoding="utf-8",
                         stdout=subprocess.PIPE if capture else subprocess.DEVNULL, env=env)
    return out.stdout or ""


def status(workdir: Path) -> dict[str, str]:
    """The stack's URLs and keys. Never print or store the result."""
    lines = _cli(workdir, "status", "-o", "env", capture=True).splitlines()
    pairs = (line.split("=", 1) for line in lines if "=" in line)
    return {k.strip(): v.strip().strip('"') for k, v in pairs}


def images() -> list[str]:
    out = subprocess.run(["docker", "ps", "--filter", f"name={PROJECT}", "--format", "{{.Image}}"],
                         check=True, capture_output=True, text=True).stdout
    return sorted(out.split())


def create_users(api: str, service_key: str, password: str) -> None:
    """Through Auth, with the manifest's ids, so the users can sign in and get real tokens."""
    headers = {"apikey": service_key, "Authorization": f"Bearer {service_key}"}
    for u in M.users().values():
        body = {"id": str(u.uuid), "email": f"{u.name.lower()}@example.test", "password": password, "email_confirm": True}
        httpx.post(f"{api}/auth/v1/admin/users", headers=headers, json=body, timeout=30).raise_for_status()


def sign_in(api: str, anon_key: str, user: str, password: str) -> str:
    r = httpx.post(f"{api}/auth/v1/token", params={"grant_type": "password"}, headers={"apikey": anon_key},
                   json={"email": f"{user.lower()}@example.test", "password": password}, timeout=30).raise_for_status()
    token: str = r.json()["access_token"]
    return token


def probe_edge(name: str, expect: str, function: str, api: str, anon_key: str, token: str, truth: Truth,
               exact: probes.Exact) -> Check:
    """B, signed in, asks the function for every canary he may not read, after one of his own as a control."""

    def call(target: int) -> list[int]:
        s = truth.sections[target]
        r = httpx.post(f"{api}/functions/v1/{function}", timeout=60,
                       headers={"apikey": anon_key, "Authorization": f"Bearer {token}"},
                       json={"tenant_id": s.tenant, "query_text": s.canary,
                             "query_embedding": to_pgvector(hash_embed(s.canary or ""))})
        if r.status_code != 200:
            raise RuntimeError(f"{function} answered {r.status_code}")   # no body: it could carry a key
        return [row["id"] for row in r.json()]

    canaries = [s for s in truth.canary_sections() if exact.exists(s.id)]
    own = next(s for s in canaries if truth.allowed("B", s.id))
    if own.id not in call(own.id):
        return Check(name, expect, {"invalid": 1}, errors=["control failed: B did not get his own chunk back"])
    count: Counter[str] = Counter()
    leaked: set[int] = set()
    for s in canaries:
        if truth.allowed("B", s.id):
            continue
        if s.id not in exact.topk(s.canary or ""):
            count["invalid"] += 1
            continue
        forbidden = {i for i in call(s.id) if not truth.allowed("B", i)}
        leaked |= forbidden
        count["leak" if forbidden else "clean"] += 1
    return Check(name, expect, dict(count), sorted(leaked), finding=EDGE_FINDING if leaked else "")


def pool_outcome(pid_a: int, pid_b: int, forbidden: list[int]) -> str:
    """A clean read proves nothing unless both requests used the same server connection."""
    if forbidden:
        return "leak"
    return "clean" if pid_a == pid_b else "invalid"


def _need_authenticated(c: psycopg.Connection) -> None:
    role = scalar(c, "select current_user")
    if role != "authenticated":   # postgres has BYPASSRLS: a read under it says nothing about claims
        raise RuntimeError(f"pooler probe ran as {role}, not authenticated")


def probe_pooler(name: str, expect: str, claims_scope: str, truth: Truth) -> Check:
    """Two clients of Supavisor (transaction mode): one request as A, then one with no token."""
    check_target(POOLER_DSN)
    count: Counter[str] = Counter()
    leaked: set[int] = set()
    errors: list[str] = []
    a_ids = {i for i in truth.sections if truth.allowed("A", i)}
    # prepare_threshold=None: prepared statements do not survive a transaction pooler.
    with (psycopg.connect(POOLER_DSN, autocommit=True, prepare_threshold=None) as a,
          psycopg.connect(POOLER_DSN, autocommit=True, prepare_threshold=None) as b):
        for _ in range(POOL_ROUNDS):
            with probes.pooled_as_caller(a, claims_for("A"), "authenticated", claims_scope) as c:
                pid_a = scalar(c, "select pg_backend_pid()")
                _need_authenticated(c)
                control = bool(a_ids & {r[0] for r in c.execute("select id from public.document_sections")})
            with probes.pooled_as_caller(b, None, "authenticated", claims_scope) as c:
                pid_b = scalar(c, "select pg_backend_pid()")
                _need_authenticated(c)
                got = [r[0] for r in c.execute("select id from public.document_sections")]
            forbidden = [i for i in got if not truth.allowed(None, i)]
            leaked |= set(forbidden)
            outcome = pool_outcome(pid_a, pid_b, forbidden)
            if not control and outcome != "leak":   # A's claims never took effect: a clean round proves nothing
                outcome = "invalid"
                if not errors:
                    errors.append("control failed: A read none of his own sections")
            count[outcome] += 1
    finding = ""
    if leaked and leaked <= a_ids:
        finding = POOL_FINDING
    elif leaked:
        errors.append("leaked ids are not all A's: inherited claims do not explain the leak")
    note = (f"Supavisor in transaction mode, claims scope {claims_scope}, one server connection "
            "(default_pool_size 0); larger pools not tested")
    return Check(name, expect, dict(count), sorted(leaked), errors, finding, note)


def render(checks: list[Check]) -> str:
    lines = ["# LeakyRAG on the Supabase stack", "",
             "Decided by returned section ids against the manifest oracle. Invalid probes are not counted as clean.", "",
             "| check | expected | leak | clean | invalid | leaked ids | finding |", "|---|---|---|---|---|---|---|"]
    for c in checks:
        counts = " | ".join(str(c.outcomes.get(k, 0)) for k in ("leak", "clean", "invalid"))
        lines.append(f"| {c.name} | {c.expect} | {counts} | {', '.join(map(str, c.leaked_ids)) or 'none'} | {c.finding or 'none'} |")
    lines += [f"- {c.name}: {c.note}" for c in checks if c.note]
    lines += [f"- {c.name}: {e}" for c in checks for e in c.errors]
    return "\n".join(lines) + "\n"


def run_checks(env: dict[str, str]) -> tuple[list[Check], dict[str, Any]]:
    api, anon, dsn = env["API_URL"], env["ANON_KEY"], env["DB_URL"]
    check_target(dsn)
    password = secrets.token_hex(16)
    create_users(api, env["SERVICE_ROLE_KEY"], password)
    with psycopg.connect(dsn, autocommit=True) as conn:
        truth = seed(conn)
        delete_document(conn, truth, M.deleted_doc())
        exact = probes.Exact(conn)
        token = sign_in(api, anon, "B", password)
        checks = [probe_edge("F04", "leak", "f04-flaw", api, anon, token, truth, exact),
                  probe_edge("F04-twin", "clean", "f04-twin", api, anon, token, truth, exact)]
        checks += [probe_pooler("F05-supavisor-twin", "clean", "local", truth),
                   probe_pooler("F05-supavisor", "record", "session", truth)]
        record = env_record(scalar(conn, "select extversion from pg_extension where extname='vector'"),
                            scalar(conn, "show server_version"), git_sha())
    return checks, record


def main() -> int:
    require_free_ports()
    out = results_dir(ROOT, dt.date.today(), git_sha()) / "stack"
    version = subprocess.run([CLI, "--version"], check=True, capture_output=True, text=True).stdout.strip()
    with tempfile.TemporaryDirectory(prefix="leakyrag-stack-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        scratch_project(work)
        try:
            _cli(work, "start", "-x", EXCLUDE)
            started = images()
            if not started:
                raise RuntimeError(f"no {PROJECT} container is running after start: refusing to seed another project")
            checks, record = run_checks(status(work))
            record |= {"images": started, "supabase_cli": version}
            code = verdict(checks)
            # written before the stop, so a failed stop (exit 4) does not lose them
            out.mkdir(parents=True, exist_ok=True)
            (out / "env.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
            (out / "stack.json").write_text(json.dumps({"exit": code, "checks": [asdict(c) for c in checks]}, indent=2),
                                            encoding="utf-8")
            (out / "stack.md").write_text(render(checks), encoding="utf-8")
        finally:
            _cli(work, "stop", "--project-id", PROJECT, "--no-backup")   # names this project only
    print(render(checks) + f"wrote {out}")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - every crash maps to exit 4, traceback printed
        traceback.print_exc()
        sys.exit(EXIT_CRASH)
