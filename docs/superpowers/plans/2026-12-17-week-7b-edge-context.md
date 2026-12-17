# Week 7b: Edge Function and answer-context probes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Probe the real answer step (`context` path) and a real Edge Function (`edge` transport) with the same cells and leak bound as every other path.

**Architecture:** The app's answer step gets a seam (`app.answer.context`, `retrieve(vector=)`), and `rlsproof` calls it in-process as each identity; F11's flawed builder moves to `leakyrag/flaws/F11_context_service_key/flaw.py`. A fixed Edge Function `supabase/functions/search` and an `EdgeTransport` run inside `make leakyrag-stack`, through `run_on`, for the fixed app and the F04 flaw and twin.

**Tech Stack:** Python 3.12, psycopg 3, httpx, pytest, Supabase CLI 3.6.0 local stack, Deno Edge Functions.

**Spec:** `docs/superpowers/specs/2026-12-17-week-7b-edge-context-design.md`, including its "Amendments at plan time" section. Executors read both.

## Global Constraints

- Decide by database state, never by LLM text: a leak is a section id or canary token the manifest ACL does not allow (CLAUDE.md §2.1). No LLM runs in any probe or test.
- A probe counts only if exact search puts its canary in the true top-k; otherwise it is invalid (CLAUDE.md §2.3).
- Flaws live only in `leakyrag/flaws/`. Nothing in `app/` or `supabase/` may read with the service key (CLAUDE.md §2.4, §2.5).
- The answer step builds context ONLY from rows `match_sections` returned (CLAUDE.md §2.4).
- `match_sections(query_embedding extensions.vector(384), query_text text, match_count int default 5)` is the live signature (`supabase/migrations/20261216000000_rag_app.sql:31`).
- Exit codes stay 0 clean, 1 leak, 3 invalid, 4 crash (spec E9).
- Never run write probes against a non-local database (CLAUDE.md §2.7); `check_target` guards every connection.
- An error message from an HTTP reply carries status and code only, never the body (it could carry a key).
- ruff clean; `mypy --strict` clean on `rlsproof/`. Type-hint everything.
- Commits as the user, conventional messages, no co-author line.
- **Start condition:** met. Week 7a is merged into `feat/week-6-discover-probes` (028d934) and this branch is rebased onto it. Weeks 6 and 7a are not in `main` yet; this branch merges back into `feat/week-6-discover-probes`.

## File map

| File | Change | Responsibility |
|---|---|---|
| `app/answer.py` | modify | `context(sources)`; `_llm` uses it; `ask` catches anon's refusal |
| `app/retrieve.py` | modify | `vector=` parameter; no longer swallows anon's refusal |
| `tests/test_answer.py`, `tests/test_retrieve.py` | modify | seam tests |
| `rlsproof/probes.py` | modify | `ContextBuilder`, `app_context`, `context_builder`; `build_context` removed; `paths_for` knows `edge`; `FIXED_APP["edge_function"]` |
| `leakyrag/flaws/F11_context_service_key/flaw.py` | create | F11's flawed builder |
| `leakyrag/flaws/F11_context_service_key/README.md` | modify | mechanism now in `flaw.py` |
| `tests/test_probes.py` | modify | context tests on the real builder |
| `rlsproof/discover.py` | modify | `EDGE` path |
| `rlsproof/run.py` | modify | `EDGE_FINDING`; `finding_for` on `edge`; `run_on` adds `EDGE` |
| `rlsproof/transports.py` | modify | `EdgeTransport` |
| `tests/test_transports.py`, `tests/test_attribution.py` | modify | transport and finding tests |
| `supabase/functions/search/index.ts` | create | fixed Edge Function |
| `leakyrag/flaws/F04_edge_service_key/twin.ts` | delete | twin is now `supabase/functions/search` |
| `leakyrag/manifest.json`, `leakyrag/manifest.py` | modify | F04 `function`/`twin_function`; `edge_forms()` |
| `tests/test_manifest.py`, `tests/test_layout.py` | modify | edge forms; no service key in `supabase/functions` |
| `leakyrag/stack.py` | modify | function copy, `edge_control`, edge in `run_forms`, edge forms in `stack_forms`/`form_verdict`; `probe_edge` removed |
| `tests/test_stack.py` | modify | drop `probe_edge` tests; add control and form-list tests |
| `CLAUDE.md`, `docs/flaws.md`, `leakyrag/flaws/F04_edge_service_key/README.md` | modify | docs (Task 6) |

---

### Task 1: App seam: `context()`, `retrieve(vector=)`, anon refusal moves to `ask`

**Files:**
- Modify: `app/answer.py:51-85` (`_llm`, `ask`)
- Modify: `app/retrieve.py:22-33` (`retrieve`)
- Test: `tests/test_answer.py`, `tests/test_retrieve.py`

**Interfaces:**
- Produces: `app.answer.context(sources: list[Source]) -> str`;
  `app.retrieve.retrieve(conn, claims, question, k: int = 4, vector: str | None = None) -> list[Source]`,
  which raises `psycopg.errors.InsufficientPrivilege` for every role.

- [ ] **Step 1: Write the failing tests**

