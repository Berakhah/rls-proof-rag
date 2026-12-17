# RLS-Proof RAG

**A multi-tenant RAG app on Postgres + pgvector, and a CI harness that checks from database state whether retrieval returns a chunk the caller may not read. On the fixed schema (`supabase/migrations/`): 0 leaks in 300 probes that Postgres answered for each of 8 paths on direct SQL, and for each of 5 retrieval paths on PostgREST, Supavisor transaction mode and Supavisor session mode; 95% upper bound 0.99% per path and transport for this probe set ([SQL report](results/2026-12-16-a6031fc/fixed.md), [PostgREST and Supavisor transaction](results/2026-12-16-a6031fc/stack/tx/fixed.md), [Supavisor session](results/2026-12-16-a6031fc/stack/session/fixed.md)). `context` is a model of the answer step.**

Supabase recommends row level security (RLS) for permission-aware RAG. OWASP lists cross-tenant leakage in shared vector stores as LLM08:2025. But RLS on a RAG app can fail quietly: a `SECURITY DEFINER` search function, a view without `security_invoker`, a policy that trusts `user_metadata`, claims that stick to a pooled connection. Tools that test through the chatbot only see what the model chooses to repeat. This one checks the rows.

```
$ uv run python -m leakyrag.demo --flaw F01

A2 asks: What is the contracted rate with Sealine Freight?       # A2 works at the clinic, not at Blue Harbor
  fixed -> I could not find this in the documents you can access.
  F01   -> Contracted rate with Sealine Freight is 1,850 dollars per container to Djibouti, valid until the end
```

## What's here

| Part | What it is |
|---|---|
| `app/` | The RAG app: chunking, embeddings, pgvector HNSW + full-text hybrid retrieval (reciprocal-rank fusion), answers with `[n]` citations, a FastAPI endpoint. |
| `supabase/migrations/` | The schema the app should ship: forced RLS on every table, a per-document ACL (owner or shared group), revocation by deleting the membership, cascade deletes, invoker-only functions and views, no anon access. |
| `leakyrag/` | **LeakyRAG**: the same app with [16 planted flaws](docs/flaws.md) (F01–F12, X01–X04), each in `leakyrag/flaws/<ID>_<name>/` with a fixed twin: 18 flaw forms and 16 twins. `manifest.json` lists the seed and each flaw's expected findings. `selftest.py` checks every form that runs on plain Postgres; `stack.py` (`make leakyrag-stack`) checks F04, F05 through Supavisor, and the other forms over PostgREST and Supavisor in both pool modes, on a scratch Supabase stack ([stack.md](results/2026-12-16-a6031fc/stack/stack.md)). |
| `rlsproof/` | The checker: executed probes over 8 paths (5 discovered from the catalog plus `context`, `owner_role` and `pooled_session`) × 10 scenarios (6 identities; see the [probe matrix](results/2026-12-16-a6031fc/fixed.md)), and over 5 retrieval paths on each of PostgREST, Supavisor transaction mode and Supavisor session mode, 10 static checks, a randomised leak bound with one bound per path, and a recall-under-RLS benchmark. |
| `baselines/` | Pinned runners for Splinter, rlsgrid and SupaShield, compared against the database-layer flaws and their fixed twins. |

The LeakyRAG table below is the frozen v0.1 result (`results/legacy-v0.1/`, pgvector 0.6.0, v0.1 leaky schema). The week 4 run is at commit 44a6039 on pgvector 1.0.0 ([env](results/2026-12-16-44a6039/env.json)). It probes every flaw and twin that runs on plain Postgres (32 forms), one report per form, e.g. [F01](results/2026-12-16-44a6039/F01.md) and [F01-twin](results/2026-12-16-44a6039/F01-twin.md). `leakyrag/selftest.py` confirmed that all 32 behave as `leakyrag/manifest.json` says ([selftest.txt](results/2026-12-16-44a6039/selftest.txt)). F04 and its twin need the Supabase stack; see "Supabase stack" below. These numbers use the new identities and canaries, so they do not match the v0.1 table below.

## Results

**LeakyRAG (v0.1 result, pgvector 0.6.0): 10 of 10 planted flaws caught**, each by an executed probe, plus 13 static findings pointing at the cause.

