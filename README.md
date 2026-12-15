# RLS-Proof RAG

**A multi-tenant RAG app on Postgres + pgvector, and a CI harness that checks from database state whether retrieval returns a chunk the caller may not read. On the fixed schema (`supabase/migrations/`): 0 leaks in 3,000 probes; 95% upper bound 0.10% for this probe set ([report](results/2026-12-15-c164719/fixed.md)).**

Supabase recommends row level security (RLS) for permission-aware RAG. OWASP lists cross-tenant leakage in shared vector stores as LLM08:2025. But RLS on a RAG app can fail quietly: a `SECURITY DEFINER` search function, a view without `security_invoker`, a policy that trusts `user_metadata`, claims that stick to a pooled connection. Tools that test through the chatbot only see what the model chooses to repeat. This one checks the rows.

```
$ python -m app.demo

amir asks: What is the contracted rate with Sealine Freight?       # Amir works at the clinic, not at Blue Harbor
  fixed -> I could not find this in the documents you can access.
  leaky -> Contracted rate with Sealine Freight is 1,850 dollars per container to Djibouti, valid until the end of March.
```

## What's here

| Part | What it is |
|---|---|
| `app/` | The RAG app: chunking, embeddings, pgvector HNSW + full-text hybrid retrieval (reciprocal-rank fusion), answers with `[n]` citations, a FastAPI endpoint. |
| `supabase/migrations/` | The schema the app should ship: forced RLS on every table, a per-document ACL (owner or shared group), revocation by deleting the membership, cascade deletes, invoker-only functions and views, no anon access. |
| `variants/leaky` | **LeakyRAG**: the same app with [10 planted flaws](docs/flaws.md) (F01–F03, F05–F07, X01–X04; F07 is partial; F04 and F08–F12 are planned). |
| `rlsproof/` | The checker: executed probes over 6 retrieval paths × 8 scenarios, 8 static catalog checks, a randomised leak bound, and a recall-under-RLS benchmark. |

The LeakyRAG table below is the frozen v0.1 result (`results/legacy-v0.1/`, pgvector 0.6.0, v0.1 leaky schema). The fixed-schema result is a new run at commit c164719 on pgvector 1.0.0 ([report](results/2026-12-15-c164719/fixed.md), [env](results/2026-12-15-c164719/env.json)). The same run raises the same 10 findings on the leaky variant ([report](results/2026-12-15-c164719/leaky.md)); some counts in the two RPC columns differ from the table below by one or two chunks.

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

**Fixed schema: 0 findings, 0 static findings, 0 leaks in 3,000 randomised cross-boundary probes** (1,002 table, 1,004 view and 994 RPC probes; [report](results/2026-12-15-c164719/fixed.md)). Splinter at its pinned commit on the same schema raises none of `auth_rls_initplan`, `extension_in_public` or `unindexed_foreign_keys` ([raw rows](results/2026-12-15-c164719/splinter-fixed.csv), a re-run on the current migrations). That gives a 95% upper bound of 0.10% on the per-probe leak rate (rule of three). Two caveats. The 3,000 probes include ones that Postgres denied outright, because anon has no grants on the fixed variant. And the bound is one pooled figure, not one per path. Both are fixed in week 3. This is a bound on these probes against this schema, not proof that the app can't leak.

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

The same index with no filter gets 99.50% (0.6.0) and 99.75% (1.0.0). On 0.6.0, every query from the two smaller tenants came back with fewer than 10 results. On 1.0.0, no query did (0 / 40 in every row). At default settings the tiny tenant's recall is 83.25%, against 99.75% unfiltered; `relaxed_order` raises it to 96.00% in that run. Check your pgvector version with `select extversion from pg_extension where extname = 'vector'`. The vectors are synthetic clustered data, not real embeddings.

## How a leak is decided

1. Build a fresh database: the shim, then `supabase/migrations/` and an owner overlay (fixed) or `variants/leaky/schema.sql` (leaky).
2. Seed 2 tenants, 4 users (one revoked) and 9 documents covering every access rule. Each document also gets a **canary chunk** with a unique token, so a probe query for that token puts it at the top of the results if the caller can see it.
3. Delete one document the way the app's admin path does.
4. Call every path as every scenario's caller: direct table read (PostgREST), the retrieval RPC, the tenant-parameter RPC, a view, the table-owner role, and two requests on one pooled connection.
5. A returned section id is a leak if the **oracle** says this caller may not read it. The oracle is plain Python written from the seed data. It never asks the database, so a wrong policy can't make the oracle wrong too. No LLM is involved.
6. Static checks read the catalog: definer functions on RAG tables (S01), views without `security_invoker` (S02), RLS not enabled or not forced (S03), `using (true)` policies (S04), policies on `user_metadata` (S05), anon grants (S06), chunks without a cascading foreign key (S07), session-scoped claims (S08).

