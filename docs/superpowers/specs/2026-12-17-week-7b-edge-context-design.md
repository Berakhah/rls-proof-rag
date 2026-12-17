# Week 7b design: Edge Function and answer-context probes

Date: 2026-12-17. Roadmap row: week 7 in `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`.
Week 7 is split in two (week 7a spec, D1). Week 7a covers the recall study. This spec covers the
other half of the row: Edge Function and answer-context probes.

## Goal

Turn two paths that are today checked once, or through a model, into probed paths with a leak bound:

- **Answer context.** `rlsproof` probes a copy of the answer step (`probes.build_context`), not
  the app's own code. After 7b the `context` path runs the real `app.retrieve.retrieve` and
  `app.answer.context`.
- **Edge Function.** `leakyrag/stack.py` checks F04 and its twin once, as user B only
  (`probe_edge`). The fixed app has no Edge Function. After 7b the fixed app has one, and an
  `edge` transport probes it, the F04 flaw and the F04 twin as every identity, with the same cells
  and leak bound as the other transports.

## Decisions

| ID | Decision | Reason |
|----|----------|--------|
| E1 | The fixed app gets an Edge Function `supabase/functions/search/index.ts`; `rlsproof` gets an `edge` transport | Chosen by the user. A transport with nothing fixed to point at would give a bound only for the F04 twin |
| E2 | The context probe calls the real app code in-process, as each manifest identity, with no LLM and no HTTP server | Chosen by the user. Over HTTP the identity is the demo `X-Demo-User` header, not a real JWT, and only the answer is visible, not the text sent to the LLM |
| E3 | The edge transport runs inside `make leakyrag-stack`; the context path runs in `make probe` and `make bench` | Chosen by the user (approach A). `stack.py` already starts a scratch stack, creates users, signs them in and serves functions. Cost: Edge numbers exist only when the stack target runs |
| E4 | Judge context by section ids in the sources and canary tokens in the text sent to the LLM, never by the answer | `_extractive` skips canary sentences, so a clean answer proves nothing. CLAUDE.md §2.1 |
| E5 | `retrieve` takes an optional precomputed `vector`; the verifier passes its 384-dim hashing vector | The exact top-k check (CLAUDE.md §2.3) must use the same vector as the probe. fastembed vectors are not what `Exact` checks |
| E6 | `retrieve` stops catching anon's `InsufficientPrivilege`; `ask` catches it and answers NOT_FOUND | Through the real code a refused anon would read as clean, not denied. The app's reply does not change |
| E7 | F11 becomes a Python builder in `leakyrag/flaws/F11_context_service_key/flaw.py`; the twin is the fixed app's builder | CLAUDE.md §2.5: flaws live only in `leakyrag/flaws/`. The app never takes pinned document ids |
| E8 | The F04 twin becomes the fixed `search` function (same code, one copy) | The twin is the fixed app, as for F11 |
| E9 | No new exit codes | The `edge` and `context` rows use the existing outcomes and exits 0/1/3/4 |
| E10 | If 7b misses its exit, the Edge part is cut first and the context probe ships alone | Roadmap: "scope is cut from the end (Edge Function path first …)" |

## Components

### 1. App seam: `app/answer.py`, `app/retrieve.py`

- `context(sources: list[Source]) -> str` returns the exact `Sources:` block the LLM receives
  (today built inline in `_llm`). `_llm` calls it, so the probe and the app cannot drift apart.
- `retrieve(conn, claims, question, k=4, vector: str | None = None)`. `None` keeps today's
  behavior: embed the question with fastembed. A given vector is used as is, and fastembed is not
  called.
- `retrieve` lets `psycopg.errors.InsufficientPrivilege` through for every role. `ask` catches it
  for anon only and returns NOT_FOUND with no sources (E6).

### 2. Context probe: `rlsproof/probes.py`

- `build_context` is removed. In its place:
  `ContextBuilder = Callable[[psycopg.Connection, Identity, str, str, list[int]], str]`
  with arguments connection, identity, question, vector and pinned document ids.
