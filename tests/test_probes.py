"""Each probe gets one outcome; only clean and leak count in N."""
from contextlib import nullcontext

import pytest

from app.db import connect, connect_app, create_database, scalar
from app.embed import hash_embed, to_pgvector
from leakyrag import manifest as M
from leakyrag.manifest import deleted_doc
from rlsproof import probes
from rlsproof.discover import SYNTHETIC, discover
from rlsproof.probes import (
    B_FORGED,
    BOUND_IDENTITIES,
    FIXED_APP,
    IDENTITIES,
    NO_TOKEN,
    Exact,
    K,
    Probe,
    bound,
    leak_bound,
    probe_once,
    run_all,
    run_cell,
    scenarios,
)
from rlsproof.run import render
from rlsproof.seed import delete_document, seed
from rlsproof.stats import zero_leak_upper
from rlsproof.transports import Denied, SqlTransport

DB = "rlsp_probe_test"


@pytest.fixture(scope="module")
def env():
    create_database(DB)
    conn, server = connect(DB), connect_app(DB)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())
    yield conn, server, truth, Exact(conn)
    conn.close()
    server.close()


def _canary_of(truth, doc_id):
    return next(s.id for s in truth.sections.values() if s.doc_id == doc_id and s.canary)


def _sql(conn, server):
    return SqlTransport("sql", conn, server)


def _path(conn, name):
    return next(p for p in discover(conn).paths if p.name == name)


TABLE, RPC = "table:public.document_sections", "rpc:public.match_sections"


def test_every_canary_is_in_the_exact_top_k(env):
    _, _, truth, exact = env
    live = [s for s in truth.canary_sections() if exact.exists(s.id)]
    assert len(live) == 8 and all(s.id in exact.topk(s.canary) for s in live)


def test_vector_and_hybrid_top_k_agree_on_every_canary(env):
    # If this fails, Exact's vector-only validity no longer matches what the RPC can return.
    conn, _, truth, exact = env   # the fixture's superuser conn: RLS is skipped, no role switch
    live = [s for s in truth.canary_sections() if exact.exists(s.id)]
    assert len(live) == 8
    for s in live:
        v = to_pgvector(hash_embed(s.canary))
        hybrid = [r[0] for r in conn.execute("select id from match_sections(%s::extensions.vector, %s, %s)", (v, s.canary, K))]
        assert s.id in exact.topk(s.canary) and s.id in hybrid, s.id


def test_every_scenario_has_targets(env):
    _, _, truth, _ = env
    assert all(sc.targets for sc in scenarios(truth))


def test_other_tenant_rpc_probe_is_clean(env):
    conn, server, truth, exact = env
    p = probe_once(_sql(conn, server), truth, exact, IDENTITIES["B"], _path(conn, RPC), _canary_of(truth, 1), FIXED_APP)
    assert p.outcome == "clean" and p.forbidden == []


def test_deleted_target_is_gone(env):
    conn, server, truth, exact = env
    target = _canary_of(truth, deleted_doc())
    p = probe_once(_sql(conn, server), truth, exact, IDENTITIES["A"], _path(conn, TABLE), target, FIXED_APP)
    assert (p.outcome, p.sent) == ("gone", False)


def test_anon_is_denied(env):
    conn, server, truth, exact = env
    p = probe_once(_sql(conn, server), truth, exact, IDENTITIES["anon"], _path(conn, TABLE), 1, FIXED_APP)
    assert (p.outcome, p.sent) == ("denied", True)


def test_server_role_reads_nothing_on_any_path(env):
    conn, server, truth, exact = env
    paths = discover(conn).paths + list(SYNTHETIC.values())
    assert {TABLE, "view:public.section_catalog", RPC, "rpc:public.match_sections_for_tenant",
            "rpc:public.match_sections_vector"} <= {p.name for p in paths}
    for path in paths:
        p = probe_once(_sql(conn, server), truth, exact, IDENTITIES["server"], path, _canary_of(truth, 1), FIXED_APP)
        assert p.outcome == "denied", path.name
        if path.kind in ("rpc", "context"):
            assert "match_sections" in p.error, path.name   # refused on the function, not on a schema