In `tests/test_retrieve.py`, replace `test_anon_privilege_error_means_no_rows` with:

```python
def test_anon_privilege_error_propagates(denied):   # spec E6: the refusal reaches the caller; ask() answers NOT_FOUND
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        R.retrieve(None, None, "q")


def test_a_given_vector_is_used_and_fastembed_is_not_called(monkeypatch):
    sent = {}

    class _Rows:
        def execute(self, sql, params):
            sent["params"] = params
            return self

        def fetchall(self):
            return [(7, 1, "t", "c")]

    @contextmanager
    def fake_as_caller(conn, claims, role="authenticated"):
        yield _Rows()

    def no_embed(q):
        raise AssertionError("fastembed must not run when a vector is given")

    monkeypatch.setattr(R, "as_caller", fake_as_caller)
    monkeypatch.setattr(R, "embed", no_embed)
    out = R.retrieve(None, {"sub": "x"}, "q", k=5, vector="[0.5]")
    assert sent["params"] == ("[0.5]", "q", 5)
    assert [(s.n, s.section_id) for s in out] == [(1, 7)]
```

Append to `tests/test_answer.py`, merging the imports into the existing import block:

```python
import io
import json

import psycopg
import pytest

from app import answer as A
from app.retrieve import Source


def test_context_is_exactly_what_the_llm_receives(monkeypatch):
    sources = [Source(1, 10, 1, "Title one", "Body one."), Source(2, 11, 1, "Title two", "Body two.")]
    seen = {}

    def fake_urlopen(req, timeout):
        seen["body"] = json.loads(req.data)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "ok [1]"}}]}).encode())

    monkeypatch.setenv("LLM_BASE_URL", "http://llm.invalid")
    monkeypatch.setattr(A.urllib.request, "urlopen", fake_urlopen)
    A._llm("q?", sources)
    user = seen["body"]["messages"][1]["content"]
    assert user == f"Sources:\n{A.context(sources)}\n\nQuestion: q?"
    assert A.context(sources) == "[1] Title one\nBody one.\n\n[2] Title two\nBody two."


def _refused(*args, **kwargs):
    raise psycopg.errors.InsufficientPrivilege("permission denied for function match_sections")


def test_ask_answers_not_found_when_anon_is_refused(monkeypatch):
    monkeypatch.setattr(A, "retrieve", _refused)
    assert A.ask(None, None, "q") == {"answer": A.NOT_FOUND, "citations": [], "sources": []}


def test_ask_surfaces_a_signed_in_refusal(monkeypatch):
    monkeypatch.setattr(A, "retrieve", _refused)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        A.ask(None, {"sub": "x"}, "q")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_retrieve.py tests/test_answer.py -q`
Expected: FAIL: `retrieve() got an unexpected keyword argument 'vector'`; `module 'app.answer' has no attribute 'context'`; anon returns `[]` instead of raising.

- [ ] **Step 3: Implement**

`app/retrieve.py`, replace `retrieve`:

```python
def retrieve(conn: psycopg.Connection, claims: dict[str, Any] | None, question: str, k: int = 4,
             vector: str | None = None) -> list[Source]:
    """`vector` lets the verifier pass the vector its exact top-k check uses; the app leaves it None.
    A refusal propagates for every role: the caller decides what a refusal means (week 7b spec E6)."""
    vec = vector if vector is not None else to_pgvector(embed(question))   # outside the transaction
    role = "authenticated" if claims else "anon"
    with as_caller(conn, claims, role=role) as c:
        rows = c.execute("select id, document_id, title, content from match_sections(%s::vector, %s, %s)",
                         (vec, question, k)).fetchall()
    return [Source(i + 1, *r) for i, r in enumerate(rows)]
```

`app/answer.py`, add above `_llm`:

```python
def context(sources: list[Source]) -> str:
    """The sources block the LLM receives: the only text an answer is built from (CLAUDE.md §2.4)."""
    return "\n\n".join(f"[{s.n}] {s.title}\n{s.content}" for s in sources)
```

In `_llm`, replace `ctx = "\n\n".join(f"[{s.n}] {s.title}\n{s.content}" for s in sources)` with `ctx = context(sources)`.

In `ask`, replace `sources = retrieve(conn, claims, question)` with:

```python
    try:
        sources = retrieve(conn, claims, question)
    except psycopg.errors.InsufficientPrivilege:
        if claims:
            raise   # a signed-in caller without the grant is a bug: surface it, don't answer NOT_FOUND
        sources = []   # anon has no execute right: no rows, not an error page
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_retrieve.py tests/test_answer.py tests/test_api.py tests/test_layout.py -q`
Expected: PASS.

- [ ] **Step 5: Lint and commit**

```bash
make lint
git add app/answer.py app/retrieve.py tests/test_answer.py tests/test_retrieve.py
git commit -m "refactor(app): context() seam, retrieve(vector=), anon refusal handled in ask"
```

---

### Task 2: Context probe runs the real answer step; F11 builder moves to `flaw.py`

