"""match_sections must rank exactly as reciprocal rank fusion over exact search would."""
import numpy as np
import pytest

from app.db import as_caller, connect, create_database
from app.embed import hash_embed, to_pgvector
from rlsproof import recall as R
from rlsproof.recall_corpus import build_corpus
from rlsproof.seed import claims_for, seed

EXACT = """
select s.id, s.embedding <=> %(v)s::vector as dist,
       case when s.fts @@ websearch_to_tsquery('english', %(q)s)
            then ts_rank_cd(s.fts, websearch_to_tsquery('english', %(q)s)) end as rank
from document_sections s"""


@pytest.fixture(scope="module")
def seeded():
    create_database("rlsp_rank_test")
    with connect("rlsp_rank_test") as conn:
        seed(conn)
        yield conn


@pytest.mark.parametrize("user,question", [
    ("A", "When do we escalate to the on-call physician?"),
    ("B", "What is the contracted rate with Sealine Freight?"),
    ("A2", "billing code for a new patient visit"),
])
def test_match_sections_ranks_like_exact_search(seeded, user, question):
    v, k = to_pgvector(hash_embed(question)), 5
    with as_caller(seeded, claims_for(user)) as c:
        got = [r[0] for r in c.execute("select id from match_sections(%s::vector, %s, %s)", (v, question, k))]
        c.execute("set local enable_indexscan = off")
        c.execute("set local enable_bitmapscan = off")
        rows = c.execute(EXACT, {"v": v, "q": question}).fetchall()
    by_dist = sorted(rows, key=lambda r: (r[1], r[0]))[: 4 * k]
    by_text = sorted((r for r in rows if r[2] is not None), key=lambda r: (-r[2], r[0]))[: 4 * k]
    score: dict[int, float] = {}
    for ranked in (by_dist, by_text):
        for i, r in enumerate(ranked, 1):
            score[r[0]] = score.get(r[0], 0.0) + 1.0 / (60 + i)
    want = [i for i, _ in sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))][:k]
    assert got and got == want


@pytest.mark.parametrize("sql", ["select id from match_sections(%s::vector, 'zzzz', 40)",   # no text match
                                 "select id from match_sections_vector(%s::vector, 40)"])
def test_vector_results_come_back_in_distance_order(filtered, sql):
    """relaxed_order emits rows slightly out of order. Postgres must not trust that order when it re-sorts:
    an incremental sort only fully sorts the first 32 rows, so this asks for more than that."""
    conn, queries = filtered
    for v in queries:
        with as_caller(conn, R._claims(12)) as c:
            c.execute("set local enable_seqscan = off")      # small table: keep the planner on the HNSW index
            c.execute("set local enable_bitmapscan = off")
            c.execute("set local jit = off")                 # the two settings above inflate the cost past the JIT limit
            got = [r[0] for r in c.execute(sql, (v,))]
            dist = dict(c.execute("select id, embedding <=> %s::vector from document_sections where id = any(%s)",
                                  (v, got)).fetchall())
        assert len(got) == 40
        assert got == sorted(got, key=lambda i: (dist[i], i))


@pytest.mark.parametrize("asked", [100_000, 2_147_483_647, None])   # limit null means no limit
@pytest.mark.parametrize("sql,cap", [
    ("select id from match_sections(%s::vector, 'zzzz', %s::int)", 200),
    ("select id from match_sections_vector(%s::vector, %s::int)", 200),
    ("select id from match_sections_for_tenant(12, %s::vector, 'zzzz', %s::int)", 50)])
def test_a_caller_cannot_ask_for_unlimited_results(filtered, sql, cap, asked):
    conn, queries = filtered                                 # tenant 12 can see 500 rows
    with as_caller(conn, R._claims(12)) as c:
        assert len(c.execute(sql, (queries[0], asked)).fetchall()) == cap


@pytest.fixture(scope="module")
def filtered():
    """2,000 random vectors; tenant 12 holds 25% of them, so one search takes several scan batches."""
    rng = np.random.default_rng(1)
    vecs = rng.normal(size=(2030, 384))
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    R.build("rlsp_order_test", build_corpus(1, 2000, 5), vecs[:2000], 1)
    with connect("rlsp_order_test") as conn:
        yield conn, [to_pgvector(v) for v in vecs[2000:]]
