"""CLAUDE.md §2.7: no connection to a non-local database unless ALLOWED_TARGETS lists the host."""
import psycopg
import pytest

from app import db

HOSTED = [
    "host=db.abc.supabase.co port=5432 user=postgres",
    "postgresql://postgres:pw@db.abc.supabase.co:5432/postgres",
    "host=localhost,db.abc.supabase.co port=5432,5432",
    "hostaddr=203.0.113.9 user=postgres",
    "host=localhost hostaddr=203.0.113.9",
    "service=prod",
]
LOCAL = [
    "user=postgres dbname=postgres",
    "host=/tmp port=54329 user=postgres",
    "host=localhost port=5432",
    "host=127.0.0.1",
    "postgresql://postgres@[::1]:5432/postgres",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("PGHOST", "PGHOSTADDR", "PGSERVICE", "ALLOWED_TARGETS"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("dsn", HOSTED)
def test_hosted_dsn_is_refused(dsn):
    with pytest.raises(RuntimeError, match="refusing"):
        db.check_target(dsn)


@pytest.mark.parametrize("dsn", LOCAL)
def test_local_dsn_is_allowed(dsn):
    db.check_target(dsn)


@pytest.mark.parametrize("name", ["PGHOST", "PGHOSTADDR", "PGSERVICE"])
def test_env_supplies_the_host_when_the_dsn_has_none(monkeypatch, name):
    monkeypatch.setenv(name, "db.abc.supabase.co")
    with pytest.raises(RuntimeError, match="refusing"):
        db.check_target("user=postgres dbname=postgres")


def test_allowed_targets_lets_a_listed_host_through(monkeypatch):
    monkeypatch.setenv("ALLOWED_TARGETS", "other.example, db.abc.supabase.co")
    db.check_target("host=db.abc.supabase.co port=5432 user=postgres")


def test_connect_raises_before_it_opens_a_connection(monkeypatch):
    def no_connect(*args, **kwargs):
        raise AssertionError("psycopg.connect was called")

    monkeypatch.setattr(db, "DSN", "host=db.abc.supabase.co user=postgres")
    monkeypatch.setattr(psycopg, "connect", no_connect)
    with pytest.raises(RuntimeError, match="refusing"):
        db.connect()
    with pytest.raises(RuntimeError, match="refusing"):
        db.connect("rlsp_fixed")


def test_app_dsn_is_guarded_too(monkeypatch):
    from app import db
    monkeypatch.setenv("RAG_APP_DSN", "host=db.example.com user=authenticator password=x")
    with pytest.raises(RuntimeError, match="refusing non-local"):
        db.connect_app("rlsp_app")
