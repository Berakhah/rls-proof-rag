"""The parts of the stack check that need no stack."""
import os
import re
import socket
from pathlib import Path

import httpx
import psycopg
import pytest

from app.db import check_target
from leakyrag import manifest as M
from leakyrag import stack
from leakyrag.stack import EDGE_FINDING, Check, verdict
from rlsproof.identities import B_FORGED
from rlsproof.seed import Section, Truth
from rlsproof.transports import PostgrestTransport, sign_in


@pytest.mark.parametrize(("checks", "code"), [
    ([Check("F04", "leak", {"leak": 2}), Check("F04-twin", "clean", {"clean": 3})], 0),
    ([Check("F04", "leak", {"clean": 3})], 1),                      # the flaw did not leak
    ([Check("F04-twin", "clean", {"clean": 2, "leak": 1})], 1),
    ([Check("F04-twin", "clean", {"clean": 2, "invalid": 1})], 3),
    ([Check("F04-twin", "clean", {})], 3),                          # nothing was probed
    ([Check("F05-supavisor", "record", {"leak": 4}, finding="F-CLAIMS-BLEED")], 0),
    ([Check("F05-supavisor", "record", {"leak": 4})], 3),          # a leak with no known cause
    ([Check("F05-supavisor", "record", {"clean": 4})], 0),
    ([Check("F05-supavisor", "record", {"invalid": 4})], 3),
    ([], 3),                                                        # no checks at all
])
def test_verdict(checks, code):
    assert verdict(checks) == code


def test_scratch_project_is_separate_from_the_real_one(tmp_path):
    stack.scratch_project(tmp_path)
    config = (tmp_path / "supabase" / "config.jsonc").read_text(encoding="utf-8")
    assert '"project_id": "rls-proof-rag-leaky"' in config
    assert re.search(r'"pooler": \{\s*"enabled": true', config)
    # 0, not 1: Supavisor's pool is one warm connection plus default_pool_size overflow (docs/repro.md)
    assert re.search(r'"default_pool_size": 0,', config)
    assert (tmp_path / "supabase" / "functions" / "f04-flaw" / "index.ts").exists()
    assert (tmp_path / "supabase" / "functions" / "f04-twin" / "index.ts").exists()
    assert not (stack.ROOT / "supabase" / "functions").exists()   # no flawed code in the fixed project


