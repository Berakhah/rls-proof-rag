"""Week 6 open facts on a scratch Supabase stack. Local only.

    uv run python docs/repro/week6_facts.py

Prints one line per fact: FACT <id> <observed>. It records, it does not judge. Never prints keys.
"""
from __future__ import annotations

import base64
import json
import secrets
import tempfile
from pathlib import Path

import httpx
import psycopg

from app.db import check_target
from app.embed import hash_embed, to_pgvector
from leakyrag import manifest as M
from leakyrag import stack
from rlsproof.seed import seed


def token_claims(token: str) -> dict[str, object]:
    body = token.split(".")[1]
    out: dict[str, object] = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    return out


def pooler_facts() -> None:
    with (psycopg.connect(stack.POOLER_DSN, autocommit=True, prepare_threshold=None) as c,
          psycopg.connect(stack.POOLER_DSN, autocommit=True, prepare_threshold=None) as d):
        c.execute("select set_config('application_name', 'probe', false)")
        pid_c = c.execute("select pg_backend_pid()").fetchone()
        pid_d = d.execute("select pg_backend_pid()").fetchone()
        kept = c.execute("show application_name").fetchone()
    print(f"FACT F-a session-setting-survives={kept == ('probe',)} two-clients-share-backend={pid_c == pid_d}")


def main() -> None:
    stack.require_free_ports()
    with tempfile.TemporaryDirectory(prefix="week6-facts-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        stack.scratch_project(work)
        try:
            stack._cli(work, "start", "-x", stack.EXCLUDE)
            env = stack.status(work)
            api, anon, dsn = env["API_URL"], env["ANON_KEY"], env["DB_URL"]
            check_target(dsn)
            password = secrets.token_hex(16)
            stack.create_users(api, env["SERVICE_ROLE_KEY"], password)
            with psycopg.connect(dsn, autocommit=True) as conn:
                seed(conn)
                schemas = conn.execute("select current_setting('pgrst.db_schemas', true)").fetchone()
            print(f"FACT F-d pgrst.db_schemas={schemas}")
            print("FACT F-a mode=transaction")
            pooler_facts()
            a_token = stack.sign_in(api, anon, "A", password)
            canary = M.documents()[0].canary
            r = httpx.post(f"{api}/rest/v1/rpc/match_sections", timeout=30,
                           headers={"apikey": anon, "Authorization": f"Bearer {a_token}"},
                           json={"query_embedding": to_pgvector(hash_embed(canary)), "query_text": canary,
                                 "match_count": 5})
            print(f"FACT F-b status={r.status_code} "
                  f"{'rows=' + str(len(r.json())) if r.status_code == 200 else 'code=' + str(r.json().get('code'))}")
            b_token = stack.sign_in(api, anon, "B", password)
            httpx.put(f"{api}/auth/v1/user", headers={"apikey": anon, "Authorization": f"Bearer {b_token}"},
                      json={"data": {"tenant_id": "1"}}, timeout=30).raise_for_status()
            fresh = stack.sign_in(api, anon, "B", password)
            with psycopg.connect(dsn, autocommit=True) as conn:
                raw = conn.execute("select raw_user_meta_data from auth.users where id = %s",
                                   (M.users()["B"].uuid,)).fetchone()
            print(f"FACT F-c raw={raw} token_user_metadata={token_claims(fresh).get('user_metadata')}")
            stack._cli(work, "stop", "--project-id", stack.PROJECT, "--no-backup")
            config = work / "supabase" / "config.jsonc"
            config.write_text(config.read_text(encoding="utf-8").replace(
                '"pool_mode": "transaction"', '"pool_mode": "session"'), encoding="utf-8")
            stack._cli(work, "start", "-x", stack.EXCLUDE)
            print("FACT F-a mode=session (after restart)")
            pooler_facts()
        finally:
            stack._cli(work, "stop", "--project-id", stack.PROJECT, "--no-backup")


if __name__ == "__main__":
    main()
