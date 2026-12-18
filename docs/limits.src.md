# Limits

Read this page before you rely on any number in this repo. Every result number below links to the file in `results/` that holds it. The rest of the page is rules the code follows and facts about what was not tested.

## What the numbers mean

A "0 leaks" result is a bound for one probe set. It is not proof that no leak exists. Example: the fixed schema had {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].leak | | d !nolink}} leaks in {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d}} valid probes on `match_sections` over direct SQL. The 95% upper bound on the leak rate is {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].upper_95 | | .2% !nolink}} for this probe set (same file). The bound is for the identities, queries and paths in the probe set. A leak outside them is not covered.

- N is counted per path and per transport. Each path has its own N and its own bound.
- Only valid probes count in N. A probe is valid when exact search confirms its canary is in the true top-k. Invalid probes are reported and the run exits 3.
- Probes that were denied (the database refused the read) or gone (the row was deleted) are reported next to N. They are not in N. For `match_sections` over SQL, the run had {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].denied | | d}} denied and {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].gone | | d !nolink}} gone probes besides its valid ones.
- A leak is a canary chunk ID or canary token that the seed manifest says an identity may not see. The verifier never judges by LLM text.

## What is tested where

- **Mostly plain Postgres with a Supabase shim.** `db/00_supabase_shim.sql` fakes the roles (`anon`, `authenticated`, `service_role`) and `auth.uid()` / `auth.jwt()` the way PostgREST sets them. The verifier calls SQL the way PostgREST would. It is not PostgREST itself.
- **The fixed schema is also tested with pgTAP** on the Supabase CLI stack (`make pgtap`).
- **A real Supabase stack runs only in `make leakyrag-stack`.** There, the five retrieval paths are probed over PostgREST and Supavisor, and F04 and F05 run too. Pooler setup: {{results/2026-12-16-a6031fc/stack/env.json | pooler.tx | | s !nolink}}; {{results/2026-12-16-a6031fc/stack/env.json | pooler.session | | s !nolink}} (both from [env.json](../results/2026-12-16-a6031fc/stack/env.json)). Larger pools were not tested.
- **Some paths run over direct SQL only.** These are `context`, `owner_role` and `pooled_session`. F03, F05 and F11 list `sql` as their only transport in `leakyrag/manifest.json`.
- **The `server` identity's context probe checks `match_sections` row IDs only.** It does not read the assembled LLM context for that identity. See its row in [fixed.md](../results/2026-12-18-ad4a82e/fixed.md).
- **pgvector version** in the stack run: {{results/2026-12-16-a6031fc/stack/env.json | pgvector | | s}}. The plain-Postgres probes and all recall builds ran on pgvector {{results/2026-12-18-ad4a82e/env.json | pgvector | | s}}. Behavior of iterative scans depends on it.
- **The demo API picks the user from an `X-Demo-User` header.** A real deployment verifies a Supabase JWT.
- **F05 was tested through Supavisor only with one server connection** (`default_pool_size` 0). Larger pools were not tested. See [stack.md](../results/2026-12-16-a6031fc/stack/stack.md).
- **Together, the three baselines (Splinter, SupaShield, rlsgrid) did not catch some of the 13 database-layer flaws.** A flaw counts as missed when no tool flags it for its mechanism. Most misses are "not tested": a check for that behavior did not run. That is not the same as "cannot detect". rlsgrid was "inapplicable" on this schema, which is not a miss. The counts and the kind of each miss are in `docs/decision-wk5.md` and [coverage.csv](../results/2026-12-16-e9fd7ff/baselines/coverage.csv); this page does not repeat them.

## Recall

