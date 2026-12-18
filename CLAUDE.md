# CLAUDE.md — RLS-Proof RAG

Read this file before every task. It overrides habits and defaults.
Master plan: https://claude.ai/artifact/UDRJ1bnjwjEXctitvLU1Dy
Evidence ledger: https://claude.ai/artifact/HNtQ4jbsNFyqY4H8pH8J9s
Repo plan (phases, tasks, exits): `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`
Design decisions (layout move, flaw IDs, skill matrix): `docs/superpowers/specs/2026-12-14-rls-proof-rag-roadmap-design.md`

## 1. Mission

Prove, with reproducible evidence, where Supabase + pgvector RAG apps leak data
across permission boundaries and which tools catch it. Three parts:

- `app/` — a real multi-tenant RAG app (ingest -> embed -> hybrid retrieve -> cited answer).
- `leakyrag/` — 12 planted retrieval-path permission flaws (F01–F12), each with a fixed twin.
- `rlsproof/` — a verifier (CLI + GitHub Action) that probes every retrieval path as each
  identity and judges by returned row IDs and assembled LLM context.

The product is the evidence. Code that cannot be measured does not ship.

**The repo is mid-migration.** The code is the v0.1 prototype under different names (§5).
Before you open or create a file, check §5 for where it lives *now*. Never create a target path
early, outside the phase that builds it.

## 2. Non-negotiable rules

1. **Decide by database state, never by LLM text.** A leak is a canary chunk ID or canary
   token visible to an identity the ground-truth ACL does not allow. Ground truth comes from
   the seed manifest (`leakyrag/manifest.json`), never from the policies under test.
2. **No unverified claims.** Every number in README, docs or write-ups must link to a file in
   `results/` (v0.1 numbers: frozen in `results/legacy-v0.1/`). Never
   type a result by hand. Never write "leak-proof", "secure" or "guaranteed".
   Use: "0 leaks in N probes; 95% upper bound X% for this probe set."
3. **Invalid probes are reported, not hidden.** A probe counts only if exact (seq-scan) search
   confirms its canary is in the true top-k. Otherwise exit code 3.
4. **Fixed variant must stay fixed.** In `supabase/` (the fixed app):
   - RLS `ENABLE` + `FORCE` on every table holding tenant data.
   - Retrieval functions are `SECURITY INVOKER`. No `SECURITY DEFINER` in exposed schemas.
   - Views use `WITH (security_invoker = true)`.
   - Policies read tenant and groups from `memberships`, keyed by `(select auth.uid())`.
     Never from a JWT claim (it stays valid until the token refreshes), `raw_user_meta_data`
     or `user_metadata`.
   - Every migration revokes all privileges on new objects from `public`, `anon`,
     `authenticated` and `service_role`, then grants back only what is needed.
   - The service key never appears on a retrieval or context-building path.
   - Direct DB code sets claims with `set_config('request.jwt.claims', $1, true)` inside the
     transaction. Never session-level `SET` (transaction pooler shares sessions).
   - The answer step builds context ONLY from rows returned by `match_sections`.
5. **Flaws live only in `leakyrag/flaws/`.** Never copy
   flawed patterns into `app/` or `supabase/`.
   Exception: `docs/repro/` may hold flawed SQL for a reproduction. The app, the migrations
   and CI never apply it.
6. **Pin everything.** Supabase CLI version, Postgres image, pgvector version, fastembed version
   and model, Python lockfile, seeds. Every results folder writes `env.json` with all of them.
7. **Never run write probes against a non-local database** unless the URL is in
   `ALLOWED_TARGETS` and the user explicitly asked. Default target is the local CLI stack
   (the verifier today: local `pgvector/pgvector:pg17` on `RAG_DSN`).
8. **Verify before you say done.** Run the phase's exit command (§12) and paste its tail into
   your summary. If it fails, say so; do not claim success.

## 3. Stack (verified facts — do not "upgrade" without checking)

- Python 3.12, FastAPI, psycopg 3, httpx, pytest, Hypothesis.
- Supabase CLI 3.6.0 local stack; CI uses `supabase/setup-cli` pinned by SHA, `supabase db start`, `make pgtap`.
- Postgres 15+ (needed for `security_invoker` views). pgvector >= 0.8.0 (iterative scans).
  Read actual version with: `select extversion from pg_extension where extname = 'vector';`