- The fixed builder (an adapter in `rlsproof`) calls `app.retrieve.retrieve` as the caller, with the
  vector given, then `app.answer.context`. It drops the pinned ids: the app has no such input.
- Only the probed statement's refusal becomes `Denied`, as `_probed` does today (ruling R6). A
  refused role switch propagates.
- F11's `flaw.py` builder returns the fixed builder's text plus the pinned documents' sections,
  read as `service_role`. The manifest entry for F11 changes `file` to `flaw.py` and `twin` to
  the fixed builder. `settings.json` and `twin.settings.json` are deleted.
- The judging does not change: a leak is a section id outside the ground-truth ACL in the sources,
  or a canary token of such a section in the text.

### 3. Fixed Edge Function: `supabase/functions/search/index.ts`

- The code of today's F04 twin: forward the caller's `Authorization` header, call
  `/rest/v1/rpc/match_sections` with the anon key as `apikey`, ignore `tenant_id` from the body.
- The body sent to `match_sections` uses the real argument names
  `{query_embedding, query_text, match_count}`
  (`supabase/migrations/20261216000000_rag_app.sql:31`).
- `leakyrag/flaws/F04_edge_service_key/twin.ts` is deleted; the manifest's F04 twin points at
  `supabase/functions/search`.
- The service key never appears in this function (CLAUDE.md §2.4).

### 4. `EdgeTransport`: `rlsproof/transports.py`

- `name = "edge"`, path kind `edge`. `call` POSTs
  `{tenant_id, query_text, query_embedding}` to `{api}/functions/v1/{fn}`. `tenant_id` is the
  target section's tenant: the tenant move used for text tenant arguments.
- Callers: A, A2, B and revoked with their signed-in tokens (`sign_in`); anon with the anon key
  as bearer. `server` and `no_token` have no Edge form and read n/a, as on PostgREST (D7).
- Responses:
  - 200 with a JSON array: the rows, judged by `id`.
  - 401 or 403 with body code `42501`: `Denied`. On the fixed app this is what PostgREST returns
    for anon, which has no grant on `match_sections`, and the function passes it on.
  - Any other status, a gateway 401 without `42501`, or a body that is not a JSON array:
    `RuntimeError` with the status and code only. The body is never put in a message or a log,
    because it could carry a key.
- Control: before its cells run, each signed-in identity that has an allowed canary must get its
  own chunk back from the function. If it does not, all of that identity's probes on that function
  are invalid. This catches an expired token or a function that serves nothing.

### 5. Stack harness: `leakyrag/stack.py`

- Serves `search`, `f04-flaw` and `f04-twin`.
- Runs `EdgeTransport` through `probes.run_all` and `probes.leak_bound`, `PROBES` per path, like
  the other transports. `STACK_SET=smoke` probes `search` only; `all` adds the F04 flaw and twin.
- `probe_edge` is removed; F04's finding comes from the normal attribution.
- F04 gets probed as anon for the first time. The F04 README's "observed, not probed" line is
  replaced by what the run shows, linked to the results file.

## Data flow

Context, for each identity and target canary:
1. take the canary's hashing vector;
2. check `Exact`: if the canary is not in the true top-k, the probe is invalid;
3. run the builder as the caller with that vector and the target's document as the pinned id;
4. judge the returned text and sources against the manifest ACL.

Edge: the same, with the function's rows in place of the builder's text.

## Outputs

- `make probe` and `make bench`: the `context` row now comes from the real answer code. It keeps
  its finding (F-CONTEXT-BYPASS), static check S10, per-path N and leak bound.
- `make leakyrag-stack`: `<target>@edge` rows in `results/<date>-<sha>/stack/` (or `stack-smoke/`)
  with N, clean, leaks, denied, invalid, gone and the 95% upper bound.
- Exit codes: 0 clean, 1 leak, 3 invalid, 4 crash (E9).

## Testing

Tests are written first. pytest only: no SQL changes, so no pgTAP.

