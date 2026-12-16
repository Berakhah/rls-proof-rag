"""The parts of the stack check that need no stack."""
import socket

import pytest

from leakyrag import manifest as M
from leakyrag import stack
from leakyrag.stack import Check, verdict


@pytest.mark.parametrize(("checks", "code"), [
    ([Check("F04", "leak", {"leak": 2}), Check("F04-twin", "clean", {"clean": 3})], 0),
    ([Check("F04", "leak", {"clean": 3})], 1),                      # the flaw did not leak
    ([Check("F04-twin", "clean", {"clean": 2, "leak": 1})], 1),
    ([Check("F04-twin", "clean", {"clean": 2, "invalid": 1})], 3),
    ([Check("F04-twin", "clean", {})], 3),                          # nothing was probed
    ([Check("F05-supavisor", "record", {"leak": 4})], 0),
    ([Check("F05-supavisor", "record", {"clean": 4})], 0),
    ([Check("F05-supavisor", "record", {"invalid": 4})], 3),
])
def test_verdict(checks, code):
    assert verdict(checks) == code


def test_scratch_project_is_separate_from_the_real_one(tmp_path):
    stack.scratch_project(tmp_path)
    config = (tmp_path / "supabase" / "config.jsonc").read_text(encoding="utf-8")
    assert '"project_id": "rls-proof-rag-leaky"' in config
    assert (tmp_path / "supabase" / "functions" / "f04-flaw" / "index.ts").exists()
    assert (tmp_path / "supabase" / "functions" / "f04-twin" / "index.ts").exists()
    assert not (stack.ROOT / "supabase" / "functions").exists()   # no flawed code in the fixed project


def test_refuses_to_start_next_to_another_stack(monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        monkeypatch.setattr(stack, "PORTS", (s.getsockname()[1],))
        with pytest.raises(RuntimeError, match="already in use"):
            stack.require_free_ports()


def test_stack_flaws_are_not_plain_postgres_forms():
    assert {f["id"] for f in M.stack_flaws()} == {"F04"}
    assert not any(form.flaw == "F04" for form in M.forms().values())
