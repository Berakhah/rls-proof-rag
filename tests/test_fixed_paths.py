"""No flaw pattern in the fixed app (CLAUDE.md §2.4, §2.5). leakyrag/, docs/repro/ and rlsproof/
hold flaws on purpose and are out of scope."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCOPE = [*(ROOT / "supabase").rglob("*.sql"), *(ROOT / "app").rglob("*.py")]

FLAW_PATTERNS = {
    "security definer": re.compile(r"\bsecurity\s+definer\b", re.IGNORECASE),
    "using (true)": re.compile(r"\busing\s*\(\s*true\s*\)", re.IGNORECASE),
    "user_metadata": re.compile(r"user_meta_?data", re.IGNORECASE),
    "session-level set_config": re.compile(r"set_config\s*\([^;]*?,\s*false\s*\)", re.IGNORECASE | re.DOTALL),
    "session-level SET": re.compile(r"\bset\s+(session\s+)?(role|request\.jwt\.claims?)\b", re.IGNORECASE),
    "with check (true)": re.compile(r"\bwith\s+check\s*\(\s*true\s*\)", re.IGNORECASE),
    "materialized view": re.compile(r"\bcreate\s+materialized\s+view\b", re.IGNORECASE),
}
VIEW = re.compile(r"\bcreate\s+(or\s+replace\s+)?view\b(?P<head>[^;]*?)\bas\b", re.IGNORECASE | re.DOTALL)


def _strip_sql_comments(text: str) -> str:
    return re.sub(r"/\*.*?\*/", "", re.sub(r"--[^\n]*", "", text), flags=re.DOTALL)


def flaw_patterns_in(text: str, suffix: str) -> list[str]:
    if suffix == ".sql":
        text = _strip_sql_comments(text)
    found = [name for name, rx in FLAW_PATTERNS.items() if rx.search(text)]
    if suffix == ".sql":
        found += ["view without security_invoker" for m in VIEW.finditer(text)
                  if not re.search(r"security_invoker\s*=\s*(true|on)", m["head"], re.IGNORECASE)]
    return found


@pytest.mark.parametrize("path", SCOPE, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_fixed_path_has_no_flaw_pattern(path):
    assert flaw_patterns_in(path.read_text(encoding="utf-8"), path.suffix) == []


@pytest.mark.parametrize("planted", [
    "create function f() returns int language sql security definer as $$ select 1 $$;",
    "create policy p on t for select to anon using (true);",
    "create policy p on t using (auth.jwt() -> 'user_metadata' ->> 'tenant_id' = '1');",
    "select set_config('request.jwt.claims', '{}', false);",
    "create view v as select 1;",
    "set role authenticated;",
    "SET request.jwt.claims = '{}';",
    "create policy p on t for insert to anon with check (true);",
    "create materialized view mv as select 1;",
])
def test_guard_catches_each_pattern(planted):
    assert flaw_patterns_in(planted, ".sql")


def test_guard_ignores_comments_and_safe_views():
    assert flaw_patterns_in("-- security definer\ncreate view v with (security_invoker = true) as select 1;", ".sql") == []


def test_guard_allows_transaction_local_role():
    assert flaw_patterns_in("set local role authenticated;", ".sql") == []


def test_scope_is_not_empty():
    assert any(p.parent.name == "migrations" for p in SCOPE) and any(p.suffix == ".py" for p in SCOPE)