**Files:**
- Modify: `rlsproof/probes.py:15-40` (imports), `:124-140` (`build_context` → `app_context`, `context_builder`), `:190-193` (`_synthetic` context branch)
- Create: `leakyrag/flaws/F11_context_service_key/flaw.py`
- Modify: `leakyrag/flaws/F11_context_service_key/README.md`
- Test: `tests/test_probes.py:283-302`, `:395-401`

**Interfaces:**
- Consumes: `app.retrieve.retrieve(..., k, vector)`, `app.answer.context` (Task 1).
- Produces: `rlsproof.probes.ContextBuilder = Callable[[psycopg.Connection, Identity, str, str, list[int]], tuple[list[int], str]]`
  (connection, identity, question, vector, pinned document ids → section ids, text);
  `rlsproof.probes.app_context` (a `ContextBuilder`); `rlsproof.probes.context_builder(setting: str) -> ContextBuilder`;
  `leakyrag/flaws/F11_context_service_key/flaw.py: build` (a `ContextBuilder`).
  `settings.json` / `twin.settings.json` and the `pinned_documents` values stay as they are (amendment A1).

- [ ] **Step 1: Write the failing tests**

In `tests/test_probes.py`, replace `test_a_refused_role_switch_on_a_synthetic_path_propagates` with the two tests below. The real app takes its role from the claims, so the old test's made-up role never reaches `set role`; R6 is now checked on the refusal's message.

```python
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
```

Keep `test_context_is_judged_by_the_canaries_in_its_text`, `test_fixed_context_holds_what_the_caller_may_read` and `test_an_unknown_context_setting_is_an_error_not_a_clean_probe` unchanged: they now run the real builder and `flaw.py`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_probes.py -q -k context`
Expected: FAIL: `module 'rlsproof.probes' has no attribute 'app_context'` / `'retrieve'`. Needs `make db` running and `RAG_DSN` set (CLAUDE.md §3).

- [ ] **Step 3: Implement in `rlsproof/probes.py`**

Add imports:

```python
import importlib.util
from collections.abc import Callable

from app.answer import context as answer_context
from app.retrieve import retrieve
```

Replace `build_context` with:

```python
ContextBuilder = Callable[[psycopg.Connection, Identity, str, str, list[int]], tuple[list[int], str]]


def app_context(conn: psycopg.Connection, ident: Identity, question: str, vector: str,
                pinned: list[int]) -> tuple[list[int], str]:
    """The fixed app's answer step, run for real: `retrieve` as the caller, then `context`.

    The app takes its role from the claims (no claims = anon), as for a real request. It has no
    pinned-document input, so `pinned` is dropped. Only the probed call's refusal becomes Denied;
    a refused role switch is a broken setup and propagates (ruling R6).
    """
    try:
        sources = retrieve(conn, ident.claims, question, k=K, vector=vector)
    except psycopg.errors.InsufficientPrivilege as e:
        message = e.diag.message_primary or str(e)
        if not message.startswith("permission denied for function"):
            raise
        raise Denied(message) from e
    return [s.section_id for s in sources], answer_context(sources)


