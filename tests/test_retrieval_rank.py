"""match_sections must rank exactly as reciprocal rank fusion over exact search would."""
import pytest

from app.db import as_caller, connect, create_database
from app.embed import hash_embed, to_pgvector
from rlsproof.seed import claims_for, seed

EXACT = """
select s.id, s.embedding <=> %(v)s::vector as dist,
       case when s.fts @@ websearch_to_tsquery('english', %(q)s)
            then ts_rank_cd(s.fts, websearch_to_tsquery('english', %(q)s)) end as rank
from document_sections s"""


@pytest.fixture(scope="module")
def seeded():
    create_database("fixed", "rlsp_rank_test")
    with connect("rlsp_rank_test") as conn:
        seed(conn)
        yield conn


@pytest.mark.parametrize("user,question", [
    ("alice", "When do we escalate to the on-call physician?"),
    ("bob", "What is the contracted rate with Sealine Freight?"),
    ("amir", "billing code for a new patient visit"),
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