- **One corpus and one model.** The recall study uses the sample corpus and `BAAI/bge-small-en-v1.5`. Other corpora and models can behave differently.
- **The recall gate passes since 2026-12-18, on one corpus and one machine.** The gate needs the lower Wilson bound of full recall to be at least 0.90. After the fix, the tiny tenant passed in {{results/2026-12-18-48250cb-recall/gate.csv | tenant=tiny | passes | d}} of {{results/2026-12-18-48250cb-recall/gate.csv | tenant=tiny | builds | d !nolink}} builds. Before it, the tiny tenant passed in {{results/2026-12-17-69b2468/calibration/gate.csv | tenant=tiny | passes | d}} of {{results/2026-12-17-69b2468/calibration/gate.csv | tenant=tiny | builds | d !nolink}}. The rule was registered before the builds (`docs/methodology.md` section 4).
- **The fix costs latency for small tenants.** In the run that ran alone, the tiny tenant's p50 was {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=tiny setting=shipped | p50_ms | .0f}} ms with the shipped search and {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=tiny setting=iterative | p50_ms | .0f !nolink}} ms with iterative scans alone.
- **Nothing is known about tenants smaller than 0.5% of the table.** pgvector stops an iterative scan after about 20,000 rows (`hnsw.max_scan_tuples`), so a much smaller tenant can still miss rows.
- **Agreement between runs.** The first test (one build per run) was NOT MET: in large/partial_literal, [runC](../results/2026-12-17-893a4ea-confirm/runC/recall.csv) and [runD](../results/2026-12-17-893a4ea-confirm/runD/recall.csv) differed by more than the tolerance in [tolerance.csv](../results/2026-12-17-69b2468/calibration/tolerance.csv). See `docs/methodology.md` section 5. The pre-registered 5-build test was MET: [compare.txt](../results/2026-12-18-438d515-agree/compare.txt) says "agree", and the tolerances are in [tolerance.csv](../results/2026-12-18-438d515-agree/tolerance.csv). It is one pair of runs. It does not prove the means are stable.
- **The gate covers only the `shipped` cell**, which is the vector-only search with 10 results. A pass says nothing about other settings or sizes (`docs/methodology.md` section 4).
- **The search functions return at most 200 results, and `match_sections_for_tenant` at most 50.** A larger or null `match_count` gets the maximum, with no error. This caps results, not request rate. It was added after the recorded recall builds (`supabase/migrations/20261218100000_result_cap.sql`); CI repeats the recall gate with it on `main`, nightly and manual runs, not on pull requests.
- **Recall of the hybrid `match_sections` is not measured.** Reciprocal rank fusion has no exact-scan ground truth (`docs/methodology.md` section 6).
- **Partial-index cells show planner use only.** They do not show that partial indexes are a fix (`docs/methodology.md` section 6).
- **The latency warm-up does not fully warm the cache.** The query plans still show reads from outside shared buffers (`docs/methodology.md` section 5).
- **Latency is client wall time** against a local container. It is not a production figure and not comparable across cells (`docs/methodology.md` section 5, "Latency limits").
- **Two embedders.** The app uses fastembed with the real model. The verifier and pytest use a 384-dim hashing embedder, so they are deterministic and need no download. The security check does not depend on embedding quality, because canary tokens make sure a visible chunk is found.

## The Action

- **The schema contract.** Your migrations must define `tenants`, `memberships`, `documents` and `document_sections` with `embedding vector(384)`, and `match_sections(vector, text, integer)`. Otherwise the Action exits 4 and names every missing object. It also exits 4 if `match_sections` or `document_sections` is not reachable by the API roles. Objects the shim does not fake (for example `storage`, or `auth` tables beyond `auth.users`) also make it exit 4.
- **The probes use the hashing embedder.** They say nothing about recall with a real model. Recall is `make recall`.
- **pgTAP replay covers table, view and RPC paths over SQL only.** Pooler, answer-context, owner-role, Edge Function and `server`-identity leaks are listed in the report under "No pgTAP replay". A replay that hits a refused read prints `rlsproof: read refused (...)` and counts as clean, the same as the verifier's "denied" outcome.
- **SARIF locations come from a text search** of your migrations for the last `create [or replace] function|view|table` line. An object defined across several lines points at the first migration, line 1, with `located: false`.
- **A pull request author can game it.** The probes use fixed identities whose IDs are public in `leakyrag/manifest.json`. They cover only the paths discovery finds. A hostile migration can behave well only for those identities, or add a path in a schema the verifier does not scan. The Action catches honest regressions. It is not a gate against a malicious contributor. Require human review (for example CODEOWNERS) of migration changes.
- **Your migrations run as the Postgres superuser** inside a throwaway container on the runner. On GitHub-hosted runners the container is discarded. On self-hosted runners, use ephemeral runners, block container access to cloud metadata, and do not run the Action on pull requests from forks.
- **The Action connects only to the Postgres it starts on the runner** (127.0.0.1). It never connects to your project.
- **`git_sha` can be `nogit`** in the demo run, because the Action runs from a checkout without git metadata (`docs/action-demo.md`).
- **The report artifact names your schema objects.** On a public repository anyone can download it.
- **One use per job.** The SARIF category is fixed at `rls-proof`, so a second use in the same job fails the SARIF upload. Use `artifact-name` to give each use its own report name.

## Scope

- Postgres and pgvector retrieval paths only. No prompt injection and no other vector databases.
- The only Edge Function probed is F04's, and its fixed twin.
- Answers are extractive by default (they quote and cite the best sentences). With `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` set, any OpenAI-compatible server can write the answer. Retrieval and the security checks do not change.