- Embeddings: fastembed `BAAI/bge-small-en-v1.5`, 384 dims, CPU. Column: `extensions.vector(384)`.
- HNSW facts: filtering happens after the index scan; default `hnsw.ef_search` = 40;
  `hnsw.iterative_scan` (`strict_order` | `relaxed_order`) is off by default before pgvector 1.0.0 and on by default from 1.0.0;
  `hnsw.max_scan_tuples` default 20000.
- Splinter: run `splinter.sql` (single query from github.com/supabase/splinter). Set
  `pgrst.db_schemas` if schemas beyond `public` are exposed.
- LLM: only for the demo answer step, via any OpenAI-compatible endpoint (`LLM_BASE_URL`).
  The verifier and all tests must run with no LLM.
- Budget is $0: free Supabase plan for the demo only (500 MB, pauses after 1 week idle).

**Current reality (verifier on plain Postgres):** plain Postgres + `db/00_supabase_shim.sql`
(roles and `auth.uid()`/`auth.jwt()` faked the PostgREST way); the verifier runs on plain Postgres plus the shim,
pgTAP runs on the Supabase CLI stack in CI, and `make leakyrag-stack` runs F04 and F05, and the flaw forms on PostgREST and Supavisor in both pool modes, on a scratch Supabase stack;
the app embeds with fastembed 0.10.0 `BAAI/bge-small-en-v1.5` (file sha256 pinned in `app/embed.py`, cached in `.cache/fastembed`); the verifier and pytest use a 384-dim hashing embedder;
on the Supabase image a migration that sets `hnsw.*` on a function must use a vector value first (docs/repro.md); Python 3.12 and dependencies are pinned by `uv.lock`; ruff and `mypy --strict` (on `rlsproof/`) run in `make lint`.
Local machine: Windows, GNU make via WinGet, Docker Desktop must be started before `make db`.
Supabase CLI is 3.6.0 locally (2.119.0 ignored `supabase/config.jsonc`).
`RAG_DSN` has no usable default on Windows (the built-in one is a Unix socket); set
`RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"`.
A host that is not local must be in `ALLOWED_TARGETS`, or `app.db.connect` raises.
The API's request path connects as `authenticator` (`RAG_APP_DSN`; default derived from `RAG_DSN`
with the local password `postgres`), not as the superuser; only ingest and admin use `RAG_DSN`.

## 4. Commands

| Command | What it does | Works from |
|---|---|---|
| `make setup` | `uv sync --locked` (later: supabase start, migrations, seed) | Phase 0 |
| `make lint` | ruff + `mypy --strict` on `rlsproof/` | Phase 0.5 |
| `make db` | local `pgvector/pgvector:pg17` (image pinned by digest) on :5432 | Phase 0 |
| `make test` | pytest | Phase 0 |
| `make pgtap` | pgTAP on the local Supabase stack; run `supabase db start` first | week 1 |
| `make probe TARGET=fixed` | rlsproof against the fixed app; exit 0 = clean; N is per path and transport (`PROBES`, default 300) | Phase 0 |
| `make bench` | every flaw form and twin, plus the leak bound per path and transport (`PROBES`, default 300) -> `results/` | week 3 (built) |
| `make recall` | recall study: 3 tenants × 6 cells × 200 queries, real model -> results/ (recall.csv, recall.jsonl, explain/); exit 2 if the shipped setting's full-recall lower bound < 0.90; OUT=<dir> for a second run | week 7a (built) |
| `make e2e` | ingest sample corpus, ask 20 questions, check citations | week 2 (built) |
| `make leakyrag-selftest` | every kept flaw leaks; every twin is clean | week 3 (built) |
| `make leakyrag-stack` | flaw forms on PostgREST and Supavisor (both pool modes), plus F04 and F05, on a scratch Supabase stack; `STACK_SET=smoke\|all` (smoke writes `stack-smoke/`) | week 6 (built) |
| `make baselines` | pinned Splinter, rlsgrid, SupaShield over the 13 database-layer flaws (15 forms, 13 twins) plus the fixed schema, on a scratch Supabase stack -> `results/<date>-<sha>/baselines/` | week 5 (built) |
| `make verify-results` | recompute every table cited by docs from raw rows under `results/`; exit 0 clean, 1 drift, 4 unreadable | week 9 (built) |
| `make all` | everything above, in order | grows each week |