- `EdgeTransport` with `httpx.MockTransport`, no stack:
  - 200 with an array returns the rows;
  - 401/403 with `42501` raises `Denied`;
  - a gateway 401 without the code raises `RuntimeError`, and the message does not contain the body;
  - a body that is not an array raises `RuntimeError`;
  - a failed control makes that identity's probes invalid.
- App seam:
  - `context(sources)` equals the user message `_llm` sends (capture `urlopen`);
  - `retrieve` lets anon's `InsufficientPrivilege` through (this replaces the assertion in
    `tests/test_retrieve.py:30` that anon gets `[]`);
  - `ask` still returns NOT_FOUND for anon;
  - with `vector=` given, fastembed is not called.
- Context probe, on the database:
  - the fixed builder is clean for every identity, and anon reads as denied;
  - the F11 `flaw.py` builder leaks; the F11 twin is clean;
  - the existing layout test still fails if `app/` reads with the service key.
- Edge: the stack run is the test. F04 flaw leaks, F04 twin and `search` are clean, an anon row is
  present for each.

## Exit

```
make lint && make test && make bench && make probe TARGET=fixed && make leakyrag-selftest && make leakyrag-stack STACK_SET=all
```

- `make bench` and `make probe` show the `context` path probed through the real answer code, with
  its N.
- The stack run shows `search@edge` clean with N >= `PROBES` per identity, and F04 leaking.
- Results are committed under `results/`. Every number in README and docs links to them.

## Reviewers (CLAUDE.md §11)

- Probes and transport: `ecc:python-reviewer` + `ecc:silent-failure-hunter`.
- App seam: `ecc:rag-pipeline-reviewer` + `ecc:fastapi-reviewer`.
- F04 and F11 changes, and no flaw in `app/` or `supabase/`: `ecc:security-reviewer`.

## Docs to update

CLAUDE.md §5 (layout: `supabase/functions/`, F11 files), §6 (`match_count`, not `k`), §12 (phase
line); F04 and F11 READMEs; `docs/flaws.md`.

## Order

The spec and the plan are written while the week 7a calibration runs, docs only, on branch
`feat/week-7b-edge-context` (worktree `rls-proof-rag-wk7b`, from `dfb0b86`). Code starts after
7a merges; the branch is rebased onto it first.

## Amendments at plan time

Found while reading the code for the plan (`docs/superpowers/plans/2026-12-17-week-7b-edge-context.md`).
Where these differ from the sections above, these win.

| ID | Amendment | Reason |
|----|-----------|--------|
| A1 | F11 keeps `settings.json` and `twin.settings.json`; `"pinned_documents"` picks the builder (`"ignored"` = the app, `"service_role"` = `flaw.py`). Only the flawed code moves, from `rlsproof/probes.py` into `flaw.py`. A builder returns `(section ids, text)`, not text only | The setting already drives static check S10 and the layout test. The flawed branch lived in `rlsproof`, against CLAUDE.md §2.5; now it does not |
| A2 | F04 stays a stack-only flaw (`"stack": true`) and keeps `index.ts`. `M.edge_forms()` builds F04 and F04-twin with an `edge_function` setting (`f04-flaw` / `search`); the twin is the fixed `search` function. `FIXED_APP` gets `"edge_function": "search"` | The same settings mechanism as F05 and F11; the plain self-test needs no change |
| A3 | A failed Edge control raises `RuntimeError` (exit 4), not invalid probes | Less code, and a broken function can never read as clean or be skipped |
| A4 | The Edge path is one fixed `Path("edge:search", "edge")` whose arguments are `tenant_id`, `query_text`, `query_embedding`; it runs only on the `edge` transport. The exit check is `edge:search` on `edge` not short (N = `PROBES` per path and transport, as for every path), not N per identity | Argument filling, the validity check, judging and the leak bound then work unchanged |

## Out of scope

- An LLM in any probe or test.
- The FastAPI HTTP layer (`/ask`) as a probed path.
- The Edge Function path in a plain `make probe` without a stack.
- Concurrency probes on the Edge Function.
