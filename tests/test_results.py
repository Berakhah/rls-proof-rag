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
    assert env["seeds"] == SEEDS == {"leak_bound": 7, "recall": 1, "bootstrap": 2026}
    assert env["schema_version"] == 4 and env["embedder"] == "hashing"
    assert env["embed_model"] == {"name": "BAAI/bge-small-en-v1.5",
                                  "file_sha256": "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431"}
    assert env["pgvector"] == "0.8.0" and env["git_sha"] == "abc1234"
    assert "psycopg" in env["packages"]


def test_env_record_has_schema_version_dirty_flag_and_lock_hash():
    env = env_record(pgvector="0.8.0", postgres="17.2", sha="abc1234")
    assert env["schema_version"] == 4
    assert env["git_dirty"] in (True, False, None)
    assert env["lockfile_sha256"] is None or len(env["lockfile_sha256"]) == 64


def test_git_dirty_is_none_outside_a_repo(tmp_path):
    from rlsproof.results import git_dirty
    assert git_dirty(tmp_path) is None


def test_env_record_takes_the_postgres_image_from_the_environment(monkeypatch):
    monkeypatch.setenv("RLSPROOF_PG_IMAGE", "pgvector/pgvector@sha256:abc")
    assert env_record("0.8.0", "17.2", "abc1234")["postgres_image"] == "pgvector/pgvector@sha256:abc"
    monkeypatch.setenv("RLSPROOF_PG_IMAGE", "")  # what make passes when there is no rlsp-pg container
    assert env_record("0.8.0", "17.2", "abc1234")["postgres_image"] is None
    monkeypatch.delenv("RLSPROOF_PG_IMAGE")
    assert env_record("0.8.0", "17.2", "abc1234")["postgres_image"] is None


def test_write_env_keeps_provenance_per_variant(tmp_path):
    import json

    from rlsproof.run import write_env
    base = {"embedder": "hash", "schema_version": 2}
    write_env(tmp_path, {**base, "git_dirty": True, "lockfile_sha256": "a"}, "leaky", 10, False)
    write_env(tmp_path, {**base, "git_dirty": False, "lockfile_sha256": "b"}, "fixed", 20, True)
    runs = json.loads((tmp_path / "env.json").read_text(encoding="utf-8"))["runs"]
    assert runs["leaky"] == {"probes_per_path": 10, "recall": False, "embedder": "hash", "git_dirty": True, "lockfile_sha256": "a"}
    assert runs["fixed"] == {"probes_per_path": 20, "recall": True, "embedder": "hash", "git_dirty": False, "lockfile_sha256": "b"}