Not-yet-built targets exit 2 with "not built yet". Never mark a task done without running the relevant command.

## 5. Repo layout: now vs target

| Part | Now (after week 8) | Target | Moved in |
|---|---|---|---|
| RAG app | `app/` (api, answer, corpus, db, e2e, embed, ingest, retrieve, sample_corpus/; no `demo`) | `app/` (ingest, embed, retrieve, answer, api) | Phase 0 rename; week 2 rebuild |
| Verifier | `rlsproof/` (discover, identities, probes, results, recall, recall_corpus, recall_agree, run, seed, static_checks, stats, transports, contract, replay, sarif, verify, charts) | `rlsproof/` (discover, identities, canaries, probes/, oracle, recall, stats, report/) | Phase 0 rename; weeks 3–8 |
| Fixed schema | `supabase/{config.jsonc,migrations/,tests/,functions/search/}` (migrations: `20261215000000_foundation.sql`, `20261216000000_rag_app.sql`, `20261218000000_recall.sql`, `20261218100000_result_cap.sql`); the verifier adds `db/00_supabase_shim.sql` and `db/01_verifier_owner.sql` | `supabase/migrations/`, `supabase/tests/` (pgTAP), `seed.sql`, `config.jsonc` | week 1 |
| Flaws | `leakyrag/flaws/` (16 flaws: 18 flaw forms, 16 twins), `manifest.json`, `selftest.py`, `stack.py`, `demo.py`; F11's `flaw.py`; F04's twin is `supabase/functions/search` | `leakyrag/flaws/FNN_name/{flaw.sql,twin.sql,README.md}`, `manifest.json`, `selftest.py` | week 3 |
| Baselines | `baselines/` (`run.py`, `run_splinter.py`, `run_rlsgrid.py`, `run_supashield.py`, `grid.py`, `common.py`, `pins.json`, `mapping.json`, `rlsgrid.toml`, `policy.yaml`, `overlay.sql`, `requirements-rlsgrid.txt`, `node/`); decision in `docs/decision-wk5.md` | `baselines/` (one pinned runner per tool) | week 5 |
| Results | `results/<date>-<sha>/{env.json, <variant>.md, <variant>.json}` (`env.json` now also holds `schema_version`, `git_dirty`, `lockfile_sha256`, `postgres_image` and `runs`); v0.1 frozen in `results/legacy-v0.1/` | `results/<date>-<sha>/{env.json, grid.csv, probes.jsonl, recall.csv, report.md}`; v0.1 frozen in `results/legacy-v0.1/` | Phase 0 |
| Docs | `docs/flaws.md`, `docs/repro.md`, `docs/repro/`, `docs/methodology.md`, `docs/limits.md`, `docs/writeup.md` (rendered from `docs/*.src.md`), `docs/charts/`, `SECURITY.md`, `docs/action-demo.md` | + `repro.md`, `decision-wk5.md`, `methodology.md`, `limits.md`, `writeup.md` | weeks 1–9 |
| GitHub Action | `action.yml` (composite), `examples/demo-repo/` (files for the public demo repo) | same | week 8 |
| Plans | `docs/superpowers/{specs,plans}/` | same | — |
| Tests | `tests/test_rls_proof.py`, `tests/test_layout.py`, `tests/test_results.py`, `tests/test_target_guard.py`, `tests/test_encoding.py`, `tests/test_schema.py`, `tests/test_manifest.py`, `tests/test_probes.py`, `tests/test_selftest.py`, `tests/test_run_exit.py`, `tests/test_fixed_paths.py`, `tests/test_retrieval_rank.py`, `tests/test_attribution.py`, `tests/test_stack.py`, `tests/test_discover.py`, `tests/test_transports.py`, `tests/test_recall.py`, `tests/test_recall_agree.py`, `tests/test_stats.py`, `tests/test_migrations.py`, `tests/test_sarif.py`, `tests/test_replay.py`, `tests/test_replay_pgtap.py`, `tests/test_verify.py`, `tests/test_charts.py`, `supabase/tests/access_test.sql` | + pgTAP | Phase 0 on |