def context_builder(setting: str) -> ContextBuilder:
    """`pinned_documents` picks the builder: "ignored" is the app; "service_role" is planted flaw F11,
    loaded from leakyrag/flaws/ so the flawed code never lives in rlsproof or app (CLAUDE.md §2.5)."""
    if setting == "ignored":
        return app_context
    if setting == "service_role":
        spec = importlib.util.spec_from_file_location("leakyrag_f11_flaw",
                                                      M.FLAWS / "F11_context_service_key" / "flaw.py")
        if spec is None or spec.loader is None:
            raise RuntimeError("cannot load F11's flaw.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        build: ContextBuilder = module.build
        return build
    raise ValueError(f"unknown pinned_documents setting: {setting!r}")
```

In `_synthetic`, replace the `if path.kind == "context":` block that comes after the `pooled_session` block with:

```python
    if path.kind == "context":
        q = _canary(truth, target)
        ids, text = context_builder(settings["pinned_documents"])(
            conn, ident, q, to_pgvector(hash_embed(q)), [truth.sections[target].doc_id])
        return ids + [s.id for s in truth.canary_sections() if s.canary and s.canary in text]
```

Leave the `server` branch above it unchanged (the app's login role, with no claims, through `server_conn`).

- [ ] **Step 4: Create `leakyrag/flaws/F11_context_service_key/flaw.py`**

```python
"""F11 flaw: the answer step adds the documents pinned in the request, read as service_role, which
skips RLS. Loaded by rlsproof.probes.context_builder; never imported by app/ (CLAUDE.md §2.5)."""
from __future__ import annotations

import psycopg

from app.db import as_caller
from rlsproof.identities import Identity
from rlsproof.probes import app_context


def build(conn: psycopg.Connection, ident: Identity, question: str, vector: str,
          pinned: list[int]) -> tuple[list[int], str]:
    ids, text = app_context(conn, ident, question, vector, pinned)
    with as_caller(conn, None, role="service_role") as c:
        rows = c.execute("select id, content from document_sections where document_id = any(%s) order by id",
                         (pinned,)).fetchall()
    return ids + [r[0] for r in rows], "\n\n".join([text, *(r[1] for r in rows)])
```

In the F11 README, replace the **Model** line with:
`- **Code:** the probe runs the app's own answer step (app.retrieve.retrieve, app.answer.context). The flaw is the builder in flaw.py, picked by "pinned_documents": "service_role" in settings.json.`

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/test_probes.py tests/test_attribution.py tests/test_layout.py -q`
Expected: PASS.

- [ ] **Step 6: Self-test F11 and probe the fixed app**

Run: `uv run python -m leakyrag.selftest --only F11 F11-twin` then `make probe TARGET=fixed`
Expected: `selftest: 2/2 forms as the manifest says`; probe exit 0.

- [ ] **Step 7: Lint and commit**

```bash
make lint
git add rlsproof/probes.py leakyrag/flaws/F11_context_service_key/ tests/test_probes.py
git commit -m "feat(rlsproof): context path runs the app's real answer step; F11 builder in flaw.py"
```

---

### Task 3: `edge` path, finding and `EdgeTransport`

**Files:**
- Modify: `rlsproof/discover.py:41` (add `EDGE`)
- Modify: `rlsproof/run.py:42-62` (`EDGE_FINDING`, `finding_for`), `:119` (`run_on` paths)
- Modify: `rlsproof/probes.py:40` (`FIXED_APP`), `:156-157` (`paths_for`)
- Modify: `rlsproof/transports.py` (add `EdgeTransport` after `PostgrestTransport`)
- Test: `tests/test_transports.py`, `tests/test_attribution.py`

**Interfaces:**
- Produces: `rlsproof.discover.EDGE: Path`, name `"edge:search"`, kind `"edge"`;
  `rlsproof.run.EDGE_FINDING = ("F-EDGE-SERVICE-KEY", "The Edge Function returns chunks the caller may not read", [])`;
  `rlsproof.transports.EdgeTransport(api: str, anon_key: str, tokens: dict[str, str], function: str)` with
  `name = "edge"`, `identities == frozenset({"A", "A2", "B", "revoked", "anon"})`, attribute `function: str`;
  `rlsproof.probes.FIXED_APP["edge_function"] == "search"`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_transports.py` (it already imports `httpx`, `pytest` and `Denied`; add any that are missing):

```python
from rlsproof.discover import EDGE
from rlsproof.identities import IDENTITIES
from rlsproof.transports import EdgeTransport


def _edge(handler):
    t = EdgeTransport("http://api", "anon-key", {"A": "tok-a"}, "search")
    t.http = httpx.Client(transport=httpx.MockTransport(handler))
    return t


def test_edge_rows_come_back():
    t = _edge(lambda r: httpx.Response(200, json=[{"id": 7, "content": "x"}]))
    assert t.call(IDENTITIES["A"], EDGE, {"query_text": "q"}) == [{"id": 7, "content": "x"}]


def test_edge_posts_to_the_function_with_the_callers_token():
    seen = {}

    def handler(r):
        seen.update(url=str(r.url), auth=r.headers["Authorization"], apikey=r.headers["apikey"])
        return httpx.Response(200, json=[])

    _edge(handler).call(IDENTITIES["A"], EDGE, {})
    assert seen == {"url": "http://api/functions/v1/search", "auth": "Bearer tok-a", "apikey": "anon-key"}


def test_edge_anon_sends_the_anon_key_as_bearer():
    seen = {}

    def handler(r):
        seen["auth"] = r.headers["Authorization"]
        return httpx.Response(200, json=[])

    _edge(handler).call(IDENTITIES["anon"], EDGE, {})
    assert seen["auth"] == "Bearer anon-key"


@pytest.mark.parametrize("status", [401, 403])
def test_edge_42501_is_denied(status):
    t = _edge(lambda r: httpx.Response(status, json={"code": "42501", "message": "permission denied"}))
    with pytest.raises(Denied):
        t.call(IDENTITIES["anon"], EDGE, {})


def test_edge_gateway_401_without_the_code_raises_and_hides_the_body():
    t = _edge(lambda r: httpx.Response(401, json={"msg": "secret-in-body"}))
    with pytest.raises(RuntimeError) as e:
        t.call(IDENTITIES["A"], EDGE, {})
    assert "secret-in-body" not in str(e.value) and "401" in str(e.value)


def test_edge_body_must_be_a_json_array():
    t = _edge(lambda r: httpx.Response(200, json={"id": 1}))
    with pytest.raises(RuntimeError):
        t.call(IDENTITIES["A"], EDGE, {})


def test_edge_has_no_server_or_no_token_form():
    assert _edge(lambda r: httpx.Response(200, json=[])).identities == frozenset({"A", "A2", "B", "revoked", "anon"})
```

Append to `tests/test_attribution.py`:

```python
from rlsproof.discover import EDGE
from rlsproof.probes import FIXED_APP, paths_for
from rlsproof.run import EDGE_FINDING, finding_for


def test_edge_path_has_its_own_finding():
    assert finding_for(EDGE, "cross_tenant") == EDGE_FINDING
    assert EDGE_FINDING[0] == "F-EDGE-SERVICE-KEY"


def test_edge_path_runs_only_on_the_edge_transport():
    class T:
        def __init__(self, name):
            self.name = name

    paths = [EDGE, SYNTHETIC["context"]]
    assert paths_for(T("edge"), paths) == [EDGE]
    assert paths_for(T("sql"), paths) == [SYNTHETIC["context"]]
    assert paths_for(T("postgrest"), paths) == []
    assert FIXED_APP["edge_function"] == "search"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_transports.py tests/test_attribution.py -q`
Expected: FAIL: `cannot import name 'EDGE'` / `'EdgeTransport'` / `'EDGE_FINDING'`.

- [ ] **Step 3: Implement**

`rlsproof/discover.py`, below `SYNTHETIC`:

```python
# The Edge Function search path (week 7b). Its body is filled like an RPC's arguments: tenant_id gets the
# target's tenant (the tenant move), query_text the canary, query_embedding the canary's vector.
EDGE = Path("edge:search", "edge", obj="search",
            args=(Arg("tenant_id", "bigint", False), Arg("query_text", "text", False),
                  Arg("query_embedding", "extensions.vector(384)", False)))
```

`rlsproof/run.py`, below `VIEW_BYPASS`:

```python
EDGE_FINDING = ("F-EDGE-SERVICE-KEY", "The Edge Function returns chunks the caller may not read", [])
```

In `finding_for`, before the `tenant_arg` line:

```python
    if path.kind == "edge":
        return EDGE_FINDING
```

In `run_on`, change `paths = d.paths + list(D.SYNTHETIC.values())` to `paths = d.paths + list(D.SYNTHETIC.values()) + [D.EDGE]`.

`rlsproof/probes.py`: `FIXED_APP` becomes
`{"claims_scope": "local", "pinned_documents": "ignored", "edge_function": "search"}`, and:

```python
def paths_for(t: Transport, paths: list[Path]) -> list[Path]:
    if t.name == "edge":
        return [p for p in paths if p.kind == "edge"]
    return [p for p in paths if p.kind != "edge" and (t.name == "sql" or p.kind not in SYNTHETIC)]
```

`rlsproof/transports.py`, after `PostgrestTransport`:

```python
class EdgeTransport:
    """One Edge Function over HTTP (week 7b spec §4). Signed-in identities send their token; anon sends
    the anon key. `server` and `no_token` have no Edge form (D7): their cells read n/a. `function` is
    the function's name: the fixed app's `search`, or a planted flaw's."""

    name = "edge"

    def __init__(self, api: str, anon_key: str, tokens: dict[str, str], function: str) -> None:
        self.api, self.anon_key, self.tokens, self.function = api, anon_key, tokens, function
        self.identities: frozenset[str] | None = frozenset({"A", "A2", "B", "revoked", "anon"})
        self.active_forge: str | None = None
        self.http = httpx.Client(timeout=60)

    def call(self, ident: Identity, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]:
        if path.kind != "edge":
            raise ValueError(f"the edge transport probes only edge paths, not {path.name}")
        bearer = self.tokens[ident.user] if ident.user else self.anon_key
        r = self.http.post(f"{self.api}/functions/v1/{self.function}", json=args,
                           headers={"apikey": self.anon_key, "Authorization": f"Bearer {bearer}"})
        try:
            body = r.json() if r.content else None
        except ValueError:                           # an HTML error page from the gateway
            body = None
        code = body.get("code") if isinstance(body, dict) else None
        if r.status_code in (401, 403) and code == "42501":
            raise Denied(str(body.get("message", "")) if isinstance(body, dict) else "")
        if not r.is_success:
            raise RuntimeError(f"edge {self.function}: {r.status_code} {code}")   # no body: it could carry a key
        if not isinstance(body, list):
            raise RuntimeError(f"edge {self.function}: body is not a JSON array")  # noqa: TRY004 - bad server reply
        return body

    @contextmanager
    def forged(self, ident: Identity) -> Iterator[None]:
        if ident.forge_tenant is not None:           # B_forged is not in `identities`, so never reached
            raise RuntimeError("the edge transport has no forged identity")
        yield
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_transports.py tests/test_attribution.py tests/test_probes.py tests/test_run_exit.py -q`
Expected: PASS.

- [ ] **Step 5: Lint and commit**

```bash
make lint
git add rlsproof/discover.py rlsproof/run.py rlsproof/probes.py rlsproof/transports.py tests/test_transports.py tests/test_attribution.py
git commit -m "feat(rlsproof): edge path, F-EDGE-SERVICE-KEY finding and EdgeTransport"
```

---

### Task 4: Fixed `search` Edge Function and F04 edge forms

**Files:**
- Create: `supabase/functions/search/index.ts`
- Delete: `leakyrag/flaws/F04_edge_service_key/twin.ts`
- Modify: `leakyrag/manifest.json:215-232` (F04 entry)
- Modify: `leakyrag/manifest.py` (add `edge_forms`)
- Modify: `leakyrag/stack.py:102-106` (`scratch_project` function copy)
- Test: `tests/test_stack.py:58-60`, `tests/test_layout.py`, `tests/test_manifest.py`

**Interfaces:**
- Consumes: `rlsproof.discover.EDGE.name == "edge:search"` (Task 3).
- Produces: `leakyrag.manifest.edge_forms() -> dict[str, Form]` with keys `"F04"`, `"F04-twin"`,
  `transports == ("edge",)`, `path == "edge:search"`, `sql is None`,
  `settings == {"edge_function": "f04-flaw"}` / `{"edge_function": "search"}` (amendment A2).

- [ ] **Step 1: Write the failing tests**

In `tests/test_stack.py`, keep `test_stack_flaws_are_not_plain_postgres_forms` and add:

```python
def test_f04_edge_forms():
    forms = M.edge_forms()
    assert set(forms) == {"F04", "F04-twin"}
    assert forms["F04"].settings == {"edge_function": "f04-flaw"} and forms["F04"].findings == {"F-EDGE-SERVICE-KEY"}
    assert forms["F04-twin"].settings == {"edge_function": "search"} and forms["F04-twin"].twin
    assert all(f.transports == ("edge",) and f.path == "edge:search" and f.sql is None for f in forms.values())


def test_scratch_project_serves_search_and_the_flaw(tmp_path):
    stack.scratch_project(tmp_path)
    functions = tmp_path / "supabase" / "functions"
    assert sorted(p.name for p in functions.iterdir()) == ["f04-flaw", "search"]
    assert "SERVICE_ROLE" in (functions / "f04-flaw" / "index.ts").read_text(encoding="utf-8")
```

Append to `tests/test_layout.py` (use the module's existing repo-root constant if it is not named `ROOT`):

```python
def test_fixed_edge_functions_never_use_the_service_key():
    files = list((ROOT / "supabase" / "functions").rglob("*.ts"))
    assert files, "supabase/functions/search is missing"
    for f in files:
        assert "service_role" not in f.read_text(encoding="utf-8").lower(), f
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_stack.py tests/test_layout.py tests/test_manifest.py -q`
Expected: FAIL: `module 'leakyrag.manifest' has no attribute 'edge_forms'`; `supabase/functions/search is missing`.

- [ ] **Step 3: Create the fixed function and delete the old twin**

`supabase/functions/search/index.ts`:

```ts
// The fixed app's search function: the caller's own token goes to Postgres, so RLS decides.
// tenant_id in the body is ignored. No service key here (CLAUDE.md §2.4).
Deno.serve(async (req) => {
  const { query_text, query_embedding } = await req.json();
  const r = await fetch(`${Deno.env.get("SUPABASE_URL")}/rest/v1/rpc/match_sections`, {
    method: "POST",
    headers: {
      apikey: Deno.env.get("SUPABASE_ANON_KEY")!,
      Authorization: req.headers.get("Authorization") ?? "",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ query_embedding, query_text, match_count: 5 }),
  });
  return new Response(await r.text(), { status: r.status, headers: { "Content-Type": "application/json" } });
});
```

Run: `git rm leakyrag/flaws/F04_edge_service_key/twin.ts`

- [ ] **Step 4: Manifest, `edge_forms` and the function copy**

In `leakyrag/manifest.json`, in the F04 entry: set `"path": "edge:search"`; add `"function": "f04-flaw"` to `forms.F04`; replace `"twin": "twin.ts"` with `"twin_function": "search"`. Keep `id`, `dir`, `title`, `layer`, `stack`, `findings` and `source` as they are.

In `leakyrag/manifest.py`, below `forms()`:

```python
def edge_forms() -> dict[str, Form]:
    """Stack-only flaws' forms (F04), probed on the edge transport by make leakyrag-stack. The setting
    names the function to call; the twin is the fixed app's own `search` (supabase/functions/search)."""
    out: dict[str, Form] = {}
    for f in stack_flaws():
        for fid, spec in f["forms"].items():
            out[fid] = Form(fid, f["id"], False, f["path"], None, {"edge_function": spec["function"]},
                            frozenset(f["findings"]), frozenset(spec["static"]), ("edge",))
        out[f"{f['id']}-twin"] = Form(f"{f['id']}-twin", f["id"], True, f["path"], None,
                                      {"edge_function": f["twin_function"]}, frozenset(), frozenset(), ("edge",))
    return out
```

In `leakyrag/stack.py` `scratch_project`, replace the function-copy loop (lines 102-106) with:

```python
    for f in M.stack_flaws():   # the fixed `search` function comes with the supabase/ copy above
        for spec in f["forms"].values():
            target = dest / "supabase" / "functions" / spec["function"]
            target.mkdir(parents=True)
            shutil.copyfile(M.FLAWS / f["dir"] / spec["file"], target / "index.ts")
```

If a test in `tests/test_manifest.py` requires every flaw to have a `twin` key or twin file, make it accept `twin_function` for flaws with `"stack": true`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/test_stack.py tests/test_layout.py tests/test_manifest.py -q`
Expected: PASS (the old `probe_edge` tests still pass here; Task 5 removes them).

- [ ] **Step 6: Lint and commit**

```bash
make lint
git add supabase/functions/search/index.ts leakyrag/manifest.json leakyrag/manifest.py leakyrag/stack.py tests/test_stack.py tests/test_layout.py tests/test_manifest.py
git commit -m "feat: fixed search Edge Function; F04 forms on the edge transport"
```

---

### Task 5: Stack harness runs the edge transport through `run_on`

**Files:**
- Modify: `leakyrag/stack.py` (`edge_control`, `_forms` new; `stack_forms`, `run_forms`, `form_verdict`, `run_checks`, `main`, docstring; remove `probe_edge`, `EDGE_FINDING`)
- Test: `tests/test_stack.py`

**Interfaces:**
- Consumes: `EdgeTransport`, `EDGE` (Task 3); `M.edge_forms()` (Task 4); `probes.Exact`, `probes.K`; `fill_args`, `ids_in_rows`, `query_kinds` from `rlsproof.discover`.
- Produces: `leakyrag.stack.edge_control(edge: EdgeTransport, truth: Truth, exact: probes.Exact) -> None`, which raises `RuntimeError` when a control fails (amendment A3).

- [ ] **Step 1: Write the failing tests**

In `tests/test_stack.py`: delete `_probe` and every `test_probe_edge_*` test; drop `EDGE_FINDING` from the `leakyrag.stack` import on line 14 and use the literal `"F-EDGE-SERVICE-KEY"` in the render test (lines 84-87). Replace `test_all_set_is_every_form_with_a_stack_transport` and add the rest:

```python
def test_all_set_is_every_form_with_a_stack_transport_plus_the_edge_forms():
    want = {f for f, form in M.forms().items() if set(form.transports) & set(M.STACK_TRANSPORTS)}
    assert set(stack.stack_forms("all")) == want | set(M.edge_forms())


def test_smoke_set_has_no_edge_forms():   # smoke still probes the fixed `search` function
    assert not set(stack.stack_forms("smoke")) & set(M.edge_forms())


class _Edge:
    function = "search"

    def __init__(self, answers):
        self.answers = answers

    def call(self, ident, path, args):
        return [{"id": i} for i in self.answers.get(ident.name, [])]


def _control_env(monkeypatch):
    monkeypatch.setattr(Truth, "allowed", lambda self, user, sid: sid == OWN.id)
    return Truth(sections={OWN.id: OWN, FORBIDDEN.id: FORBIDDEN}), FakeExact({OWN.canary: [OWN.id]})


def test_edge_control_passes_when_each_caller_gets_its_own_chunk(monkeypatch):
    truth, exact = _control_env(monkeypatch)
    stack.edge_control(_Edge({"A": [OWN.id], "A2": [OWN.id], "B": [OWN.id]}), truth, exact)


def test_edge_control_failure_crashes(monkeypatch):
    truth, exact = _control_env(monkeypatch)
    with pytest.raises(RuntimeError, match="control"):
        stack.edge_control(_Edge({"A": [OWN.id]}), truth, exact)
```

`OWN`, `FORBIDDEN`, `FakeExact` and `Truth` already exist in `tests/test_stack.py`. If `FakeExact` has no `valid`, add:
`def valid(self, kinds, query, target): return target in self._topk.get(query, [])`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_stack.py -q`
Expected: FAIL: `module 'leakyrag.stack' has no attribute 'edge_control'`; the all-set test misses `F04` and `F04-twin`.

- [ ] **Step 3: Implement in `leakyrag/stack.py`**

Imports: add `from rlsproof.discover import EDGE, fill_args, ids_in_rows, query_kinds` and `from rlsproof.identities import IDENTITIES`; add `EdgeTransport` to the `rlsproof.transports` import. Delete `EDGE_FINDING` and `probe_edge`.

Add:

```python
def edge_control(edge: EdgeTransport, truth: Truth, exact: probes.Exact) -> None:
    """Each signed-in caller with a readable canary must get it back from the function first: an expired
    token or a function that serves nothing would otherwise read as clean (week 7b amendment A3)."""
    kinds = query_kinds(EDGE)
    for name in ("A", "A2", "B"):
        own = next((s for s in truth.canary_sections()
                    if truth.allowed(name, s.id) and exact.valid(kinds, s.canary or "", s.id)), None)
        if own is None:
            raise RuntimeError(f"edge control: no readable, valid canary for {name}")
        rows = edge.call(IDENTITIES[name], EDGE, fill_args(EDGE, truth, own.id, probes.K))
        if own.id not in ids_in_rows(rows, truth):
            raise RuntimeError(f"edge control failed: {name} did not get its own chunk back from {edge.function}")


def _forms() -> dict[str, M.Form]:
    return {**M.forms(), **M.edge_forms()}
```

`stack_forms`, last line:

```python
    return [f for f, form in M.forms().items() if set(form.transports) & set(M.STACK_TRANSPORTS)] + list(M.edge_forms())
```

`run_forms`, loop body:

```python
    for variant in ["fixed", *forms]:
        form = None if variant == "fixed" else _forms()[variant]
        truth = prepare(work, dsn, form.sql if form else None, (api, env["SERVICE_ROLE_KEY"], password))
        settings = {**probes.FIXED_APP, **(form.settings if form else {})}
        with psycopg.connect(dsn, autocommit=True) as conn, pooler_connect() as pooled:
            ts: list[Transport] = []
            # signed in per variant: tokens expire after about an hour
            tokens = {u: sign_in(api, anon, u, password) for u in ("A", "A2", "B", "revoked")}
            if "postgrest" in transports:
                ts.append(PostgrestTransport(api, anon, tokens, conn, password))
            ts += [SqlTransport(name, pooled, None) for name in transports if name.startswith("supavisor")]
            if "edge" in transports and (form is None or "edge" in form.transports):
                edge = EdgeTransport(api, anon, tokens, settings["edge_function"])
                edge_control(edge, truth, probes.Exact(conn))
                ts.append(edge)
            reports[variant] = run_on(variant, conn, None, truth, settings, ts, PROBES_PER_PATH, False, out, git_sha())
    return reports
```

`form_verdict`: `check(M.forms()[variant], report)` → `check(_forms()[variant], report)`.

`run_checks`: delete the `token = sign_in(...)` line and the two `probe_edge` checks; `checks` starts with the two `probe_pooler` checks.

`main`: the transaction-mode run becomes
`tx = run_forms(env, work, forms, ["postgrest", "supavisor-tx", "edge"], out / "tx", password)`;
the session-mode run gets only forms without the edge transport:
`session = run_forms(env, work, [f for f in forms if "edge" not in _forms()[f].transports], ["supavisor-session"], out / "session", password)`.
Docstring first line: "Checks that need the real Supabase stack: the Edge Function (fixed `search`, F04), F05 through Supavisor, and every form with a stack transport on PostgREST and Supavisor in both pool modes."

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_stack.py -q` then `make lint`
Expected: PASS; lint clean.

- [ ] **Step 5: Smoke run on the stack**

Run: `make leakyrag-stack STACK_SET=smoke PROBES=30`
Expected: exit 0. `results/<date>-<sha>/stack-smoke/tx/fixed.md` has `edge:search@edge` cells for A, A2, B, revoked and anon (server and no_token n/a) and a leak-bound row for `edge:search` on `edge` with 0 leaks.
If anon crashes with status 401 and no `42501` code (the gateway, not PostgREST, refused it), write the status and code in `docs/repro.md` and stop: whether that counts as denied is the user's decision.

- [ ] **Step 6: Commit**

```bash
git add leakyrag/stack.py tests/test_stack.py
git commit -m "feat(leakyrag): stack probes the edge transport through run_on; probe_edge removed"
```

---

### Task 6: Docs and the 7b exit

**Files:**
- Modify: `CLAUDE.md` §5, §6, §7, §12
- Modify: `docs/flaws.md` (F04, F11 rows), `leakyrag/flaws/F04_edge_service_key/README.md`
- Create: `results/<date>-<sha>/…` (committed run output)

- [ ] **Step 1: Docs**

- CLAUDE.md §6: `match_sections(query_embedding vector(384), query_text text, k int)` → `match_sections(query_embedding vector(384), query_text text, match_count int default 5)`.
- CLAUDE.md §5: the Fixed schema row's "Now" adds `supabase/functions/search/`; the Flaws row notes F11's `flaw.py` and that F04's twin is `supabase/functions/search`.
- CLAUDE.md §7: F04 status "have (`leakyrag/`; edge transport on the Supabase stack, leak bound)"; F11 status "have (`leakyrag/`; probed through the app's real answer step)".
- F04 README: **Twin** → "the fixed app's `supabase/functions/search`". After Step 2, replace the "Observed, not probed" and "Probed" lines with what the run showed for anon and the signed-in identities, linked to the results file.
- `docs/flaws.md`: F04 and F11 rows say how they are probed now.
- CLAUDE.md §12: the phase line records week 7b's exit; "Next" names the roadmap's next week.

- [ ] **Step 2: Run the exit**

```bash
make lint && make test && make bench && make probe TARGET=fixed && make leakyrag-selftest && make leakyrag-stack STACK_SET=all
```

Expected: every command exits 0. Check by hand:
- the `make probe` report's leak bound has a `context` row with N = `PROBES`;
- `results/<date>-<sha>/stack/tx/fixed.md`: `edge:search` on `edge` not short, 0 leaks;
- `results/<date>-<sha>/stack/tx/F04.md`: F-EDGE-SERVICE-KEY with leaks; `F04-twin.md` clean.

- [ ] **Step 3: Commit results and docs**

```bash
git add CLAUDE.md docs/flaws.md leakyrag/flaws/F04_edge_service_key/README.md results/
git commit -m "docs: week 7b edge and context probes, results"
```

Paste the tail of every exit command into the summary (CLAUDE.md §2.8).

---

## Reviewers (CLAUDE.md §11)

- Task 1: `ecc:rag-pipeline-reviewer` + `ecc:fastapi-reviewer`.
- Tasks 2, 3, 5: `ecc:python-reviewer` + `ecc:silent-failure-hunter`.
- Tasks 2 and 4 (F11 and F04; no flaw in `app/` or `supabase/`): `ecc:security-reviewer`.