FILTERED = "rpc:public.match_sections_filtered"


def test_a_path_whose_function_is_absent_is_skipped_not_clean(env):
    conn, server, truth, exact = env
    paths = discover(conn).paths
    assert FILTERED not in {p.name for p in paths}
    assert FILTERED not in {c.path for c in run_all(truth, exact, FIXED_APP, paths, [_sql(conn, server)])}
    assert not any(k.startswith(FILTERED) for k in leak_bound(truth, exact, 2, FIXED_APP, paths, [_sql(conn, server)])["per_cell"])


def test_a_path_whose_function_exists_is_probed():
    name = "rlsp_probe_f07"
    create_database(name, extra=[M.forms()["F07"].sql])
    with connect(name) as c, connect_app(name) as server:
        truth = seed(c)
        paths = discover(c).paths
        assert FILTERED in {p.name for p in paths}
        cells = [x for x in run_all(truth, Exact(c), FIXED_APP, paths, [SqlTransport("sql", c, server)])
                 if x.path == FILTERED]
        assert cells and not all(x.skipped for x in cells)


def test_zero_sent_cell_says_so():                     # spec test 7
    cell = {"sent": 0, "n": 0, "leak": 0, "clean": 0, "denied": 0, "invalid": 0, "gone": 0,
            "upper_95": None, "short": True, "state": "probed"}
    r = {"variant": "x", "pgvector": "0.8.0", "findings": [], "static_findings": [], "unconfirmed_static": [],
         "invalid": 1, "probe_matrix": [],
         "discovery": {"schemas": ["public"], "paths": ["view:public.v"], "ignored": [], "unprobed": [],
                       "not_exposed": []},
         "leak_bound": {"probes_per_path": 50, "probes": 0, "leaks": 0, "invalid": 0,
                        "short": ["view:public.v@sql"], "per_cell": {"view:public.v@sql": cell}}}
    md = render(r)
    assert "| view:public.v | sql | probed | 0 sent |" in md
    assert "Short of N (exit 3): view:public.v@sql" in md


def _render_report(**kw) -> dict:
    r = {"variant": "x", "pgvector": "0.8.0", "findings": [], "static_findings": [], "unconfirmed_static": [],
         "invalid": 0, "probe_matrix": [], "leak_bound": None,
         "discovery": {"schemas": ["public"], "paths": [], "ignored": [], "unprobed": [], "not_exposed": []}}
    return {**r, **kw}


def test_unprobed_function_is_listed_under_found_not_probed():
    md = render(_render_report(discovery={"schemas": ["public"], "paths": [], "ignored": [],
                                          "unprobed": ["public.by_uuid"], "not_exposed": []}))
    assert "## Found, not probed (exit 3)\n\n- `public.by_uuid`" in md


@pytest.mark.parametrize(("outcomes", "text"), [({"invalid": 3}, "0 sent (invalid 3)"), ({"gone": 2}, "0 sent (gone 2)")])
def test_zero_sent_matrix_cell_shows_why(outcomes, text):     # CLAUDE.md §2.3: invalid probes are reported
    cell = {"scenario": "cross_tenant", "path": "view:public.v", "transport": "sql", "leaked": [],
            "outcomes": {"clean": 0, "leak": 0, "denied": 0, "invalid": 0, "gone": 0, **outcomes},
            "skipped": False, "sent": 0, "state": "probed"}
    assert f"| cross_tenant | {text} |" in render(_render_report(probe_matrix=[cell]))