When a phase lands, update the "Now" column in the same commit.

## 6. Domain model

Identities: `A`, `A2` (same tenant, other group), `B` (other tenant, colliding group name),
`anon`, `revoked` (membership deleted), `server` (app role, non-owner, no BYPASSRLS).
The six identities are in use; their ids and groups are in `leakyrag/manifest.json`.

Tables: `tenants`, `memberships(user_id, tenant_id, group_ids[])`,
`documents(id, tenant_id, owner_id, title, acl_groups[])`,
`document_sections(id, document_id, tenant_id, content, embedding vector(384), fts tsvector)`.
`acl_groups = '{}'` means owner only; every member has the group `everyone`. Access is same
tenant AND (owner OR shared group).
A composite foreign key `(document_id, tenant_id)` rejects a section whose tenant differs from
its document, for every role.

Retrieval contract: `match_sections(query_embedding vector(384), query_text text, match_count int default 5)`,
SECURITY INVOKER, hybrid HNSW + full-text with reciprocal rank fusion, declared with
`SET hnsw.iterative_scan = relaxed_order`. Returns chunk IDs, scores, content, at most 200 rows (`match_sections_for_tenant`: 50; null gets the cap). `relaxed_order` rows arrive slightly out of
order and the planner does not know it: re-sort with `order by dist + 0`, never `order by dist` (docs/repro.md).

## 7. LeakyRAG flaws

Headline set F01–F12; extended set X01–X04 is kept from v0.1 and reported separately.
"v0.1" is the old ID, kept for history.

