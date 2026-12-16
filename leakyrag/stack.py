"""Checks that need the real Supabase stack: F04 (Edge Function), F05 through Supavisor, and every
form with a stack transport on PostgREST and Supavisor in both pool modes.

    make leakyrag-stack                     # STACK_SET=smoke for F01, F02, F06, F07; PROBES per path

Builds a scratch project in a temporary folder, starts it, probes it, restarts it in session mode,
probes again, writes results/<date>-<sha>/stack/, then stops it and deletes its data. Local only.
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
import time
import traceback
import xml.etree.ElementTree as ET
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
from rlsproof.run import EXIT_CLEAN, EXIT_CRASH, EXIT_INVALID, EXIT_LEAK, exit_code
from rlsproof.seed import Truth, claims_for, delete_document, seed
from rlsproof.transports import PostgrestTransport, SqlTransport, Transport, sign_in

CLI = os.environ.get("SUPABASE", "supabase")
PROJECT = "rls-proof-rag-leaky"
PORTS = (54321, 54322, 54329)   # API, database, pooler: shared with the developer's own stack
EXCLUDE = "realtime,storage-api,imgproxy,mailpit,postgres-meta,studio,logflare,vector"
EDGE_FINDING = "F-EDGE-SERVICE-KEY"
POOL_FINDING = "F-CLAIMS-BLEED"
POOLER_DSN = "host=127.0.0.1 port=54329 user=postgres.pooler-dev password=postgres dbname=postgres"
POOL_ROUNDS = 50
SESSION_POOL_SIZE = 2   # session mode refuses every client at 0 (docs/repro.md, Week 6 facts F-a)
POOLER_WAIT_S = 60      # Supavisor accepts clients some seconds after `start` returns
SMOKE = ("F01", "F02", "F06", "F07")
PROBES_PER_PATH = int(os.environ.get("PROBES", "300"))
EXIT_ORDER = [EXIT_CLEAN, EXIT_INVALID, EXIT_LEAK]   # later = worse: a wrong leak/clean result beats invalid
# selftest.check errors that come from probes that were invalid, short or not sent, not from a wrong verdict
INVALID_ERROR = re.compile(r"invalid probe\(s\)$|exit 3\b|^no valid probe on its own path|^no cell on any of its transports")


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


def set_pool_mode(work: Path, mode: str) -> None:
    config = work / "supabase" / "config.jsonc"
    text = _replace_once(r'"pool_mode": "\w+"', f'"pool_mode": "{mode}"', config.read_text(encoding="utf-8"))
    if mode == "session":
        text = _replace_once(r'("default_pool_size": )\d+', rf"\g<1>{SESSION_POOL_SIZE}", text)
    config.write_text(text, encoding="utf-8")


def pooler_connect() -> psycopg.Connection:
    """A Supavisor client; retried for up to POOLER_WAIT_S while the pooler starts, then the error is raised."""
    check_target(POOLER_DSN)
    deadline = time.monotonic() + POOLER_WAIT_S
    while True:
        try:
            # prepare_threshold=None: prepared statements do not survive a transaction pooler.
            return psycopg.connect(POOLER_DSN, autocommit=True, prepare_threshold=None)
        except psycopg.OperationalError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(2)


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


def prepare(work: Path, dsn: str, sql: Path | None, auth: tuple[str, str, str] | None = None) -> Truth:
    """Reset the scratch database to the fixed schema plus one form's SQL, then seed it.

    auth = (API URL, service key, password): the reset clears Auth users, so they are made again through
    Auth before the seed (the seed writes their auth.users rows; Auth answers 500 on an existing id).
    """
    check_target(dsn)   # before the reset: never write to a database that is not local (CLAUDE.md §2.7)
    _cli(work, "db", "reset")
    if auth:
        create_users(*auth)
    with psycopg.connect(dsn, autocommit=True) as conn:
        for path in (ROOT / "baselines" / "overlay.sql", ROOT / "db" / "01_verifier_owner.sql", *([sql] if sql else [])):
            conn.execute(path.read_text(encoding="utf-8"))
        truth = seed(conn)
        delete_document(conn, truth, M.deleted_doc())
    return truth


def stack_forms(stack_set: str) -> list[str]:
    if stack_set == "smoke":
        return [f for s in SMOKE for f in (s, f"{s}-twin")]
    if stack_set != "all":
        raise ValueError(f"STACK_SET must be smoke or all, not {stack_set!r}")
    return [f for f, form in M.forms().items() if set(form.transports) & set(M.STACK_TRANSPORTS)]


def run_forms(env: dict[str, str], work: Path, forms: list[str], transports: list[str], out: Path,
              password: str) -> dict[str, dict[str, Any]]:
    from rlsproof.run import run_on
    api, anon, dsn = env["API_URL"], env["ANON_KEY"], env["DB_URL"]
    check_target(dsn)
    check_target(POOLER_DSN)
    reports: dict[str, dict[str, Any]] = {}
    for variant in ["fixed", *forms]:
        form = None if variant == "fixed" else M.forms()[variant]
        truth = prepare(work, dsn, form.sql if form else None, (api, env["SERVICE_ROLE_KEY"], password))
        settings = {**probes.FIXED_APP, **(form.settings if form else {})}
        with psycopg.connect(dsn, autocommit=True) as conn, pooler_connect() as pooled:
            ts: list[Transport] = []
            if "postgrest" in transports:   # signed in per variant: tokens expire after about an hour
                tokens = {u: sign_in(api, anon, u, password) for u in ("A", "A2", "B", "revoked")}
                ts.append(PostgrestTransport(api, anon, tokens, conn, password))
            ts += [SqlTransport(name, pooled, None) for name in transports if name.startswith("supavisor")]
            reports[variant] = run_on(variant, conn, None, truth, settings, ts, PROBES_PER_PATH, False, out, git_sha())
    return reports


def form_verdict(reports: dict[str, dict[str, Any]]) -> int:
    """Each form against the manifest, as the self-test judges it, on the stack transports it ran."""
    from leakyrag.selftest import check
    worst = EXIT_CLEAN
    for key, report in reports.items():
        variant = key.split("@")[0]
        if variant == "fixed":
            errors = [] if exit_code(report) == EXIT_CLEAN else [f"fixed exit {exit_code(report)}"]
        else:
            errors = check(M.forms()[variant], report)
        if errors:
            print(f"FAIL {key}: " + "; ".join(errors))
            only_invalid = all(INVALID_ERROR.search(e) for e in errors)
            worst = max(worst, EXIT_INVALID if only_invalid else EXIT_LEAK, key=EXIT_ORDER.index)
    return worst


def stack_tests(env: dict[str, str], work: Path, password: str, pooler: str, select: str, expected: int) -> int:
    """The stack tests in tests/test_stack.py, on this stack with the fixed schema. Keys go by env only.

    Exit 0 only when `expected` tests passed: a skip is not a pass. A pytest error (not a test failure) raises.
    """
    prepare(work, env["DB_URL"], None, (env["API_URL"], env["SERVICE_ROLE_KEY"], password))
    test_env = {**os.environ, "STACK_API_URL": env["API_URL"], "STACK_ANON_KEY": env["ANON_KEY"],
                "STACK_DB_URL": env["DB_URL"], "STACK_PASSWORD": password, "STACK_POOLER": pooler,
                "STACK_REQUIRED": "1"}
    with tempfile.TemporaryDirectory(prefix="stack-tests-") as tmp:
        xml = Path(tmp) / "junit.xml"
        r = subprocess.run([sys.executable, "-m", "pytest", str(ROOT / "tests" / "test_stack.py"), "-q", "-rA",
                            "--tb=short", "-p", "no:cacheprovider", f"--junitxml={xml}", "-k", select],
                           env=test_env, cwd=ROOT, check=False)
        if r.returncode not in (0, 1):
            raise RuntimeError(f"stack tests on {pooler}: pytest exit {r.returncode}")
        suites = list(ET.parse(xml).getroot().iter("testsuite"))
    passed = sum(int(t.get("tests", 0)) - int(t.get("failures", 0)) - int(t.get("errors", 0))
                 - int(t.get("skipped", 0)) for t in suites)
    if r.returncode or passed != expected:
        print(f"FAIL stack tests on {pooler}: pytest exit {r.returncode}, {passed} passed, expected {expected}")
        return EXIT_LEAK
    return EXIT_CLEAN


def out_folder(stack_set: str) -> str:
    return "stack-smoke" if stack_set == "smoke" else "stack"   # a full run does not overwrite smoke evidence


def write_evidence(out: Path, record: dict[str, Any], checks: list[Check], code: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "env.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    (out / "stack.json").write_text(json.dumps({"exit": code, "checks": [asdict(c) for c in checks]}, indent=2),
                                    encoding="utf-8")
    (out / "stack.md").write_text(render(checks), encoding="utf-8")


def _start(work: Path) -> list[str]:
    _cli(work, "start", "-x", EXCLUDE)
    started = images()
    if not started:
        raise RuntimeError(f"no {PROJECT} container is running after start: refusing to seed another project")
    return started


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
    stack_set = os.environ.get("STACK_SET", "all")
    forms = stack_forms(stack_set)
    out = results_dir(ROOT, dt.date.today(), git_sha()) / out_folder(stack_set)
    version = subprocess.run([CLI, "--version"], check=True, capture_output=True, text=True).stdout.strip()
    password = secrets.token_hex(16)
    with tempfile.TemporaryDirectory(prefix="leakyrag-stack-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        scratch_project(work)
        try:
            started = _start(work)
            env = status(work)
            checks, record = run_checks(env)                           # F04, F05 as before
            record |= {"images": started, "supabase_cli": version, "stack_set": stack_set,
                       "probes_per_path": PROBES_PER_PATH,
                       "pooler": {"tx": "transaction mode, default_pool_size 0",
                                  "session": f"session mode, default_pool_size {SESSION_POOL_SIZE}"}}
            write_evidence(out, record, checks, verdict(checks))      # kept if a later step crashes
            # postgrest control, supavisor-tx control, forge restore
            tests = [stack_tests(env, work, password, "supavisor-tx", "forge_block or own_canary", 3)]
            tx = run_forms(env, work, forms, ["postgrest", "supavisor-tx"], out / "tx", password)
        finally:
            _cli(work, "stop", "--project-id", PROJECT, "--no-backup")
        set_pool_mode(work, "session")
        try:
            _start(work)
            env = status(work)
            # postgrest control, supavisor-session control
            tests.append(stack_tests(env, work, password, "supavisor-session", "own_canary", 2))
            session = run_forms(env, work, forms, ["supavisor-session"], out / "session", password)
        finally:
            _cli(work, "stop", "--project-id", PROJECT, "--no-backup")
    code = max(verdict(checks), *tests, form_verdict({**{f"{k}@tx": v for k, v in tx.items()},
                                                      **{f"{k}@session": v for k, v in session.items()}}),
               key=EXIT_ORDER.index)
    write_evidence(out, record, checks, code)
    print(render(checks) + f"wrote {out}")
    return code

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - every crash maps to exit 4, traceback printed
        traceback.print_exc()
        sys.exit(EXIT_CRASH)