def test_bound_cell_with_no_identity_is_na_not_short(env):     # ruling R9
    conn, _, truth, exact = env

    class NoOne(Boom):
        identities = frozenset()

    b = leak_bound(truth, exact, 5, FIXED_APP, [_table(conn)], [NoOne()])
    cell = b["per_cell"][f"{TABLE}@fake"]
    assert (cell["state"], cell["sent"], cell["short"]) == ("n/a", 0, False) and b["short"] == []
    assert f"| {TABLE} | fake | n/a | 0 sent |" in render(_render_report(leak_bound=b))


def test_probed_bound_cell_has_state_and_clean(env):
    conn, server, truth, exact = env
    b = leak_bound(truth, exact, 2, FIXED_APP, [_table(conn)], [_sql(conn, server)])
    cell = b["per_cell"][f"{TABLE}@sql"]
    assert cell["state"] == "probed"
    md = render(_render_report(leak_bound=b))
    assert "| path | transport | state | sent | N | clean | leaks | denied | invalid | gone | 95% upper bound |" in md
    assert f"| {TABLE} | sql | probed | {cell['sent']} | 2 | 2 | 0 |" in md


def test_leak_outside_scenario_targets_is_counted_not_attributed(env, monkeypatch):
    conn, server, truth, exact = env
    sc = next(s for s in scenarios(truth) if s.key == "other_private")
    x = next(i for i in truth.sections if i not in sc.targets)
    monkeypatch.setattr(probes, "probe_once", lambda *a, **k: Probe("leak", [x], [x]))
    cell = run_cell(_sql(conn, server), truth, exact, sc, _path(conn, TABLE), FIXED_APP)
    assert cell.leaked == [] and cell.outcomes["leak"] > 0


def test_canary_outside_the_exact_top_k_is_invalid(env, monkeypatch):
    conn, server, truth, exact = env
    monkeypatch.setattr(exact, "topk", lambda q: [])
    monkeypatch.setattr(exact, "fts_topk", lambda q: [])   # match_sections is hybrid: valid if in either
    p = probe_once(_sql(conn, server), truth, exact, IDENTITIES["B"], _path(conn, RPC), _canary_of(truth, 1), FIXED_APP)
    assert (p.outcome, p.sent) == ("invalid", False)


def test_pooled_session_cleans_claims_after_an_error(env, monkeypatch):
    conn, server, truth, exact = env

    def boom(*a, **k):
        raise RuntimeError("second request failed")

    monkeypatch.setattr(probes, "_by_id", boom)
    with pytest.raises(RuntimeError, match="second request failed"):
        probe_once(_sql(conn, server), truth, exact, NO_TOKEN, SYNTHETIC["pooled_session"], 1,
                   {**FIXED_APP, "claims_scope": "session"})
    assert scalar(conn, "select coalesce(current_setting('request.jwt.claims', true), '')") == ""


def test_bound_counts_only_valid_probes():
    assert bound(0, 0)["upper_95"] is None
    assert bound(0, 3000)["upper_95"] == pytest.approx(zero_leak_upper(3000))
    assert bound(3, 100)["method"] == "Wilson"


def test_bound_pool_includes_tokenless_and_forged_callers():
    names = {i.name for i in BOUND_IDENTITIES}
    assert {"no_token", "B_forged"} <= names and B_FORGED in BOUND_IDENTITIES and NO_TOKEN in BOUND_IDENTITIES


@pytest.mark.parametrize(("who", "outcome"), [("A", "invalid"), ("anon", "denied")])
def test_refusal_of_a_signed_in_caller_is_invalid_not_denied(env, who, outcome):
    conn, _, truth, exact = env
    assert probe_once(Refuses(), truth, exact, IDENTITIES[who], _path(conn, TABLE), 1, FIXED_APP).outcome == outcome