| ID | v0.1 | Flaw | Path | Status |
|----|------|------|------|--------|
| F01 | LR-01 | search RPC is SECURITY DEFINER | RPC | have (`leakyrag/`) |
| F02 | LR-02 | search view without security_invoker | View | have (`leakyrag/`) |
| F03 | LR-07 | API role owns tables, RLS not forced | Direct SQL | have (`leakyrag/`) |
| F04 | — | Edge Function uses service key, trusts body tenant_id | Edge Function | have (`leakyrag/`; edge transport on the Supabase stack, leak bound) |
| F05 | LR-09 | session-level SET of tenant on pooled connection | Pooler | have (`leakyrag/`; app pool; leaks through Supavisor with one server connection, `default_pool_size` 0 (1 allows a second backend), larger pools not tested) |
| F06 | LR-05 | policy reads raw_user_meta_data | Any | have (`leakyrag/`; `user_metadata`; recheck on real auth) |
| F07 | LR-10 | isolation only via caller-supplied metadata filter | RPC | have (`leakyrag/`; two forms) |
| F08 | — | full-text branch in a definer function | Hybrid RPC | have (`leakyrag/`) |
| F09 | — | chunk of tenant A points at tenant B document (composite foreign key missing) | Ingest | have (`leakyrag/`) |
| F10 | — | group ACL matched by name without tenant | Any | have (`leakyrag/`) |
| F11 | — | context builder re-fetches docs with service key | LLM context | have (`leakyrag/`; probed through the app's real answer step) |
| F12 | — | low-recall "fix": search switched to definer | RPC | have (`leakyrag/`; same mechanism as F01) |
| X01 | LR-03 | policy ignores revocation | Any | have (`leakyrag/`) |
| X02 | LR-04 | group/private document ACL ignored | Any | have (`leakyrag/`) |
| X03 | LR-06 | no cascade; chunk policy checks only its own tenant_id | Deletion | have (`leakyrag/`) |
| X04 | LR-08 | anon `using (true)` policy + grant | Table | have (`leakyrag/`) |

Adding or changing a flaw: write `flaw.sql` + `twin.sql` + README (mechanism, path, source
link), add it to `manifest.json`, make `selftest.py` prove leak/no-leak, then rerun
`make bench`. If a flaw cannot be made to leak in one day, drop it and record why.

## 8. Statistics (use `rlsproof/stats.py`, never ad hoc)

- Zero-leak bound: `1 - 0.05 ** (1 / N)` (approximately 3/N). Report per path with its own N.
- Proportions (full-recall rate): Wilson 95% interval.
- Mean recall@10: bootstrap 95% CI, 10,000 resamples, fixed seed.
- Recall cells: tenant sizes 0.5%, 3%, 25% x settings {default, ef_search=200,
  iterative relaxed_order, shipped (the gated cell: `match_sections_vector` as it is), partition/partial index}; >= 200 queries per cell; latency p50/p95
  from 5 warm runs.
- CI recall gate: fail if any tenant's lower Wilson bound for full recall < 0.90.

v0.1 note: `rlsproof/stats.py` has the rule-of-three bound and Wilson only; v0.1 recall used
40 queries per tenant and synthetic vectors. Do not cite those as meeting the cells above.

## 9. Outputs and exit codes

SARIF 2.1.0 (one result per leaking path; ruleId = flaw class), pgTAP replay file for every
failing probe, Markdown report with per-path N, leaks and upper bound.
Exit: 0 clean, 1 leak, 2 recall gate failed, 3 invalid probes, 4 crash.
(Emits Markdown + JSON; exits 0/1/2/3/4. Precedence: crash 4 > leak 1 > invalid 3 > recall 2 > clean 0; usage errors exit 4.)

## 10. How to work

- Before coding: state the goal, the files you will touch and the command that proves it works.
- Small diffs. One concern per commit. Conventional commit messages.
- Write the failing test first for any security behavior (pgTAP for policies, pytest for probes).
- Type-hint everything; ruff + mypy clean.
- Do not add dependencies without a one-line reason in the PR description.
- When unsure whether a Postgres/Supabase behavior is real, write a minimal reproduction
  migration and a test. Do not rely on memory or blog posts.
- Prior art to respect and compare against, not copy: Splinter, rlsgrid, SupaShield,
  rlsautotest, VecShield, wardowl, promptfoo red-team plugins.
- Follow the skill matrix (§11). Each week starts with a detailed plan in
  `docs/superpowers/plans/<date>-week-N-<topic>.md`, written with `superpowers:writing-plans`.

## 11. Skill matrix

Every task: **start** with `superpowers:brainstorming` if it adds or changes behavior, or
`superpowers:systematic-debugging` if something is broken. **End** with
`superpowers:verification-before-completion` + the proof command, then
`superpowers:requesting-code-review` (dispatch the reviewer agent named below). Answer review
findings with `superpowers:receiving-code-review`: verify each one, don't just agree.

| Work type | Process skill | Domain skills | Reviewer agent (`subagent_type`) | Proof command |
|---|---|---|---|---|
| Plan a week / feature | `superpowers:brainstorming` → `superpowers:writing-plans` | `ecc:search-first` | `Plan` (second opinion only if the design is contested) | plan self-review; user approval |
| Execute a written plan | `superpowers:subagent-driven-development` (or `superpowers:executing-plans`); `superpowers:using-git-worktrees` for multi-task phases | per row below | per row below | the phase exit (§12) |
| RLS policy, migration, schema (fixed variant) | `superpowers:test-driven-development` (failing pgTAP first) | `ecc:postgres-patterns`, `ecc:database-migrations`, `sql-pro` | `ecc:database-reviewer` then `ecc:security-reviewer` | `supabase test db` (v0.1: `make test`) |
| Plant a flaw + twin | `superpowers:test-driven-development` (selftest must show leak, then twin clean) | `ecc:security-review`, `ecc:postgres-patterns` | `ecc:security-reviewer` (also checks no flaw leaked into fixed paths) | `make leakyrag-selftest` (v0.1: `make test && make bench`) |
| Is this Postgres/Supabase behavior real? | `superpowers:systematic-debugging` (minimal repro migration + test) | Supabase MCP `search_docs` | `web-fetch` agent for current docs (until Context7 is connected) | repro test committed; note in `docs/repro.md` |
| Probe, oracle, canary, discover (rlsproof) | `superpowers:test-driven-development` | `ecc:python-testing`, `ecc:python-patterns`, `ecc:contract-first` | `ecc:python-reviewer` + `ecc:silent-failure-hunter` (a swallowed error is a missed leak) | `make bench`; `make probe TARGET=fixed` |
| Recall study, stats, CI gate | `superpowers:test-driven-development` (stats on known inputs) | `ecc:benchmark` (latency), `ecc:python-testing` (stats on known inputs) | `ecc:performance-optimizer` (latency), `ecc:python-reviewer` | `make recall`; `make verify-results` |
| RAG app: ingest, embed, retrieve, answer, API | `superpowers:test-driven-development` | `fastapi-pro`, `ecc:fastapi-patterns` | `ecc:rag-pipeline-reviewer` + `ecc:fastapi-reviewer` | `make e2e` |
| Baseline runners (Splinter, rlsgrid, SupaShield) | `superpowers:brainstorming` (pin version, config, date) | `ecc:search-first`, `ecc:docker-patterns` | `ecc:code-reviewer` | `make baselines` |
| Kill-point / design decision | `superpowers:brainstorming` | `ecc:architecture-decision-records` | user decides | `docs/decision-wk5.md` committed |
| GitHub Action, CI, SARIF, pgTAP emitter | `superpowers:test-driven-development` | `github-actions-templates`, `sast-configuration`, `posix-shell-pro` | `ecc:code-reviewer` | Action green on a fresh demo repo (≤ 10 lines YAML) |
| Failing test, flaky probe, CI red | `superpowers:systematic-debugging` | row of the failing area | `ecc:silent-failure-hunter` if the failure was quiet | the failing command, now green |
| Parallel independent work (e.g. several flaws) | `superpowers:dispatching-parallel-agents` | per row | per row | per row |
| README, docs, write-up | `superpowers:brainstorming` (audience first) | `ecc:article-writing`, `simple-english:simple-english`, `dataviz` (charts), `ecc:update-docs` | `ecc:doc-updater`; check every number links to `results/` | `make verify-results` |
| Finish a branch / PR | `superpowers:finishing-a-development-branch` | `ecc:git-workflow` | `ecc:pr-test-analyzer` | CI green |
| Public release, pilots | `superpowers:verification-before-completion` | `ecc:security-review` | `ecc:opensource-sanitizer` (secrets, PII) | sanitizer PASS |
| Upwork offer, portfolio item | `superpowers:brainstorming` | `upwork-small-jobs:upwork-small-jobs` | user reviews | every claim links to `results/` |

Rules: never skip the reviewer on a security row. Never let a reviewer agent's finding through
without verifying it yourself. If a skill named here is no longer installed, say so and use
the nearest one; don't silently drop the step.

## 12. Current phase

Update this line at the start of each phase, together with the §5 "Now" column:
`PHASE: 9 — make verify-results, docs/limits.md, docs/writeup.md (rendered from results/), charts, recall agreement redesign (5-build means, pre-registered). Exit: make verify-results, make lint, make test, make probe TARGET=fixed and CI (with the verify-results job) green; the pre-registered 5-build agreement pair run and reported, met or not met; every result number in docs/writeup.md and docs/limits.md rendered from results/. Spec: docs/superpowers/specs/2026-12-17-week-9-writeup-verify-design.md.`

Week 7a (recall study): the study and its results are committed: `results/2026-12-17-69b2468/` (10 calibration builds, `calibration/tolerance.csv` and `gate.csv`), attempt 1 in `results/2026-12-17-69b2468-attempt1/`, the pre-registered confirmation in `results/2026-12-17-893a4ea-confirm/`. The agreement exit is NOT MET: the confirmation pair disagreed in large/partial_literal ([runC](results/2026-12-17-893a4ea-confirm/runC/recall.csv) 0.9830 vs [runD](results/2026-12-17-893a4ea-confirm/runD/recall.csv) 0.9495, tolerance 0.0291 in [tolerance.csv](results/2026-12-17-69b2468/calibration/tolerance.csv)), and the attempt 2 "agree" is post hoc (spec D9 and D10 were set after seeing data; see `docs/methodology.md` §5). The recall gate fails on the shipped setting ([gate.csv](results/2026-12-17-69b2468/calibration/gate.csv)); `make recall` exits 2. Week 9: under the pre-registered 5-build rule (mean of 5 builds per run, pooled tolerance) the fresh pair agreed and the agreement exit is MET ([compare.txt](results/2026-12-18-438d515-agree/compare.txt)); the recall gate still fails on the shipped setting.
Week 7b (Edge Function + answer-context probes): `make lint`, `make test`, `make bench`, `make probe TARGET=fixed`, `make leakyrag-selftest` and `make leakyrag-stack STACK_SET=all` all exit 0. Results: `results/2026-12-17-73902bf/`. Fixed app `context` path: 0 leaks, N = 300 ([fixed.md](results/2026-12-17-73902bf/fixed.md)); `edge:search` on the fixed function: 0 leaks, N = 300 ([stack/tx/fixed.md](results/2026-12-17-73902bf/stack/tx/fixed.md)); F04 leaks ([F04.md](results/2026-12-17-73902bf/stack/tx/F04.md)); F04-twin clean ([F04-twin.md](results/2026-12-17-73902bf/stack/tx/F04-twin.md)). Limit: the `server` identity's context probe checks `match_sections` row ids only.
Week 8 (GitHub Action, SARIF, pgTAP replay): bench in `results/2026-12-17-b8a2fb2/`. CI run [50076998603](https://github.com/Berakhah/rls-proof-rag/actions/runs/50076998603) on `c5b01fb`: all 6 jobs green (lint, pgtap, e2e, rls-proof, leakyrag-stack `STACK_SET=all`, action-selftest). Demo repo run green with a 10-line workflow ([docs/action-demo.md](docs/action-demo.md)): 0 leaks, N = 300 per path on 8 paths ([migrations.md](results/2026-12-17-3906895-demo/migrations.md)). PR #11 merged into `main` as `3906895`; the demo is pinned to it (run [50129764821](https://github.com/Berakhah/rls-proof-demo/actions/runs/50129764821)).

Kill point (week 5): if baselines miss <= 2 of the 13 database-layer flaws, stop the verifier build, publish LeakyRAG
as a benchmark, and move to deletion/revocation probes (Option 2).
Week 9 (verify-results, limits, write-up, charts, recall agreement): `make verify-results` built; exit 0 clean, 1 drift, 4 unreadable. Last run: checked 537, drift 0, not checkable 130 (126 older per_path reports, and 4 cited by docs but not recomputed: `a6031fc/stack/env.json`, `e9fd7ff/baselines/coverage.csv`, `e9fd7ff/baselines/grid.csv`, `73902bf/env.json`). New: `rlsproof/verify.py`, `rlsproof/charts.py`, [docs/limits.md](docs/limits.md), [docs/writeup.md](docs/writeup.md) (both rendered from `*.src.md`), [recall chart](docs/charts/recall-full-rate.svg), [baseline chart](docs/charts/baseline-coverage.svg), CI job `verify-results`. CI run [50245702840](https://github.com/Berakhah/rls-proof-rag/actions/runs/50245702840) on `111c5a0` (PR #13): all 7 jobs green (stack `STACK_SET=smoke`, 50 probes). Recall agreement redesigned as a pre-registered 5-build rule (rule in `33c50d4`, wording in `1148d67`, both pushed before the builds); runE and runF at `1148d67`: MET ([compare.txt](results/2026-12-18-438d515-agree/compare.txt)). The recall gate still fails on the shipped setting ([gate.csv](results/2026-12-17-69b2468/calibration/gate.csv)); `make recall` exits 2. At `1141d2f` with the local DB: `make test` exit 0 (550 passed, 7 skipped); `make probe TARGET=fixed` exit 0 (0 findings, 0 invalid probes, leak bound 0/3319, [fixed.md](results/2026-12-18-1141d2f/fixed.md)).
Recall gate fix (2026-12-18, issue #10): migration `20261218000000_recall.sql` (`ef_construction = 200`, 4x candidates in `match_sections_vector`, full re-sort). The gated cell is now `shipped`. Pre-registered in `48250cb`; every tenant passed in 10 of 10 fresh builds ([gate.csv](results/2026-12-18-48250cb-recall/gate.csv)). `make recall` exits 0 and CI fails on exit 2. This replaces the "gate still fails" notes above.