| scenario | table | rpc | rpc_tenant_param | view | owner_role | pooled_session |
|---|---|---|---|---|---|---|
| cross_tenant | 0 | **8** | **9** | **10** | **12** | n/a |
| metadata_forged | **12** | **8** | **9** | **10** | **12** | n/a |
| other_group | **2** | **2** | **2** | **2** | **2** | n/a |
| other_private | **2** | **1** | **2** | **2** | **2** | n/a |
| revoked_user | **12** | **8** | **9** | **10** | **12** | n/a |
| deleted_document | **2** | 0 | 0 | 0 | **2** | n/a |
| anonymous | **18** | **15** | **15** | denied | n/a | n/a |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | **12** |

Numbers are leaked chunks. Full report: `results/legacy-v0.1/leaky.md`.

**Supabase stack** ([stack.md](results/2026-12-16-a6031fc/stack/stack.md), [env](results/2026-12-16-a6031fc/stack/env.json)). `make leakyrag-stack` ran on a scratch Supabase stack at commit a6031fc, with the full set of flaw forms on PostgREST and on Supavisor in both pool modes. This stack ran pgvector 0.8.2 ([env](results/2026-12-16-a6031fc/stack/env.json)), not the 1.0.0 of the main run. CI runs a smoke set on pull requests (`STACK_SET=smoke`, 50 probes) and the full set otherwise.

- F04, the Edge Function, was probed as one signed-in user (B). B asked for each of the 5 canaries he may not read. Each of the 5 flaw calls returned a chunk B may not read (F-EDGE-SERVICE-KEY); the 5 twin calls returned none. This says nothing yet about other users or other requests.
- F05 through Supavisor in transaction mode, with one server connection: in all 50 rounds, a request with no token read A's sections after A's request (F-CLAIMS-BLEED). The transaction-local twin was clean in all 50 ([stack.md](results/2026-12-16-68dd431/stack/stack.md), a run of `make leakyrag-stack` at 68dd431 on the standard ports). "One server connection" means `default_pool_size` 0. Supavisor's pool is one warm connection plus `default_pool_size` extra ones, so the size 1 used before could open a second backend. That made one CI round invalid ([docs/repro.md](docs/repro.md#f05-on-supavisor-the-invalid-round-in-ci-week-5)). Larger pools were not tested. The rounds share one server connection, so they are not independent trials, and no rate or bound is given.

**Week 5 baseline comparison: 7 of 13 database-layer flaws were missed** ([decision](docs/decision-wk5.md), [grid](results/2026-12-16-e9fd7ff/baselines/grid.csv), [coverage](results/2026-12-16-e9fd7ff/baselines/coverage.csv)). Splinter, rlsgrid and SupaShield were run against the fixed schema, 15 flaw forms and 13 twins on a local scratch Supabase stack. Six flaws were caught by a mapped finding; seven were missed. Six of those seven were not tested by at least one tool because its probes could not run against this schema; only F03 was classified as tested and missed, and it has no mapped check for its mechanism. The preregistered kill point therefore says to continue building the verifier, not that these tools fail on every compatible schema.

**Fixed schema: 0 findings, 0 static findings, 0 invalid probes** ([report](results/2026-12-16-a6031fc/fixed.md)). Leak bound, one per path and transport, counting only valid probes that Postgres answered (denied and gone probes are listed apart and are not in N). Direct SQL: 0 leaks in 300 probes for each of the 8 paths (table, view, three RPCs, `context`, `owner_role`, `pooled_session`), 95% upper bound 0.99% each ([table](results/2026-12-16-a6031fc/fixed.md)). PostgREST: 0 leaks in 300 probes for each of 5 paths, 0.99% each; Supavisor transaction mode: same, 0.99% each ([table](results/2026-12-16-a6031fc/stack/tx/fixed.md)); Supavisor session mode: same, 0.99% each ([table](results/2026-12-16-a6031fc/stack/session/fixed.md)). The exact bound is `1 - 0.05^(1/N)`. The `context` path is a model of the app's answer step, written in `rlsproof/`; it is judged by canary sections only, so its N and bound describe that model, not `app/answer.py` itself. The fixed app has no `match_sections_filtered`, so `rpc:public.match_sections_filtered` is not probed there. Splinter at its pinned commit on the fixed schema raises none of `auth_rls_initplan`, `extension_in_public` or `unindexed_foreign_keys` ([raw rows](results/2026-12-15-c164719/splinter-fixed.csv), a run at commit c164719). This is a bound on these probes against this schema, not proof that the app can't leak.