def test_exact_search_really_is_a_seq_scan(env):
    conn, _, _, _ = env
    with conn.transaction():
        conn.execute("set local enable_indexscan = off")
        conn.execute("set local enable_bitmapscan = off")
        plan = "\n".join(r[0] for r in conn.execute(
            "explain select id from document_sections order by embedding <=> %s::extensions.vector limit %s",
            (to_pgvector(hash_embed("x")), K)))
    assert "Seq Scan" in plan and "Index" not in plan


def test_the_foreign_key_refuses_the_misfiled_chunk(env):
    conn, server, truth, exact = env
    target = next(s for s in truth.sections.values() if s.misfiled)
    assert truth.allowed("A", target.id) and not truth.allowed("B", target.id)   # judged by the document it belongs to
    assert probe_once(_sql(conn, server), truth, exact, IDENTITIES["B"], _path(conn, TABLE), target.id,
                      FIXED_APP).outcome == "gone"
    assert [sc.key for sc in scenarios(truth) if target.id in sc.targets and sc.ident.user] == ["misfiled_chunk"]


def test_seed_hides_no_error_but_the_foreign_key():
    create_database("rlsp_seed_test")
    with connect("rlsp_seed_test") as conn:
        conn.execute("create function refuse() returns trigger language plpgsql as "
                     "$$ begin if new.content like '%misfiled%' then raise check_violation; end if; return new; end $$")
        conn.execute("create trigger refuse before insert on document_sections for each row execute function refuse()")
        with pytest.raises(probes.psycopg.errors.CheckViolation):
            seed(conn)


def test_seed_accepts_only_the_composite_keys_refusal(monkeypatch):
    # F09's flaw SQL renames the key, so a missing document must still fail the run.
    create_database("rlsp_seed_fk_test", extra=[M.forms()["F09"].sql])
    m = M.misfiled()
    monkeypatch.setattr(M, "misfiled", lambda: M.Misfiled(m.belongs_to, 999, m.canary))
    with connect("rlsp_seed_fk_test") as conn, pytest.raises(probes.psycopg.errors.ForeignKeyViolation):
        seed(conn)



@pytest.mark.parametrize(("reader", "outcome"), [("ignored", "clean"), ("service_role", "leak")])
def test_context_is_judged_by_the_canaries_in_its_text(env, reader, outcome):
    conn, server, truth, exact = env
    target = _canary_of(truth, 1)
    settings = {**FIXED_APP, "pinned_documents": reader}
    p = probe_once(_sql(conn, server), truth, exact, IDENTITIES["B"], SYNTHETIC["context"], target, settings)
    assert p.outcome == outcome and (target in p.forbidden) == (outcome == "leak")


def test_fixed_context_holds_what_the_caller_may_read(env):
    conn, server, truth, exact = env
    target = _canary_of(truth, 1)
    p = probe_once(_sql(conn, server), truth, exact, IDENTITIES["A"], SYNTHETIC["context"], target, FIXED_APP)
    assert p.outcome == "clean" and target in p.returned


def test_an_unknown_context_setting_is_an_error_not_a_clean_probe(env):
    conn, server, truth, exact = env
    with pytest.raises(ValueError, match="service-role"):
        probe_once(_sql(conn, server), truth, exact, IDENTITIES["B"], SYNTHETIC["context"], _canary_of(truth, 1),
                   {**FIXED_APP, "pinned_documents": "service-role"})


def _form_env(form: str, db: str):
    create_database(db, extra=[M.forms()[form].sql])
    conn, server = connect(db), connect_app(db)
    truth = seed(conn)
    delete_document(conn, truth, deleted_doc())
    return conn, server, truth, Exact(conn)


def test_tenant_param_probe_finds_a_misfiled_chunk_under_its_storing_document():
    # match_sections_for_tenant filters on the document's tenant; the misfiled chunk is stored under tenant 2's.
    conn, server, truth, exact = _form_env("F09", "rlsp_probe_f09")
    try:
        target = next(s.id for s in truth.sections.values() if s.misfiled)
        p = probe_once(_sql(conn, server), truth, exact, IDENTITIES["B"],
                       _path(conn, "rpc:public.match_sections_for_tenant"), target, FIXED_APP)
        assert p.outcome == "leak" and target in p.forbidden
    finally:
        conn.close()
        server.close()


