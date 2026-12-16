"""Each probe gets one outcome; only clean and leak count in N."""
import pytest

from app.db import connect, connect_app, create_database, scalar
from app.embed import hash_embed, to_pgvector
from leakyrag import manifest as M
from leakyrag.manifest import deleted_doc
from rlsproof import probes
from rlsproof.probes import (
    B_FORGED,
    BOUND_IDENTITIES,
    FIXED_APP,
    IDENTITIES,
    NO_TOKEN,
    OPTIONAL_PATHS,
    PATHS,
    TOPK_PATHS,
    Exact,
    K,
    Probe,
    bound,
    paths_in,
    probe_once,
    run_cell,
    scenarios,
)
from rlsproof.run import not_probed, render
from rlsproof.seed import delete_document, seed
from rlsproof.stats import zero_leak_upper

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
    p = probe_once(conn, server, truth, exact, IDENTITIES["B"], "rpc", _canary_of(truth, 1), FIXED_APP)
    assert p.outcome == "clean" and p.forbidden == []


def test_deleted_target_is_gone(env):
    conn, server, truth, exact = env
    target = _canary_of(truth, deleted_doc())
    assert probe_once(conn, server, truth, exact, IDENTITIES["A"], "table", target, FIXED_APP).outcome == "gone"


def test_anon_is_denied(env):
    conn, server, truth, exact = env
    assert probe_once(conn, server, truth, exact, IDENTITIES["anon"], "table", 1, FIXED_APP).outcome == "denied"


@pytest.mark.parametrize("path", [p for p in PATHS if p not in OPTIONAL_PATHS])
def test_server_role_reads_nothing_on_any_path(env, path):
    conn, server, truth, exact = env
    p = probe_once(conn, server, truth, exact, IDENTITIES["server"], path, _canary_of(truth, 1), FIXED_APP)
    assert p.outcome == "denied"
    if path in TOPK_PATHS:
        assert "match_sections" in p.error   # refused on the function, not on a schema


def test_a_path_whose_function_is_absent_is_skipped_not_clean(env):
    conn, server, truth, exact = env
    assert set(paths_in(conn)) == set(PATHS) - set(OPTIONAL_PATHS)
    cells = [c for c in probes.run_all(conn, server, truth, exact, FIXED_APP) if c.path == "rpc_filter"]
    assert cells and all(c.skipped for c in cells)
    assert "rpc_filter" not in probes.leak_bound(conn, server, truth, exact, 20, FIXED_APP)["per_path"]


def test_a_path_whose_function_exists_is_probed():
    name = "rlsp_probe_f07"
    create_database(name, extra=[M.forms()["F07"].sql])
    with connect(name) as c, connect_app(name) as server:
        truth = seed(c)
        assert "rpc_filter" in paths_in(c)
        cells = [x for x in probes.run_all(c, server, truth, Exact(c), FIXED_APP) if x.path == "rpc_filter"]
        assert cells and not all(x.skipped for x in cells)


def _report(skipped: bool) -> dict:
    cells = [{"scenario": "S1", "path": p, "leaked": [], "outcomes": {}, "skipped": skipped and p == "rpc_filter"}
             for p in ("table", "rpc_filter")]
    return {"variant": "v", "pgvector": "0", "findings": [], "static_findings": [], "unconfirmed_static": [],
            "probe_matrix": cells, "not_probed": not_probed(cells)}


def test_report_names_a_path_that_was_never_probed():
    assert "Not probed (function not in this database): rpc_filter" in render(_report(True))


def test_report_has_no_not_probed_line_when_nothing_was_skipped_entirely():
    assert "Not probed" not in render(_report(False))


def test_leak_outside_scenario_targets_is_counted_not_attributed(env, monkeypatch):
    conn, server, truth, exact = env
    sc = next(s for s in scenarios(truth) if s.key == "other_private")
    x = next(i for i in truth.sections if i not in sc.targets)
    monkeypatch.setattr(probes, "probe_once", lambda *a, **k: Probe("leak", [x], [x]))
    cell = run_cell(conn, server, truth, exact, sc, "table", FIXED_APP)
    assert cell.leaked == [] and cell.outcomes["leak"] > 0


def test_canary_outside_the_exact_top_k_is_invalid(env, monkeypatch):
    conn, server, truth, exact = env
    monkeypatch.setattr(exact, "topk", lambda q: [])
    p = probe_once(conn, server, truth, exact, IDENTITIES["B"], "rpc", _canary_of(truth, 1), FIXED_APP)
    assert p.outcome == "invalid"


def test_pooled_session_cleans_claims_after_an_error(env, monkeypatch):
    conn, server, truth, exact = env

    def boom(*a, **k):
        raise RuntimeError("second request failed")

    monkeypatch.setattr(probes, "_query", boom)
    with pytest.raises(RuntimeError):
        probe_once(conn, server, truth, exact, NO_TOKEN, "pooled_session", 1, {**FIXED_APP, "claims_scope": "session"})
    assert scalar(conn, "select coalesce(current_setting('request.jwt.claims', true), '')") == ""


def test_bound_counts_only_valid_probes():
    assert bound(0, 0)["upper_95"] is None
    assert bound(0, 3000)["upper_95"] == pytest.approx(zero_leak_upper(3000))
    assert bound(3, 100)["method"] == "Wilson"


def test_bound_pool_includes_tokenless_and_forged_callers():
    names = {i.name for i in BOUND_IDENTITIES}
    assert {"no_token", "B_forged"} <= names and B_FORGED in BOUND_IDENTITIES and NO_TOKEN in BOUND_IDENTITIES


@pytest.mark.parametrize(("who", "outcome"), [("A", "invalid"), ("anon", "denied")])
def test_refusal_of_a_signed_in_caller_is_invalid_not_denied(env, monkeypatch, who, outcome):
    conn, server, truth, exact = env

    def refuse(*a, **k):
        raise probes.psycopg.errors.InsufficientPrivilege("permission denied for function match_sections")

    monkeypatch.setattr(probes, "_run", refuse)
    assert probe_once(conn, server, truth, exact, IDENTITIES[who], "table", 1, FIXED_APP).outcome == outcome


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
    assert probe_once(conn, server, truth, exact, IDENTITIES["B"], "table", target.id, FIXED_APP).outcome == "gone"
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
    p = probe_once(conn, server, truth, exact, IDENTITIES["B"], "context", target, settings)
    assert p.outcome == outcome and (target in p.forbidden) == (outcome == "leak")


def test_fixed_context_holds_what_the_caller_may_read(env):
    conn, server, truth, exact = env
    target = _canary_of(truth, 1)
    p = probe_once(conn, server, truth, exact, IDENTITIES["A"], "context", target, FIXED_APP)
    assert p.outcome == "clean" and target in p.returned


def test_an_unknown_context_setting_is_an_error_not_a_clean_probe(env):
    conn, server, truth, exact = env
    with pytest.raises(ValueError, match="service-role"):
        probe_once(conn, server, truth, exact, IDENTITIES["B"], "context", _canary_of(truth, 1),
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
        p = probe_once(conn, server, truth, exact, IDENTITIES["B"], "rpc_tenant_param", target, FIXED_APP)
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
        leaked = {i for s in truth.sections.values() if not truth.allowed("B", s.id)
                  for i in probe_once(conn, server, truth, exact, B_FORGED, "pooled_session", s.id, settings).forbidden}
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