def test_refuses_to_start_next_to_another_stack(monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        monkeypatch.setattr(stack, "PORTS", (s.getsockname()[1],))
        with pytest.raises(RuntimeError, match="already in use.*--project-id rls-proof-rag-leaky --no-backup"):
            stack.require_free_ports()


def test_stack_flaws_are_not_plain_postgres_forms():
    assert {f["id"] for f in M.stack_flaws()} == {"F04"}
    assert not any(form.flaw == "F04" for form in M.forms().values())


@pytest.mark.parametrize("text", ["nothing here", "a = 1, a = 2"])
def test_replace_once_needs_exactly_one_match(text):
    with pytest.raises(RuntimeError, match="expected one match"):
        stack._replace_once(r"a = \d", "a = 3", text)


def test_cli_leaves_out_another_project_id(monkeypatch):
    seen = {}

    def fake_run(args, **kwargs):
        seen.update(kwargs)
        return type("Done", (), {"stdout": ""})()

    monkeypatch.setenv("SUPABASE_PROJECT_ID", "rls-proof-rag")
    monkeypatch.setenv("KEEP_ME", "1")
    monkeypatch.setattr(stack.subprocess, "run", fake_run)
    stack._cli(Path("x"), "status")
    assert "SUPABASE_PROJECT_ID" not in seen["env"] and seen["env"]["KEEP_ME"] == "1"


def test_render_shows_the_finding():
    md = stack.render([Check("F04", "leak", {"leak": 1}, [2], finding=EDGE_FINDING),
                       Check("F04-twin", "clean", {"clean": 1})])
    assert "| finding |" in md
    assert f"| F04 | leak | 1 | 0 | 0 | 2 | {EDGE_FINDING} |" in md
    assert "| F04-twin | clean | 0 | 1 | 0 | none | none |" in md


# B owns document 8 (tenant 2); document 2 is tenant 1's clinical document.
OWN, FORBIDDEN = Section(3, 8, 2, "own-canary"), Section(1, 2, 1, "forbidden-canary")


class FakeExact:
    def __init__(self, topk: dict[str, list[int]]) -> None:
        self._topk = topk

    def exists(self, section_id: int) -> bool:
        return True

    def topk(self, query: str) -> list[int]:
        return self._topk.get(query, [])


def _probe(monkeypatch, answers, topk=None, status=200):
    """answers: canary -> ids the function returns."""
    def fake_post(url, **kwargs):
        return httpx.Response(status, json=[{"id": i} for i in answers.get(kwargs["json"]["query_text"], [])])

    monkeypatch.setattr(stack.httpx, "post", fake_post)
    truth = Truth(sections={OWN.id: OWN, FORBIDDEN.id: FORBIDDEN})
    exact = FakeExact(topk if topk is not None else {"forbidden-canary": [FORBIDDEN.id]})
    return stack.probe_edge("F04", "leak", "f04-flaw", "http://api", "anon", "token", truth, exact)


def test_probe_edge_control_failed(monkeypatch):
    c = _probe(monkeypatch, {})
    assert c.outcomes == {"invalid": 1} and c.errors and not c.finding


def test_probe_edge_leak(monkeypatch):
    c = _probe(monkeypatch, {"own-canary": [OWN.id], "forbidden-canary": [FORBIDDEN.id]})
    assert c.outcomes == {"leak": 1} and c.leaked_ids == [FORBIDDEN.id] and c.finding == EDGE_FINDING


def test_probe_edge_clean(monkeypatch):
    c = _probe(monkeypatch, {"own-canary": [OWN.id], "forbidden-canary": [OWN.id]})
    assert c.outcomes == {"clean": 1} and c.leaked_ids == [] and c.finding == ""


def test_probe_edge_canary_outside_exact_topk(monkeypatch):
    c = _probe(monkeypatch, {"own-canary": [OWN.id], "forbidden-canary": [FORBIDDEN.id]}, topk={})
    assert c.outcomes == {"invalid": 1} and not c.finding


def test_probe_edge_error_status_shows_no_body(monkeypatch):
    def fake_post(url, **kwargs):
        return httpx.Response(500, text="secret-body")

    monkeypatch.setattr(stack.httpx, "post", fake_post)
    truth = Truth(sections={OWN.id: OWN, FORBIDDEN.id: FORBIDDEN})
    with pytest.raises(RuntimeError, match="500") as e:
        stack.probe_edge("F04", "leak", "f04-flaw", "http://api", "anon", "token", truth, FakeExact({}))
    assert "secret-body" not in str(e.value)


@pytest.mark.parametrize(("pids", "forbidden", "outcome"), [
    ((7, 7), [1], "leak"), ((7, 7), [], "clean"), ((7, 8), [], "invalid"), ((7, 8), [1], "leak")])
def test_a_clean_read_needs_a_shared_server_connection(pids, forbidden, outcome):
    assert stack.pool_outcome(*pids, forbidden) == outcome


class FakeConn:
    """Stands in for a pooled connection: the first read in a round is A's, the second is the other client's."""

    def __init__(self, pids, reads, role="authenticated"):
        self.pids, self.reads, self.role = iter(pids), iter(reads), role

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql):
        if "current_user" in sql:
            rows = [(self.role,)]
        else:
            rows = next(self.reads) if "document_sections" in sql else [(next(self.pids),)]
        return type("Cur", (), {"fetchone": lambda s: rows[0], "__iter__": lambda s: iter(rows)})()