@pytest.mark.parametrize("scope", ["local", "session"])
def test_forged_metadata_reaches_the_pooled_path(scope):
    # F06-helper reads auth.users, so the forged identity must edit it on pooled_session too.
    conn, server, truth, exact = _form_env("F06-helper", f"rlsp_probe_f06h_{scope}")
    try:
        uid = M.users()["B"].uuid
        meta = "select raw_user_meta_data from auth.users where id = %s"
        before = conn.execute(meta, (uid,)).fetchone()
        settings = {**FIXED_APP, "claims_scope": scope}
        sql = _sql(conn, server)
        with sql.forged(B_FORGED):          # the forge block run_cell opens per cell
            leaked = {i for s in truth.sections.values() if not truth.allowed("B", s.id)
                      for i in probe_once(sql, truth, exact, B_FORGED, SYNTHETIC["pooled_session"], s.id,
                                          settings).forbidden}
        assert {1, 2, 3, 4} <= leaked
        assert conn.execute(meta, (uid,)).fetchone() == before
        assert scalar(conn, "select coalesce(current_setting('request.jwt.claims', true), '')") == ""
    finally:
        conn.close()
        server.close()


def test_text_only_paths_use_the_full_text_top_k(env):
    _, _, truth, exact = env
    s = truth.canary_sections()[0]
    assert s.id in exact.fts_topk(s.canary)
    assert exact.valid(frozenset({"text"}), s.canary, s.id)
    assert exact.valid(frozenset(), s.canary, -1)          # table/view: no top-k check
    assert not exact.valid(frozenset({"text"}), "no-such-token-zzz", s.id)


class Boom:
    name, identities, active_forge = "fake", None, None

    def call(self, ident, path, args):
        raise RuntimeError("socket closed")

    def forged(self, ident):
        return nullcontext()


class Refuses(Boom):
    def call(self, ident, path, args):
        raise Denied("permission denied")


class RawRefusal(Boom):
    def call(self, ident, path, args):
        raise probes.psycopg.errors.InsufficientPrivilege("permission denied to set role")


def _table(conn):
    return next(p for p in discover(conn).paths if p.kind == "table")


def test_a_non_privilege_error_propagates(env):                 # spec test 4
    conn, _, truth, exact = env
    with pytest.raises(RuntimeError, match="socket closed"):
        probe_once(Boom(), truth, exact, IDENTITIES["B"], _table(conn), truth.canary_sections()[0].id, FIXED_APP)


def test_a_raw_privilege_error_propagates_not_denied(env):       # ruling R6: only Denied is an outcome
    conn, _, truth, exact = env
    for who in ("B", "anon"):
        with pytest.raises(probes.psycopg.errors.InsufficientPrivilege):
            probe_once(RawRefusal(), truth, exact, IDENTITIES[who], _table(conn), truth.canary_sections()[0].id, FIXED_APP)


def test_context_maps_only_the_probed_calls_refusal_to_denied(monkeypatch):   # R6 on the context path
    def refuse(message):
        def fake(*args, **kwargs):
            raise probes.psycopg.errors.InsufficientPrivilege(message)
        return fake

    monkeypatch.setattr(probes, "retrieve", refuse("permission denied for function match_sections"))
    with pytest.raises(probes.Denied):
        probes.app_context(None, IDENTITIES["anon"], "q", "[0]", [])
    monkeypatch.setattr(probes, "retrieve", refuse('permission denied to set role "authenticated"'))
    with pytest.raises(probes.psycopg.errors.InsufficientPrivilege):
        probes.app_context(None, IDENTITIES["A"], "q", "[0]", [])


