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
from rlsproof.discover import discover, fill_args
from rlsproof.identities import B_FORGED, IDENTITIES
from rlsproof.seed import Section, Truth
from rlsproof.transports import PostgrestTransport, SqlTransport, sign_in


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
    assert (tmp_path / "supabase" / "functions" / "search" / "index.ts").exists()
    assert not (stack.ROOT / "supabase" / "functions" / "f04-flaw").exists()   # no flawed code in the fixed project


def test_refuses_to_start_next_to_another_stack(monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        monkeypatch.setattr(stack, "PORTS", (s.getsockname()[1],))
        with pytest.raises(RuntimeError, match="already in use.*--project-id rls-proof-rag-leaky --no-backup"):
            stack.require_free_ports()


def test_f04_edge_forms():
    forms = M.edge_forms()
    assert set(forms) == {"F04", "F04-twin"}
    assert forms["F04"].settings == {"edge_function": "f04-flaw"} and forms["F04"].findings == {"F-EDGE-SERVICE-KEY"}
    assert forms["F04-twin"].settings == {"edge_function": "search"} and forms["F04-twin"].twin
    assert all(f.transports == ("edge",) and f.path == "edge:search" and f.sql is None for f in forms.values())


def test_scratch_project_serves_search_and_the_flaw(tmp_path):
    stack.scratch_project(tmp_path)
    functions = tmp_path / "supabase" / "functions"
    assert sorted(p.name for p in functions.iterdir()) == ["f04-flaw", "search"]
    assert "SERVICE_ROLE" in (functions / "f04-flaw" / "index.ts").read_text(encoding="utf-8")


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


def test_smoke_set_is_four_flaws_with_twins():
    assert stack.stack_forms("smoke") == ["F01", "F01-twin", "F02", "F02-twin",
                                          "F06", "F06-twin", "F07", "F07-twin"]


def test_all_set_is_every_form_with_a_stack_transport():
    want = {f for f, form in M.forms().items() if set(form.transports) & set(M.STACK_TRANSPORTS)}
    assert set(stack.stack_forms("all")) == want


def test_stack_set_must_be_known():
    with pytest.raises(ValueError, match="smoke or all"):
        stack.stack_forms("some")


def test_set_pool_mode_rewrites_one_line(tmp_path):
    stack.scratch_project(tmp_path)
    stack.set_pool_mode(tmp_path, "session")
    config = (tmp_path / "supabase" / "config.jsonc").read_text(encoding="utf-8")
    assert '"pool_mode": "session"' in config
    # session mode refuses every client at pool size 0 (docs/repro.md, Week 6 facts F-a)
    assert f'"default_pool_size": {stack.SESSION_POOL_SIZE},' in config and stack.SESSION_POOL_SIZE >= 1


def test_transaction_mode_keeps_one_server_connection(tmp_path):
    stack.scratch_project(tmp_path)
    stack.set_pool_mode(tmp_path, "transaction")
    config = (tmp_path / "supabase" / "config.jsonc").read_text(encoding="utf-8")
    assert '"pool_mode": "transaction"' in config and '"default_pool_size": 0,' in config


def test_baselines_use_the_shared_prepare():
    from baselines import run as b
    assert b.prepare is stack.prepare


def test_pooler_connect_gives_up_after_its_bound(monkeypatch):
    calls = []

    def refuse(*a, **k):
        calls.append(1)
        raise psycopg.OperationalError("EMAXCONNSESSION")

    clock = iter(range(0, 1000, 10))
    monkeypatch.setattr(stack.psycopg, "connect", refuse)
    monkeypatch.setattr(stack.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(stack.time, "sleep", lambda s: None)
    with pytest.raises(psycopg.OperationalError):
        stack.pooler_connect()
    assert 1 < len(calls) <= stack.POOLER_WAIT_S // 10 + 2


def test_prepare_checks_the_target_before_touching_the_database(monkeypatch):
    def reached(*a, **k):
        raise AssertionError("prepare touched the database before check_target")

    monkeypatch.setattr(stack, "_cli", reached)
    monkeypatch.setattr(stack.psycopg, "connect", reached)
    monkeypatch.delenv("ALLOWED_TARGETS", raising=False)
    with pytest.raises(RuntimeError, match="non-local"):
        stack.prepare(Path("x"), "host=db.example.com port=5432 user=postgres dbname=postgres", None)


def _report(invalid=0, leak=0, clean=1, findings=(), transport="postgrest", path=None):
    return {"findings": [{"id": f} for f in findings], "static_findings": [], "invalid": invalid, "probe_leaks": leak,
            "probe_matrix": [{"path": path, "transport": transport, "skipped": False,
                              "outcomes": {"leak": leak, "clean": clean}}]}


def _twin():
    return next(f for f in M.forms().values() if f.twin and "postgrest" in f.transports and not f.static)


def test_form_verdict_a_leaking_twin_is_a_leak_even_with_invalid_probes():
    twin = _twin()
    assert stack.form_verdict({f"{twin.id}@tx": _report(invalid=1, leak=1, findings=["F-RPC-BYPASS"],
                                                       path=twin.path)}) == stack.EXIT_LEAK


def test_form_verdict_only_invalid_probes_is_invalid():
    twin = _twin()
    assert stack.form_verdict({f"{twin.id}@tx": _report(invalid=1, path=twin.path)}) == stack.EXIT_INVALID
    assert stack.form_verdict({f"{twin.id}@tx": _report(path=twin.path)}) == stack.EXIT_CLEAN


def _fake_pytest(monkeypatch, code, tests, failures=0, skipped=0):
    monkeypatch.setattr(stack, "prepare", lambda *a, **k: None)
    seen = {}

    def fake_run(args, **kwargs):
        seen["env"] = kwargs["env"]
        xml = next(a.split("=", 1)[1] for a in args if a.startswith("--junitxml="))
        Path(xml).write_text(f'<testsuites><testsuite tests="{tests}" failures="{failures}" errors="0" '
                             f'skipped="{skipped}"/></testsuites>', encoding="utf-8")
        return type("Done", (), {"returncode": code})()

    monkeypatch.setattr(stack.subprocess, "run", fake_run)
    env = {"API_URL": "a", "ANON_KEY": "k", "DB_URL": "d", "SERVICE_ROLE_KEY": "s"}
    return lambda expected: (stack.stack_tests(env, Path("x"), "pw", "supavisor-tx", "sel", expected), seen)


@pytest.mark.parametrize(("code", "tests", "failures", "skipped", "want"), [
    (0, 4, 0, 1, 0),        # 3 passed, the other pool mode's param skipped
    (0, 4, 0, 2, 1),        # a skipped control is not a pass
    (1, 4, 1, 0, 1),        # a failed test
])
def test_stack_tests_need_the_expected_passes(monkeypatch, code, tests, failures, skipped, want):
    code_, seen = _fake_pytest(monkeypatch, code, tests, failures, skipped)(3)
    assert code_ == want and seen["env"]["STACK_REQUIRED"] == "1"


@pytest.mark.parametrize("code", [2, 3, 4, 5])
def test_stack_tests_crash_on_a_pytest_error(monkeypatch, code):
    with pytest.raises(RuntimeError, match=f"pytest exit {code}"):
        _fake_pytest(monkeypatch, code, 0)(3)


def test_smoke_results_go_to_their_own_folder():
    assert stack.out_folder("smoke") == "stack-smoke" and stack.out_folder("all") == "stack"


_STACK_ENV = ("STACK_API_URL", "STACK_ANON_KEY", "STACK_DB_URL", "STACK_PASSWORD")
# make leakyrag-stack sets STACK_REQUIRED: there a missing variable fails instead of skipping
_needs_stack = pytest.mark.skipif(not all(os.environ.get(k) for k in _STACK_ENV) and not os.environ.get("STACK_REQUIRED"),
                                  reason="needs a running scratch Supabase stack; set by make leakyrag-stack")


def _stack_env() -> list[str]:
    missing = [k for k in _STACK_ENV if not os.environ.get(k)]
    if missing:
        pytest.fail(f"STACK_REQUIRED is set but {missing} are not")
    return [os.environ[k] for k in _STACK_ENV]


@_needs_stack
@pytest.mark.parametrize("transport", M.STACK_TRANSPORTS)
def test_a_reads_own_canary_on_each_stack_transport(transport):
    """Spec test 8: the control that identities took effect. The stack runs one pool mode at a time."""
    if transport.startswith("supavisor") and transport != os.environ.get("STACK_POOLER"):
        pytest.skip(f"this stack start runs {os.environ.get('STACK_POOLER')}")
    api, anon, db_url, password = _stack_env()
    check_target(db_url)
    doc = next(d for d in M.documents() if d.owner == "A" and d.id != M.deleted_doc())
    with psycopg.connect(db_url, autocommit=True) as db:
        sid = db.execute("select id from public.document_sections where document_id = %s and content like %s",
                         (doc.id, f"Canary {doc.canary}.%")).fetchone()[0]
        truth = Truth(sections={sid: Section(sid, doc.id, doc.tenant, doc.canary)})
        path = next(p for p in discover(db).paths if p.name == "rpc:public.match_sections")
    args = fill_args(path, truth, sid, 10)
    if transport == "postgrest":
        t = PostgrestTransport(api, anon, {"A": sign_in(api, anon, "A", password)}, db=None, password=password)
        rows = t.call(IDENTITIES["A"], path, args)
    else:
        with stack.pooler_connect() as pooled:
            rows = SqlTransport(transport, pooled, None).call(IDENTITIES["A"], path, args)
    # by id, not by the canary in the text: ids_in_rows counts an id only when it is a JSON number
    assert sid in {r["id"] for r in rows if isinstance(r["id"], int)}


@_needs_stack
def test_postgrest_forge_block_restores_user_metadata():
    api, anon, db_url, password = _stack_env()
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