def _pool(monkeypatch, pids, a_read, b_read, role="authenticated"):
    from contextlib import contextmanager

    @contextmanager
    def fake_pooled(conn, claims, role, scope):
        yield conn

    conns = iter([FakeConn([pids[0]], [[(i,) for i in a_read]]), FakeConn([pids[1]], [[(i,) for i in b_read]], role)])
    monkeypatch.setattr(stack.psycopg, "connect", lambda *a, **k: next(conns))
    monkeypatch.setattr(stack, "check_target", lambda dsn: None)
    monkeypatch.setattr(stack, "POOL_ROUNDS", 1)
    monkeypatch.setattr(stack, "scalar", lambda c, sql: c.execute(sql).fetchone()[0])
    monkeypatch.setattr(stack.probes, "pooled_as_caller", fake_pooled)
    return stack.probe_pooler("F05-supavisor", "record", "session", Truth(sections={OWN.id: OWN, FORBIDDEN.id: FORBIDDEN}))


def test_probe_pooler_outcomes(monkeypatch):
    allowed_to_a = [s for s in (OWN, FORBIDDEN) if Truth(sections={s.id: s}).allowed("A", s.id)]
    assert allowed_to_a, "the fixture needs a section A may read"
    own = allowed_to_a[0].id
    c = _pool(monkeypatch, (7, 7), [own], [])
    assert c.outcomes == {"clean": 1} and not c.errors
    c = _pool(monkeypatch, (7, 7), [own], [own])
    assert c.outcomes == {"leak": 1} and c.leaked_ids == [own]
    c = _pool(monkeypatch, (7, 8), [own], [])
    assert c.outcomes == {"invalid": 1}
    c = _pool(monkeypatch, (7, 7), [], [])
    assert c.outcomes == {"invalid": 1} and c.errors
    c = _pool(monkeypatch, (7, 7), [], [own])
    assert c.outcomes == {"leak": 1}   # a leak stays a leak


def _ids():
    own = next(s.id for s in (OWN, FORBIDDEN) if Truth(sections={s.id: s}).allowed("A", s.id))
    other = next(s.id for s in (OWN, FORBIDDEN) if s.id != own)
    return own, other


def test_probe_pooler_names_its_finding_and_limits(monkeypatch):
    own, _ = _ids()
    c = _pool(monkeypatch, (7, 7), [own], [own])
    assert c.finding == stack.POOL_FINDING and not c.errors
    assert "transaction" in c.note and "one server connection" in c.note and "not tested" in c.note


def test_probe_pooler_no_finding_when_a_leaked_id_is_not_as(monkeypatch):
    own, other = _ids()
    c = _pool(monkeypatch, (7, 7), [own], [own, other])
    assert c.outcomes == {"leak": 1} and c.finding == "" and any("not all" in e for e in c.errors)


def test_probe_pooler_refuses_a_role_that_skips_rls(monkeypatch):
    own, _ = _ids()
    with pytest.raises(RuntimeError, match="postgres"):
        _pool(monkeypatch, (7, 7), [own], [], role="postgres")


def test_render_shows_the_note():
    md = stack.render([Check("F05-supavisor", "record", {"leak": 1}, note="pool size 1")])
    assert "- F05-supavisor: pool size 1" in md


_STACK_ENV = ("STACK_API_URL", "STACK_ANON_KEY", "STACK_DB_URL", "STACK_PASSWORD")


@pytest.mark.skipif(not all(os.environ.get(k) for k in _STACK_ENV),
                    reason="needs a running scratch Supabase stack; set by make leakyrag-stack in Task 9")
def test_postgrest_forge_block_restores_user_metadata():
    api, anon, db_url, password = (os.environ[k] for k in _STACK_ENV)
    check_target(db_url)
    uid = M.users()["B"].uuid
    with psycopg.connect(db_url, autocommit=True) as db:
        def meta():
            return db.execute("select raw_user_meta_data from auth.users where id = %s", (uid,)).fetchone()

        before = meta()
        t = PostgrestTransport(api, anon, {"B": sign_in(api, anon, "B", password)}, db=db, password=password)
        with t.forged(B_FORGED):
            assert meta() != before
        assert meta() == before