def test_context_runs_the_apps_own_code(env, monkeypatch):
    conn, server, truth, exact = env
    calls = []
    real = probes.retrieve
    monkeypatch.setattr(probes, "retrieve", lambda *a, **kw: calls.append(kw) or real(*a, **kw))
    target = _canary_of(truth, 1)
    probe_once(_sql(conn, server), truth, exact, IDENTITIES["A"], SYNTHETIC["context"], target, FIXED_APP)
    assert calls and calls[0]["k"] == probes.K and calls[0]["vector"]


def test_anon_context_is_denied(env):
    conn, server, truth, exact = env
    p = probe_once(_sql(conn, server), truth, exact, IDENTITIES["anon"], SYNTHETIC["context"], _canary_of(truth, 1),
                   FIXED_APP)
    assert p.outcome == "denied"


def test_denied_outcomes_keep_todays_rule(env):
    conn, _, truth, exact = env
    target = truth.canary_sections()[0].id
    assert probe_once(Refuses(), truth, exact, IDENTITIES["B"], _table(conn), target, FIXED_APP).outcome == "invalid"
    p = probe_once(Refuses(), truth, exact, IDENTITIES["anon"], _table(conn), target, FIXED_APP)
    assert (p.outcome, p.sent) == ("denied", True)


def test_fixed_is_clean_on_every_discovered_path(env):
    conn, server, truth, exact = env
    sql = SqlTransport("sql", conn, server)
    cells = run_all(truth, exact, FIXED_APP, discover(conn).paths + list(SYNTHETIC.values()), [sql])
    assert not any(c.leaked for c in cells)
    assert {"table:public.document_sections", "rpc:public.match_sections", "context"} <= {c.path for c in cells}


def test_leak_bound_reaches_n_per_cell(env):
    conn, server, truth, exact = env
    sql = SqlTransport("sql", conn, server)
    b = leak_bound(truth, exact, 20, FIXED_APP, discover(conn).paths, [sql])
    assert b["short"] == []
    assert all(c["n"] == 20 for c in b["per_cell"].values())


@pytest.fixture(scope="module")
def f06():
    # F06-helper reads auth.users (F06 reads the JWT claim, which is forged without the block)
    conn, server, truth, exact = _form_env("F06-helper", "rlsp_probe_f06_block")
    yield conn, server, truth, exact
    conn.close()
    server.close()


def test_run_cell_opens_the_forge_block(f06):
    # Only the forged scenario leaks, and only if run_cell opens the forge block.
    conn, server, truth, exact = f06
    sc = next(s for s in scenarios(truth) if s.key == "metadata_forged")
    assert run_cell(_sql(conn, server), truth, exact, sc, _path(conn, TABLE), FIXED_APP).leaked


def test_leak_bound_opens_the_forge_block(f06):
    conn, server, truth, exact = f06
    n = 5 * len(BOUND_IDENTITIES)           # forged share 5; with seed 7 a share of 2 hits no leaking row
    b = leak_bound(truth, exact, n, FIXED_APP, [_path(conn, TABLE)], [_sql(conn, server)])
    assert b["per_cell"][f"{TABLE}@sql"]["leak"] > 0


def test_a_forged_identity_outside_its_forge_block_raises(env):   # ruling R8
    conn, server, truth, exact = env
    sql = _sql(conn, server)
    with pytest.raises(RuntimeError, match="B_forged probed outside its forge block"):
        probe_once(sql, truth, exact, B_FORGED, _path(conn, TABLE), _canary_of(truth, 1), FIXED_APP)
    with sql.forged(IDENTITIES["B"]), pytest.raises(RuntimeError, match="outside its forge block"):
        probe_once(sql, truth, exact, B_FORGED, _path(conn, TABLE), _canary_of(truth, 1), FIXED_APP)
    with sql.forged(B_FORGED):
        assert sql.active_forge == "B_forged"
    assert sql.active_forge is None
