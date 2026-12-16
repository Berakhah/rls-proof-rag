"""F05 through Supavisor: why one round in a CI run went "invalid", and the pool size that stops it.

    POOL=1 CPUS=0.05 uv run python docs/repro/05_f05_pool_race.py 10 pool1.jsonl
    CPUS=0.05 uv run python docs/repro/05_f05_pool_race.py 50 pool0.jsonl

Starts the scratch stack of leakyrag/stack.py once (needs its ports free), seeds it, then:
1. overlap: client A holds a transaction open while client B asks for a backend. Prints
   (A's pid, B's pid while A holds it or 'blocked', B's pid after A commits).
2. ITER iterations of the sequence `make leakyrag-stack` runs: the twin (claims scope local), then the
   flaw (scope session), POOL_ROUNDS rounds each, on two fresh pooler clients, judged like
   stack.probe_pooler. Every round goes to the JSONL file with both backend pids.
POOL overrides the scratch default_pool_size; CPUS throttles the Supavisor container (a slow CI runner).
Local stack only; it is stopped with --no-backup at the end.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import IO, Any

import psycopg

from app.db import scalar
from leakyrag import manifest as M
from leakyrag import stack as S
from rlsproof import probes
from rlsproof.seed import Truth, claims_for, delete_document, seed


def _client() -> psycopg.Connection[Any]:
    return psycopg.connect(S.POOLER_DSN, autocommit=True, prepare_threshold=None)


def rounds(scope: str, truth: Truth, it: int, out: IO[str]) -> dict[str, int]:
    a_ids = {i for i in truth.sections if truth.allowed("A", i)}
    tally: dict[str, int] = {}
    with _client() as a, _client() as b:
        for r in range(S.POOL_ROUNDS):
            with probes.pooled_as_caller(a, claims_for("A"), "authenticated", scope) as c:
                pid_a = scalar(c, "select pg_backend_pid()")
                S._need_authenticated(c)
                control = bool(a_ids & {x[0] for x in c.execute("select id from public.document_sections")})
            with probes.pooled_as_caller(b, None, "authenticated", scope) as c:
                pid_b = scalar(c, "select pg_backend_pid()")
                S._need_authenticated(c)
                got = [x[0] for x in c.execute("select id from public.document_sections")]
            forbidden = [i for i in got if not truth.allowed(None, i)]
            outcome = S.pool_outcome(pid_a, pid_b, forbidden)
            if not control and outcome != "leak":
                outcome = "invalid"
            tally[outcome] = tally.get(outcome, 0) + 1
            out.write(json.dumps({"it": it, "scope": scope, "round": r, "pid_a": pid_a, "pid_b": pid_b,
                                  "control": control, "forbidden": len(forbidden), "outcome": outcome}) + "\n")
            out.flush()
    return tally


def overlap() -> tuple[Any, Any, Any]:
    res: dict[str, Any] = {}
    with _client() as a, _client() as b:
        with a.transaction():
            pid_a = scalar(a, "select pg_backend_pid()")
            t = threading.Thread(daemon=True, target=lambda: res.setdefault("b", scalar(b, "select pg_backend_pid()")))
            t.start()
            t.join(3)
            during = res.get("b", "blocked")
        t.join(20)
        if t.is_alive():
            raise RuntimeError("B still waiting 20 s after A committed")
        return pid_a, during, res.get("b")


def main(iterations: int, log: Path) -> None:
    S.require_free_ports()
    with tempfile.TemporaryDirectory(prefix="leakyrag-repro-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        S.scratch_project(work)
        if "POOL" in os.environ:
            cfg = work / "supabase" / "config.jsonc"
            cfg.write_text(re.sub(r'("default_pool_size": )\d+', rf'\g<1>{os.environ["POOL"]}',
                                  cfg.read_text(encoding="utf-8")), encoding="utf-8")
        try:
            S._cli(work, "start", "-x", S.EXCLUDE)
            for attempt in range(30):   # start the tenant pool before any throttle
                try:
                    _client().close()
                    print(f"pooler ready after {attempt} failed attempts", flush=True)
                    break
                except psycopg.OperationalError as e:
                    print(f"pooler not ready ({attempt}): {str(e).splitlines()[0]}", flush=True)
                    time.sleep(1)
            else:
                raise RuntimeError("pooler never accepted a connection")
            if "CPUS" in os.environ:
                name = subprocess.run(["docker", "ps", "--filter", "ancestor=ghcr.io/supabase/supavisor:2.10.4",
                                       "--filter", f"name={S.PROJECT}", "--format", "{{.Names}}"],
                                      capture_output=True, text=True, check=True).stdout.split()[0]
                subprocess.run(["docker", "update", "--cpus", os.environ["CPUS"], name], check=True)
                print("throttled", name, "to", os.environ["CPUS"], "cpus", flush=True)
            env = S.status(work)
            S.create_users(env["API_URL"], env["SERVICE_ROLE_KEY"], "pw-" + "x" * 20)
            with psycopg.connect(env["DB_URL"], autocommit=True) as conn:
                truth = seed(conn)
                delete_document(conn, truth, M.deleted_doc())
            for _ in range(3):
                print("overlap (pid_a, pid_b during A's txn, pid_b after):", overlap(), flush=True)
            bad = 0
            with log.open("w", encoding="utf-8") as out:
                for it in range(iterations):
                    t, f = rounds("local", truth, it, out), rounds("session", truth, it, out)
                    bad += (t.get("invalid", 0) + f.get("invalid", 0)) > 0
                    print(f"it {it}: twin {t} flaw {f}", flush=True)
            print(f"iterations with an invalid round: {bad}/{iterations}")
        finally:
            S._cli(work, "stop", "--project-id", S.PROJECT, "--no-backup")


if __name__ == "__main__":
    main(int(sys.argv[1]), Path(sys.argv[2]))
