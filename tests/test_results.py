import datetime as dt
from pathlib import Path

from rlsproof.results import SEEDS, env_record, git_sha, results_dir


def test_results_dir_name():
    assert results_dir(Path("/r"), dt.date(2026, 12, 14), "abc1234") == Path("/r/results/2026-12-14-abc1234")


def test_git_sha_is_short_hex_or_nogit():
    sha = git_sha()
    assert sha == "nogit" or (7 <= len(sha) <= 12 and all(c in "0123456789abcdef" for c in sha))


def test_env_record_pins_everything():
    env = env_record(pgvector="0.8.0", postgres="17.2", sha="abc1234")
    assert {"git_sha", "python", "postgres", "pgvector", "packages", "embedder", "seeds"} <= env.keys()
    assert env["seeds"] == SEEDS == {"leak_bound": 7, "recall": 1, "fastembed_projection": 0}
    assert env["pgvector"] == "0.8.0" and env["git_sha"] == "abc1234"
    assert "psycopg" in env["packages"]