`python -m rlsproof.run` exits 1 on any finding, so it can gate a pull request.

## Quickstart

Needs [uv](https://docs.astral.sh/uv/) (it installs Python 3.12) and Postgres with pgvector.

```bash
make setup
make db
export RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"

uv run python -m app.demo        # same questions against fixed and leaky
make bench                # leaky variant: must be caught
make probe TARGET=fixed   # fixed variant: exits 0
make recall               # recall-under-RLS benchmark
make test                 # every planted flaw caught, fixed variant clean

uv run python -m app.api --reset   # build the demo database from the sample corpus, serve on :8000
make e2e                           # ask 20 questions; every citation must be a returned chunk
# ingest your own files: uv run python -m app.ingest FILE... --tenant N --owner USER [--groups g1,g2]
curl -s localhost:8000/ask -H 'X-Demo-User: amir' -H 'Content-Type: application/json' \
     -d '{"question": "What is the contracted rate with Sealine Freight?"}'
```

Demo users: `alice` (clinic, clinical group), `amir` (clinic, billing group), `rita` (clinic, revoked), `bob` (logistics, ops group).

## Limits (read these)

- **Plain Postgres with a Supabase shim, not a live Supabase stack yet.** `db/00_supabase_shim.sql` reproduces the roles (`anon`, `authenticated`, `service_role`) and `auth.uid()` / `auth.jwt()` the way PostgREST sets them. The paths are tested by calling SQL the way PostgREST would. The fixed schema is also tested with pgTAP on the Supabase CLI stack (`make pgtap`). The probes do not run there yet.
- **Two embedders.** The app embeds with fastembed 0.10.0 `BAAI/bge-small-en-v1.5` (384 dims; file sha256 pinned in `app/embed.py`, cached in `.cache/fastembed`). The verifier and pytest use a 384-dim hashing embedder, so they are deterministic and need no model download (`embedder` in [env.json](results/2026-12-15-c164719/env.json)). The security oracle doesn't depend on embedding quality; the canary tokens make sure a visible chunk is found.
- **Answers are extractive by default** (they quote the best sentences and cite them). Set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` (any OpenAI-compatible server) to generate answers with an LLM. Retrieval and the security checks don't change.
- **Scope:** Postgres/pgvector retrieval paths only. No prompt injection, no other vector databases, and no Edge Function path yet.
- The demo API picks the user from an `X-Demo-User` header. A real deployment verifies a Supabase JWT.
- Supabase's own Security Advisor may flag some of the static issues (S01–S03). Not compared yet.

## Related work

- [wardowl](https://github.com/muzakkirhussain011/wardowl) *enforces* permission-aware retrieval across many vector stores. This project *verifies* the deployed database. The two work together.
- [promptfoo](https://www.promptfoo.dev/docs/red-team/plugins/) red-team plugins (`rbac`, `bola`, `rag-document-exfiltration`) test through the model with LLM grading. A leak the model never repeats is invisible to them; here it is a returned row id.

## Roadmap

1. Run against a local Supabase stack (`supabase start`) over PostgREST and Edge Functions.
2. "Scan your repo" mode: point it at a project's `supabase/migrations`, generate the identities and canaries from its schema, and output SARIF.
3. Revocation and deletion latency for synced sources (Drive, Storage), with time-to-unretrievable percentiles.
4. More planted flaws: claims read from `raw_user_meta_data` in a helper function, `BYPASSRLS` service connections, policies on the wrong command.

## How this was built

I designed the threat model, the flaw list, the oracle and the test rules. Claude Code wrote a large part of the code under my direction, and I reviewed and ran every change. The LeakyRAG numbers come from `results/legacy-v0.1/` (v0.1 commands, `python -m harness.run`). The fixed-schema numbers come from `results/2026-12-15-c164719/`.

## License

Apache-2.0