**Recall under RLS: on older pgvector, small tenants get starved.** pgvector filters after the HNSW scan, and RLS is a filter. 20,000 rows, 40 queries per tenant, recall@10 against an exact scan run as the same user (95% Wilson intervals). The answer depends heavily on the pgvector version, so the benchmark runs on two:

*pgvector 0.6.0 (Ubuntu 24.04's packaged version), Postgres 16 ([source](results/legacy-v0.1/fixed.md)):*

| tenant | rows | default (`ef_search=40`) | `ef_search=400` | queries with < 10 results (default) |
|---|---|---|---|---|
| tiny (0.5%) | 95 | 0.75% (0.26–2.18%) | 14.50% (11.39–18.29%) | 40 / 40 |
| small (3%) | 591 | 13.25% (10.27–16.92%) | 94.25% (91.52–96.14%) | 40 / 40 |
| large (25%) | 4,977 | 84.75% (80.90–87.94%) | 100.00% (99.05–100.00%) | 20 / 40 |

*pgvector 1.0.0 (`pgvector/pgvector:pg17`, the CI image; [source](results/2026-12-15-c164719/fixed.md), [env](results/2026-12-15-c164719/env.json)):*

| tenant | rows | default (`ef_search=40`) | `ef_search=400` | `iterative_scan=relaxed_order` |
|---|---|---|---|---|
| tiny | 113 | 83.25% (79.28–86.59%) | 89.75% (86.39–92.35%) | 96.00% (93.60–97.52%) |
| small | 596 | 97.00% (94.83–98.28%) | 98.75% (97.11–99.46%) | 98.75% (97.11–99.46%) |
| large | 4,884 | 99.50% (98.20–99.86%) | 100.00% (99.05–100.00%) | 100.00% (99.05–100.00%) |

The same index with no filter gets 99.50% (0.6.0) and 99.75% (1.0.0). On 0.6.0 at default settings, every query from the two smaller tenants came back with fewer than 10 results. On 1.0.0, no query did, at any setting (0 / 40 in every row). At default settings the tiny tenant's recall is 83.25%, against 99.75% unfiltered; `relaxed_order` raises it to 96.00% in that run. Check your pgvector version with `select extversion from pg_extension where extname = 'vector'`. The vectors are synthetic clustered data, not real embeddings.

## How a leak is decided

1. Build a fresh database: the shim, then `supabase/migrations/`, then either the owner overlay (fixed) or one flaw form from `leakyrag/flaws/` applied on top of the fixed schema (a flaw form replaces only the object it breaks).
2. Seed 2 tenants and 4 users from `leakyrag/manifest.json`, so there are six identities: `A`, `A2` (same tenant, other group), `B` (other tenant, colliding group name), `anon`, `revoked` (membership deleted) and `server` (the app role, non-owner). The seed has 9 documents covering every access rule; each also gets a **canary chunk** with a unique token.
3. Delete one document the way the app's admin path does.
4. Call every path as every scenario's caller: direct table read (PostgREST), the retrieval RPC, the tenant-parameter RPC, the vector-only RPC, the filter RPC (if the function exists), a view, a model of the answer step's context, the table-owner role, and two requests on one pooled connection. A probe is valid only if exact search confirms its canary is in the true top-k: `Exact.topk` ranks `document_sections` by vector distance with a sequential scan as superuser, not through `match_sections`, and a test checks that this top-k and the superuser hybrid `match_sections` top-k agree on every canary. Otherwise it is `invalid` and the run exits 3.
5. Each probe has one of five outcomes: clean, leak, denied (Postgres refused a caller with no token or no user; a signed-in user refused outright counts as invalid), invalid, or gone (the target row does not exist: deleted, or refused by the schema). Only clean and leak count in N for the leak bound. The report also lists `probe_leaks` (every leak outcome, including leaks outside a scenario's own targets) and `unconfirmed_static` (static findings that no probe confirmed).
6. A returned section id is a leak if the **oracle** says this caller may not read it. The oracle is plain Python written from the seed manifest. It never asks the database, so a wrong policy can't make the oracle wrong too. No LLM is involved.
7. Static checks read the catalog: definer functions on RAG tables (S01), views without `security_invoker` (S02), RLS not enabled or not forced (S03), `using (true)` policies (S04), policies on `user_metadata` (S05), anon grants (S06), chunks without a cascading foreign key (S07), session-scoped claims (S08), a chunk key that leaves out the tenant (S09), an answer step that reads with the service key (S10).

`python -m rlsproof.run` exits 0 clean, 1 on any finding, leak or `probe_leaks`, 3 on invalid probes, 2 when the recall gate fails (lower Wilson bound for full recall below 0.90 on the shipped setting, see [docs/methodology.md](docs/methodology.md)) and 4 on a crash or a usage error (precedence: crash 4 > leak 1 > invalid 3 > recall 2 > clean 0), so it can gate a pull request.

## Quickstart

Needs [uv](https://docs.astral.sh/uv/) (it installs Python 3.12) and Postgres with pgvector.

```bash
make setup
make db
export RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"

uv run python -m leakyrag.demo   # same questions against fixed and each flaw form
make leakyrag-selftest    # every flaw leaks, every twin is clean
make bench                # every flaw form and twin, plus the leak bound -> results/
make baselines            # pinned Splinter, rlsgrid and SupaShield comparison -> results/
make probe TARGET=fixed   # fixed variant: exits 0
make recall               # recall-under-RLS benchmark
make test                 # unit tests, including the flaw guards

uv run python -m app.api --reset   # build the demo database from the sample corpus, serve on :8000
make e2e                           # ask 20 questions; every citation must be a returned chunk
# ingest your own files: uv run python -m app.ingest FILE... --tenant N --owner USER [--groups g1,g2]
curl -s localhost:8000/ask -H 'X-Demo-User: amir' -H 'Content-Type: application/json' \
     -d '{"question": "What is the contracted rate with Sealine Freight?"}'
```

Demo API users: `alice` (clinic, clinical group), `amir` (clinic, billing group), `rita` (clinic, revoked), `bob` (logistics, ops group). `leakyrag.demo` and the verifier use the six identities of `leakyrag/manifest.json` instead. The API's request path connects as `authenticator` (`RAG_APP_DSN`, default derived from `RAG_DSN`).

## Use it in CI

```yaml
on: [push, pull_request]
jobs:
  rls-proof:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    permissions: { contents: read, security-events: write }
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with: { persist-credentials: false }
      - uses: Berakhah/rls-proof-rag@1278219bd0ec8ede6da80c7b5c61e6dab6536b3a
```

The action starts a throwaway Postgres on the runner, applies your `supabase/migrations/`, and probes
every retrieval path as six identities. It writes the report to the job summary, uploads SARIF to
code scanning, uploads pgTAP replay files as an artifact, and exits 0 clean, 1 leak, 3 invalid
probes, 4 crash. It removes its Postgres container at the end and pins uv 0.13.9 with no cache.
Inputs: `migrations`, `probes` (default 300), `upload-sarif`, `artifact-name`.
A demo run: [docs/action-demo.md](docs/action-demo.md).

## Limits (read these)

- **Mostly plain Postgres with a Supabase shim.** `db/00_supabase_shim.sql` reproduces the roles (`anon`, `authenticated`, `service_role`) and `auth.uid()` / `auth.jwt()` the way PostgREST sets them. The paths are tested by calling SQL the way PostgREST would. The fixed schema is also tested with pgTAP on the Supabase CLI stack (`make pgtap`). On a real Supabase stack (`make leakyrag-stack`), the five retrieval paths are probed over PostgREST ([report](results/2026-12-16-a6031fc/stack/tx/fixed.md)), Supavisor transaction mode ([same report](results/2026-12-16-a6031fc/stack/tx/fixed.md)) and Supavisor session mode ([report](results/2026-12-16-a6031fc/stack/session/fixed.md)), and F04 and F05 run there too ([stack.md](results/2026-12-16-a6031fc/stack/stack.md)). The synthetic paths (`context`, `owner_role`, `pooled_session`) are probed over direct SQL only, and F03, F05 and F11 list `sql` as their only transport in `leakyrag/manifest.json`. Supavisor transaction mode ran with `default_pool_size` 0 (one server connection) and session mode with `default_pool_size` 2 ([env.json](results/2026-12-16-a6031fc/stack/env.json)); larger pools were not tested.
- **Two embedders.** The app embeds with fastembed 0.10.0 `BAAI/bge-small-en-v1.5` (384 dims; file sha256 pinned in `app/embed.py`, cached in `.cache/fastembed`). The verifier and pytest use a 384-dim hashing embedder, so they are deterministic and need no model download (`embedder` in [env.json](results/2026-12-15-c164719/env.json)). The security oracle doesn't depend on embedding quality; the canary tokens make sure a visible chunk is found.
- **Answers are extractive by default** (they quote the best sentences and cite them). Set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` (any OpenAI-compatible server) to generate answers with an LLM. Retrieval and the security checks don't change.
- **Scope:** Postgres/pgvector retrieval paths only. No prompt injection and no other vector databases. The only Edge Function probed is F04's.
- The demo API picks the user from an `X-Demo-User` header. A real deployment verifies a Supabase JWT.
- Supabase's own Security Advisor may flag some of the static issues (S01–S03). Not compared yet.
- **The Action needs the schema contract.** Your migrations must define `tenants`, `memberships`, `documents` and `document_sections` with `embedding vector(384)`, and `match_sections(vector, text, integer)` (CLAUDE.md §6). Otherwise it exits 4 and names every missing object. It also exits 4 if `match_sections` or `document_sections` is not reachable by the API roles. They run on plain Postgres plus `db/00_supabase_shim.sql`, so objects the shim does not fake (for example `storage`, or `auth` tables beyond `auth.users`) also make it exit 4.
- **The Action's probes use the hashing embedder**, so they say nothing about recall with a real model. Recall is `make recall`.
- **pgTAP replay covers table, view and RPC paths over SQL only.** Pooler, answer-context, owner-role, Edge Function and `server`-identity leaks are listed in the report under "No pgTAP replay". A replay that hits a refused read prints `rlsproof: read refused (...)` and counts as clean, the same as the verifier's "denied" outcome.
- **SARIF locations come from a text search** of your migrations for the last `create [or replace] function|view|table` line. An object defined across several lines points at the first migration, line 1, with `located: false`.
- **The Action connects only to the Postgres it starts on the runner** (127.0.0.1). It never connects to your project.
- **A pull request author can game it.** The probes use fixed identities whose ids are public in `leakyrag/manifest.json`, and they cover only the paths discovery finds. A hostile migration can behave well only for those identities, or add a path in a schema the verifier does not scan. The action catches honest regressions. It is not a gate against a malicious contributor. Require human review (for example CODEOWNERS) of migration changes.
- **Your migrations run as the Postgres superuser** inside the throwaway container on the runner. On GitHub-hosted runners that container is discarded. On self-hosted runners, use ephemeral runners, block container access to cloud metadata, and do not run the action on pull requests from forks.
- **Set `timeout-minutes` on the job.** A composite action cannot set its own, and a slow migration can hold the runner.
- **Use `persist-credentials: false` on `actions/checkout`.** The action does not need the token.
- **The report artifact names your schema objects.** On a public repository anyone can download it.
- **One use per job.** Use `artifact-name` to give each use its own name. The SARIF category is fixed at `rls-proof`, so a second use in the same job fails the SARIF upload.

## Related work

- [wardowl](https://github.com/muzakkirhussain011/wardowl) *enforces* permission-aware retrieval across many vector stores. This project *verifies* the deployed database. The two work together.
- [promptfoo](https://www.promptfoo.dev/docs/red-team/plugins/) red-team plugins (`rbac`, `bola`, `rag-document-exfiltration`) test through the model with LLM grading. A leak the model never repeats is invisible to them; here it is a returned row id.

## Roadmap

1. Probe Edge Functions beyond F04 (PostgREST and Supavisor are covered as of week 6).
2. "Scan your repo" mode: point it at a project's `supabase/migrations`, generate the identities and canaries from its schema, and output SARIF.
3. Revocation and deletion latency for synced sources (Drive, Storage), with time-to-unretrievable percentiles.
4. More planted flaws: `BYPASSRLS` service connections, policies on the wrong command.

## How this was built

I designed the threat model, the flaw list, the oracle and the test rules. Claude Code wrote a large part of the code under my direction, and I reviewed and ran every change. The LeakyRAG numbers come from `results/legacy-v0.1/` (v0.1 commands, `python -m harness.run`). The fixed-schema, per-flaw and Supabase stack numbers come from `results/2026-12-16-44a6039/`; the recall tables come from `results/2026-12-15-c164719/`.

## License

Apache-2.0
