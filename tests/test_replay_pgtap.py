"""Replay files fail on the flaw form and pass on its twin, on the Supabase stack (spec §2.2, D8).

Needs `make db` (replays are written from plain Postgres) and `supabase db start`; `make pgtap`
sets RLSPROOF_SUPABASE_DSN. Without it this test skips, so `make test` needs no Supabase.
"""
import os
from pathlib import Path

import psycopg
import pytest

from app.db import check_target
from leakyrag import manifest as M
from rlsproof import run

SUPA = os.environ.get("RLSPROOF_SUPABASE_DSN", "")
pytestmark = pytest.mark.skipif(not SUPA, reason="needs the Supabase stack: run `make pgtap`")


def tap(setup: Path, replay: Path) -> list[str]:
    """Apply `setup` (flaw or twin SQL) and the replay body in one transaction; return pgTAP's lines; roll back."""
    text = replay.read_text(encoding="utf-8")
    _, sep, rest = text.partition("\nbegin;\n")
    body, sep2, _ = rest.rpartition("rollback;\n")
    assert sep and sep2, f"{replay.name}: not a begin/rollback replay"
    check_target(SUPA)
    lines: list[str] = []
    with psycopg.connect(SUPA, autocommit=True) as c:
        c.execute("begin")
        try:
            c.execute(setup.read_text(encoding="utf-8"))
            cur = c.execute(body)
            while True:
                if cur.description:
                    lines += [str(row[0]) for row in cur.fetchall()]
                if not cur.nextset():
                    break
        finally:
            c.execute("rollback")
    return lines


@pytest.mark.parametrize("flaw", ["F01", "F02", "X04"])
def test_replay_fails_on_flaw_and_passes_on_twin(flaw, tmp_path):
    r = run.run(flaw, 0, False, tmp_path)
    files = [tmp_path / f for f in r["files"]["replay"]]
    assert files, f"{flaw}: no replay written"
    forms = M.forms()
    for f in files:
        on_flaw = tap(forms[flaw].sql, f)
        on_twin = tap(forms[f"{flaw}-twin"].sql, f)
        assert any(x.startswith("not ok") for x in on_flaw), f"{f.name} passed on {flaw}: {on_flaw}"
        assert any(x.startswith("ok") for x in on_twin), f"{f.name} ran no test on {flaw}-twin: {on_twin}"
        assert not any(x.startswith("not ok") for x in on_twin), f"{f.name} failed on {flaw}-twin: {on_twin}"
