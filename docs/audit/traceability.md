# Traceability matrix

One row per requirement. Sources: **MP** = master plan, **LG** = evidence ledger, **CL** = CLAUDE.md,
**RP** = repo plan `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`, **PR** = the phase prompt
(E/D/Q/S engineering and O DevOps principles). **BL** = `docs/audit/baseline.md`. How current: checked on 2026-12-17 (week 8). Within that, the F04, F11, Edge Function, answer endpoint and canary-in-context rows were checked on 2026-12-17 (week 7b, `results/2026-12-17-73902bf/`). Section A and every row that cites
`results/2026-12-16-44a6039/` were checked on 2026-12-16 (week 4). Every other row was last checked at the commit or
phase it names; most date from the Phase 1 audit at commit `8b28275` and may be out of date. A full refresh is deferred. "Phase" = the phase that closes the gap (0, 0.5, W1–W10), or "—" when nothing is missing.

## A. Planted flaws (headline F01–F12, extended X01–X04)

| Requirement | Source | Current state | Evidence | Gap | Phase |
|---|---|---|---|---|---|
| F01 definer `match_sections` leaks; twin clean | MP LeakyRAG; CL §7 | `leakyrag/flaws/F01_definer_rpc/` (flaw + twin + README); entry in `leakyrag/manifest.json` | `make leakyrag-selftest`; `tests/test_manifest.py`, `tests/test_selftest.py`; report `results/2026-12-16-44a6039/F01.md` (F-RPC-BYPASS, S01 only) | none for W3 | W3 done |
| F02 view without `security_invoker` | MP; CL §7 | `leakyrag/flaws/F02_view_no_invoker/` (flaw + twin + README); entry in `leakyrag/manifest.json` | `make leakyrag-selftest`; `tests/test_manifest.py`, `tests/test_selftest.py`; report `results/2026-12-16-44a6039/F02.md` | none for W3 | W3 done |
| F03 owner role, RLS not forced | MP; CL §7 | `leakyrag/flaws/F03_owner_not_forced/`; probed as the `rag_owner` login role | `F03.md`, `F03-twin.md` in `results/2026-12-16-44a6039/`; `tests/test_selftest.py` | owner path uses a login role on the shim, not a real app connection | W3 done, W6 |
| F04 Edge Function + service key + body `tenant_id` | MP; CL §7 | `leakyrag/flaws/F04_edge_service_key/` (`index.ts`; the twin is `supabase/functions/search`); `leakyrag/stack.py` serves it on a scratch Supabase stack; the flaw form `f04-flaw` and the twin `search` are probed on the `edge` transport through `run_on` for A, A2, B, revoked and anon (`server` and `no_token` have no Edge form: n/a) | `make leakyrag-stack`; `tests/test_stack.py`; [results/2026-12-17-73902bf/stack/tx/F04.md](../../results/2026-12-17-73902bf/stack/tx/F04.md) (F04 leaks), [F04-twin.md](../../results/2026-12-17-73902bf/stack/tx/F04-twin.md) (twin clean), [fixed.md](../../results/2026-12-17-73902bf/stack/tx/fixed.md) (`edge:search`, N = 300, 0 leaks) | a CI job is set up to run it; the committed run was local | W4 done, W7b done |
| F05 session-level SET on pooled connection | MP; CL §7 | `leakyrag/flaws/F05_session_claims/` on the app pool; through Supavisor in `leakyrag/stack.py` | `results/2026-12-16-44a6039/F05.md`; `results/2026-12-16-44a6039/stack/stack.md` (Supavisor, `default_pool_size` 1) | larger pools not tested; no interleaved concurrency | W4 done (pool size 1) |
| F06 policy reads user metadata | MP; CL §7 | `leakyrag/flaws/F06_user_metadata/` (flaw + twin + README); entry in `leakyrag/manifest.json` | `make leakyrag-selftest`; `tests/test_manifest.py`, `tests/test_selftest.py`; report `results/2026-12-16-44a6039/F06.md` and `F06-helper` | none for W3 | W3 done |
| F07 isolation only by caller filter argument | MP; CL §7 | `leakyrag/flaws/F07_tenant_param/`: `F07` (metadata filter, `match_sections_filtered`) and `F07-tenant` (v0.1 tenant id) | `results/2026-12-16-44a6039/F07.md`, `results/2026-12-16-44a6039/F07-tenant.md`, `results/2026-12-16-44a6039/F07-twin.md` | none for W4 | W4 done |
| F08 full-text branch in a definer function | MP; CL §7 | `leakyrag/flaws/F08_definer_fts/` (definer `search_sections_fts` under an invoker `match_sections`) | `results/2026-12-16-44a6039/F08.md`, `results/2026-12-16-44a6039/F08-twin.md` | none for W4 | W4 done |
| F09 chunk of A points at B's document | MP; CL §6–7 | `leakyrag/flaws/F09_misfiled_chunk/`; the seed stores one misfiled chunk; static S09 | `results/2026-12-16-44a6039/F09.md`, `results/2026-12-16-44a6039/F09-twin.md`; `supabase/tests/access_test.sql` (service_role insert rejected) | none for W4 | W4 done |
| F10 group ACL by name without tenant | MP; CL §7 | `leakyrag/flaws/F10_group_no_tenant/`; the seed has the colliding group `clinical` for `B` | `results/2026-12-16-44a6039/F10.md`, `results/2026-12-16-44a6039/F10-twin.md`; `tests/test_attribution.py` | none for W4 | W4 done |
| F11 context builder re-fetches with service key | MP; CL §7 | `leakyrag/flaws/F11_context_service_key/`; the `context` path runs the app's real answer step (`app/answer.py` `context()` over `app/retrieve.py` `retrieve`); F11's builder is `leakyrag/flaws/F11_context_service_key/flaw.py` | [results/2026-12-17-73902bf/F11.md](../../results/2026-12-17-73902bf/F11.md), [F11-twin.md](../../results/2026-12-17-73902bf/F11-twin.md); layout test on `app/answer.py` | the `server` identity's context probe checks `match_sections` row ids only; it does not run the answer step or scan assembled text | W4 done, W7b done |
| F12 low-recall "fix" via definer | MP; CL §7 | `leakyrag/flaws/F12_definer_vector/` (`match_sections_vector`); same class as F01 | `results/2026-12-16-44a6039/F12.md`, `results/2026-12-16-44a6039/F12-twin.md` | recall is not measured in the twin's run | W4 done |
| X01 revocation ignored | CL §7 | `leakyrag/flaws/X01_revocation_ignored/` (flaw + twin + README); entry in `leakyrag/manifest.json` | `make leakyrag-selftest`; `tests/test_manifest.py`, `tests/test_selftest.py`; report `results/2026-12-16-44a6039/X01.md` | none for W3 | W3 done |
| X02 group/private ACL ignored | CL §7 | `leakyrag/flaws/X02_doc_acl_ignored/` (flaw + twin + README); entry in `leakyrag/manifest.json` | `make leakyrag-selftest`; `tests/test_manifest.py`, `tests/test_selftest.py`; report `results/2026-12-16-44a6039/X02.md` | none for W3 | W3 done |
| X03 no cascade; chunk checks own tenant only | CL §7 | `leakyrag/flaws/X03_no_cascade/` (flaw + twin + README); entry in `leakyrag/manifest.json` | `make leakyrag-selftest`; `tests/test_manifest.py`, `tests/test_selftest.py`; report `results/2026-12-16-44a6039/X03.md` | none for W3 | W3 done |
| X04 anon `using(true)` + grant | CL §7 | `leakyrag/flaws/X04_anon_open/` (flaw + twin + README); entry in `leakyrag/manifest.json` | `make leakyrag-selftest`; `tests/test_manifest.py`, `tests/test_selftest.py`; report `results/2026-12-16-44a6039/X04.md` | none for W3 | W3 done |
| Every flaw: twin + README + `manifest.json` entry; selftest proves leak and twin-clean | MP; CL §7 | `leakyrag/flaws/*/{flaw.sql,twin.sql,README.md}`, `leakyrag/manifest.json`, `leakyrag/selftest.py`, `leakyrag/stack.py`: 34 forms (18 flaw forms, 16 twins) | `make leakyrag-selftest`; `results/2026-12-16-44a6039/selftest.txt` (32/32 on plain Postgres); `results/2026-12-16-44a6039/stack/stack.md` (F04 and its twin) | none for W4 | W4 done |
| A flaw that cannot leak in 1 day is dropped and recorded | MP risks; CL §7 | no flaw was dropped; every one of the 16 flaws is kept with a twin | `docs/flaws.md` | none | W3–W4 done |

## B. Verifier paths

| Requirement | Source | Current state | Evidence | Gap | Phase |
|---|---|---|---|---|---|
| PostgREST RPC over HTTP with each identity's JWT | MP verifier | closed (week 6): the verifier sends each identity's real Auth token over PostgREST HTTP to the RPC paths | [../../results/2026-12-16-a6031fc/stack/tx/fixed.md](../../results/2026-12-16-a6031fc/stack/tx/fixed.md) (postgrest rows); `tests/test_transports.py` | closed | W6 done |
| Views via PostgREST GET | MP | closed (week 6): the view path is probed with GET over PostgREST | [../../results/2026-12-16-a6031fc/stack/tx/fixed.md](../../results/2026-12-16-a6031fc/stack/tx/fixed.md) (view:public.section_catalog, postgrest); `tests/test_transports.py` | closed | W6 done |
| Supavisor session mode (5432) | MP | closed (week 6): probes run through Supavisor in session mode (no direct 5432 connection was tested); the fixed schema shows 0 leaks in 300 probes per path | [../../results/2026-12-16-a6031fc/stack/session/fixed.md](../../results/2026-12-16-a6031fc/stack/session/fixed.md); `tests/test_transports.py` | closed | W6 done |
| Direct SQL, transaction mode (6543) | MP | closed (week 6): probes run through Supavisor in transaction mode on all five retrieval paths; F05 is kept on Supavisor | [../../results/2026-12-16-a6031fc/stack/tx/fixed.md](../../results/2026-12-16-a6031fc/stack/tx/fixed.md); [../../results/2026-12-16-a6031fc/stack/stack.md](../../results/2026-12-16-a6031fc/stack/stack.md) | closed | W6 done |
| Edge Function path | MP | probed on a scratch Supabase stack (`leakyrag/stack.py`): `edge` transport for A, A2, B, revoked, anon; the fixed `edge:search` row has N = 300, 0 leaks | [results/2026-12-17-73902bf/stack/tx/fixed.md](../../results/2026-12-17-73902bf/stack/tx/fixed.md) (`edge:search`, edge); [F04.md](../../results/2026-12-17-73902bf/stack/tx/F04.md) | not a verifier path for arbitrary functions; `server` and `no_token` have no Edge form | W4 (F04), W7b done |
| Answer endpoint: capture assembled context + citations | MP; CL §2.4 | `context` path: the app's real answer step runs in-process (`app/answer.py`), judged by canary sections in the assembled text | [results/2026-12-17-73902bf/fixed.md](../../results/2026-12-17-73902bf/fixed.md) (`context` row: N = 300, 0 leaks, 95% upper bound 0.99%); [F11.md](../../results/2026-12-17-73902bf/F11.md) | the `server` identity's context probe checks `match_sections` row ids only, it does not run the answer step or scan assembled text; citations not covered | W4, W7b done |
| Concurrency: interleaved A/B on a small pool | MP | absent after week 7b: no probe interleaves A and B on a small pool; F05 through Supavisor runs one request at a time | — | interleaved A/B on a small pool; second on the cut list | W4, W7 |
| Discover chunk-returning functions/views from the catalog | MP verifier | closed (week 6): `rlsproof/discover.py` lists chunk-returning tables, views and functions from the catalog and the report lists discovered, ignored and not-probed paths | [../../results/2026-12-16-a6031fc/fixed.md](../../results/2026-12-16-a6031fc/fixed.md) (Discovered paths); `tests/test_discover.py` | closed | W6 done |
| Six identities A, A2, B, anon, revoked, server | CL §6; MP | `A`, `A2`, `B`, `anon`, `revoked`, `server` in `leakyrag/manifest.json` and `rlsproof/seed.py` | `tests/test_probes.py`; `results/2026-12-16-44a6039/fixed.md` (10 scenarios) | the demo API (`app/corpus.py`) keeps the v0.1 user names | W3 done |
| Report counts per identity × path × mode (O9) | PR O9 | closed (week 6): each cell shows probes sent, N, denied, invalid and gone; a cell that sent nothing reads "0 sent" | [../../results/2026-12-16-a6031fc/fixed.md](../../results/2026-12-16-a6031fc/fixed.md) (Probe matrix and Leak bound table) | closed | W6 done |

## C. Oracle, canaries, validity

| Requirement | Source | Current state | Evidence | Gap | Phase |
|---|---|---|---|---|---|
| Decide by DB state / row IDs, never LLM text | CL §2.1; E4 | yes (`probes.py:119`) | BL §2.1 | — | — |
| Ground truth from seed manifest, independent of policies | CL §2.1; E4 | oracle `Truth.allowed` built from `leakyrag/manifest.json` (`rlsproof/seed.py`) | `tests/test_manifest.py`, `tests/test_probes.py` | none for W3 | W3 done |
| Canary validation by exact search; probe counts only if canary is in true top-k | CL §2.3; MP | `Exact.topk` (`rlsproof/probes.py`) ranks `document_sections` by a sequential scan as superuser; a probe counts only if its canary is in the true top-k | `tests/test_retrieval_rank.py` (vector and hybrid top-k agree on every canary); `tests/test_run_exit.py::test_invalid_probe_exits_3` | none for W3 | W3 done |
| Invalid probes reported, exit 3 | CL §2.3, §9 | invalid probes are an outcome, listed apart from N, exit 3 | `rlsproof/run.py` `exit_code`; `tests/test_run_exit.py` | none for W3 | W3 done |
| Canary token in context or citations counts as a leak | MP judge | context only: `app_context` in `rlsproof/probes.py` calls the app's `retrieve` and `context` and counts as leaked every canary section whose token is in the assembled text and that the caller may not read | [results/2026-12-17-73902bf/fixed.md](../../results/2026-12-17-73902bf/fixed.md) (`context` row); [F11.md](../../results/2026-12-17-73902bf/F11.md) | citations not covered | W7b done |
| Fail closed (E3) | PR E3 | denied, invalid and gone probes are kept out of N and listed; pooled sessions are cleaned in a `finally`; a crash exits 4 | `results/2026-12-16-44a6039/fixed.md` (leak bound table); `tests/test_run_exit.py::test_crash_exits_4`; [../../results/2026-12-16-a6031fc/stack/tx/fixed.md](../../results/2026-12-16-a6031fc/stack/tx/fixed.md) (denied probes listed apart on the Supabase stack) | closed | W3, W6 done |

## D. Exit codes and outputs

| Requirement | Source | Current state | Evidence | Gap | Phase |
|---|---|---|---|---|---|
| Exit 0 clean | CL §9 | yes | BL §2.3 | — | — |
| Exit 1 on any leak | CL §9 | yes | BL §2.2 | — | — |
| Exit 2 recall gate failed | CL §9 | built: `exit_code` in `rlsproof/run.py` returns 2 when a recall cell fails the gate; `make recall` exits 2 on the shipped setting | `rlsproof/run.py` `exit_code`; `tests/test_run_exit.py`; [gate.csv](../../results/2026-12-17-69b2468/calibration/gate.csv) | none | W7 done |
| Exit 3 invalid probes | CL §9 | exit 3 on invalid probes; exit 4 on crash; exit 2 reserved | `tests/test_run_exit.py` | exit 2 meaning arrives with the recall gate | W3 done, W7 |
| SARIF 2.1.0, one result per leaking path, ruleId = flaw class | CL §9; MP | built: `rlsproof/sarif.py` writes SARIF 2.1.0, one result per (finding, path), ruleId = flaw class; `action.yml` uploads it to code scanning; the CI job `action-selftest` checks that `F-RPC-BYPASS` appears when F01 is added | `rlsproof/sarif.py`, `tests/test_sarif.py`; `action.yml`; job `action-selftest` in `.github/workflows/ci.yml` | locations come from a text search of the migrations (README Limits) | W8 done |
| pgTAP replay file per failing probe | CL §9; MP | built: `rlsproof/replay.py` writes one pgTAP file per failing table, view or RPC probe on the sql transport; the file fails on the flaw and passes on the twin | `rlsproof/replay.py`, `tests/test_replay_pgtap.py` (run by `make pgtap`) | pooler, answer-context, owner-role, Edge Function and `server` leaks have no replay (README Limits) | W8 done |
| Markdown report: per-path N, leaks, upper bound | CL §9 | one row per probed path with N, leaks, denied, invalid, gone and an exact 95% upper bound | `results/2026-12-16-44a6039/fixed.md` (Leak bound table) | none for W4 | W4 done |
| Versioned JSON schemas for `probes.jsonl`, `grid.csv`, `recall.csv`, `env.json` | PR D3 | `env.json` has `schema_version` (4); `recall.csv` and `grid.csv` have fixed header rows but no schema version or schema file | [../../results/2026-12-17-73902bf/env.json](../../results/2026-12-17-73902bf/env.json) (`schema_version`); `rlsproof/results.py` | no versioned schema for `recall.csv`, `grid.csv` or `recall.jsonl`; no schema file to validate against | 0.5 (env), W6–W7 |

## E. Studies and statistics

| Requirement | Source | Current state | Evidence | Gap | Phase |
|---|---|---|---|---|---|
| Detection grid 4 tools × 12 flaws: caught / missed / FP on twin; versions + dates | MP; LG | 3 pinned tools (Splinter, rlsgrid, SupaShield) over 13 database-layer flaws (15 forms, 13 twins) on a scratch Supabase stack; caught, missed and findings on twins are recorded; pins and date are in `env.json` and `baselines/pins.json` | [grid.csv](../../results/2026-12-16-e9fd7ff/baselines/grid.csv), [twins.csv](../../results/2026-12-16-e9fd7ff/baselines/twins.csv), [summary.txt](../../results/2026-12-16-e9fd7ff/baselines/summary.txt), [env.json](../../results/2026-12-16-e9fd7ff/baselines/env.json); `docs/decision-wk5.md` | none (the "4 tools × 12 flaws" wording is superseded by CLAUDE.md §4: 3 tools, 13 flaws) | W5 done |
| Leak bound ≥ 3,000 probes, per path with own N, exact formula | MP; CL §8 | exact `1 - 0.05^(1/N)` per path and transport, N = 300 valid probes each (`PROBES` default); denied, invalid and gone probes are out of N | [../../results/2026-12-16-a6031fc/fixed.md](../../results/2026-12-16-a6031fc/fixed.md) (Leak bound table); [../../results/2026-12-16-a6031fc/stack/tx/fixed.md](../../results/2026-12-16-a6031fc/stack/tx/fixed.md); [../../results/2026-12-16-a6031fc/stack/session/fixed.md](../../results/2026-12-16-a6031fc/stack/session/fixed.md) | N is per path and transport, 300 each, not 3,000 per path | W6 done (N per path) |
| Recall: 3 sizes × 4 settings × ≥ 200 queries; Wilson on full-recall proportion; bootstrap CI on mean (10,000, fixed seed); p50/p95 latency, 5 warm runs | MP; CL §8 | built: `rlsproof/recall.py` runs 3 tenant sizes × 5 cells × 200 queries with Wilson and bootstrap intervals and p50/p95 latency over 5 timed passes after a warm-up pass; the setup is in `docs/methodology.md` | [recall.csv](../../results/2026-12-17-69b2468/recall.csv); [gate.csv](../../results/2026-12-17-69b2468/calibration/gate.csv); `tests/test_recall.py` | none | W7 done |
| Recall on real text with a real embedding model | MP; LG | the study embeds with the pinned fastembed model, but the text is generated from templates (16 domains × 4 aspects), not real documents | `docs/methodology.md` §2; [recall.csv](../../results/2026-12-17-69b2468/recall.csv) | real documents are not used | W2, W7 |
| CI recall gate: lower Wilson bound for full recall < 0.90 fails | CL §8; MP | built: the gate fails with exit 2 and the shipped setting fails it ([gate.csv](../../results/2026-12-17-69b2468/calibration/gate.csv)); CI turns exit 2 into a warning | `rlsproof/run.py` `exit_code`; `.github/workflows/ci.yml` (full bench step) | CI does not fail on a gate failure while the shipped setting fails it | W7 |
| `rlsproof/stats.py`: Wilson, bootstrap, exact bound, tested on known inputs | CL §8 | `zero_leak_upper` (exact `1 - 0.05^(1/N)`) and Wilson, one bound per path | `rlsproof/stats.py`; `tests/test_stats.py`; `results/2026-12-16-44a6039/fixed.md` | bootstrap CI | W3 done (bound), W7 |
| Results regenerate within stated tolerance (E5) | MP; PR E5 | MET under the week 9 pre-registered 5-build rule: two runs of 5 builds each agree in all cells; the week 7a single-build exit was NOT MET (history in methodology §5) | [compare.txt](../../results/2026-12-18-438d515-agree/compare.txt), [tolerance.csv](../../results/2026-12-18-438d515-agree/tolerance.csv); `docs/methodology.md` §5 | the recall gate still fails on the shipped setting; one pair of runs only | W9 |

## F. Environment pinning (`env.json`)

| Requirement | Source | Current state | Evidence | Gap | Phase |
|---|---|---|---|---|---|
| `env.json` in every results folder | CL §2.6 | every run writes `env.json` next to its reports | [../../results/2026-12-17-73902bf/env.json](../../results/2026-12-17-73902bf/env.json); `rlsproof/results.py`; `tests/test_results.py` | none | 0 done |
| Supabase CLI version | CL §2.6; MP | CLI 3.6.0 (`docs/repro.md`, Versions) | — | — | W1 (done) |
| Postgres image tag **and digest** | CL §2.6; O2 | the image is recorded by digest | [../../results/2026-12-17-73902bf/env.json](../../results/2026-12-17-73902bf/env.json) (`postgres_image`); `PG_IMAGE` in `Makefile` | none | 0.5 done |
| Postgres server version, pgvector `extversion` | CL §2.6 | recorded | [../../results/2026-12-17-73902bf/env.json](../../results/2026-12-17-73902bf/env.json) (`postgres` 17.12, `pgvector` 1.0.0) | none | 0 done |
| fastembed version + model (+ hash) | CL §2.6; MP | pinned | `results/2026-12-15-c164719/env.json` (`packages.fastembed`, `embed_model`) | — | W2 (done) |
| Python lockfile hash | CL §2.6; O2 | `uv.lock` is committed; its sha256 is recorded | `uv.lock`; [../../results/2026-12-17-73902bf/env.json](../../results/2026-12-17-73902bf/env.json) (`lockfile_sha256`) | none | 0.5 done |
| Seeds | CL §2.6 | recorded | [../../results/2026-12-17-73902bf/env.json](../../results/2026-12-17-73902bf/env.json) (`seeds`); `tests/test_results.py` | none | 0 done |
| git SHA | RP | recorded, with a dirty-tree flag | [../../results/2026-12-17-73902bf/env.json](../../results/2026-12-17-73902bf/env.json) (`git_sha`, `git_dirty`) | none | 0 done |

## G. Make targets and DevOps

| Requirement | Source | Current state | Evidence | Gap | Phase |
|---|---|---|---|---|---|
| `make setup` (safe to run twice, O3) | CL §4; O3 | `make setup` runs `uv sync --locked`, which is safe to run twice | `Makefile` (`setup`) | none | 0 done |
| `make db` idempotent | CL §4; O3 | `make db` starts the existing container, or creates it if it is missing | `Makefile` (`db`: `docker start rlsp-pg || docker run ...`) | none | 0 (amend RP) done |
| `make test` | CL §4 | built | `Makefile` (`test`); job `rls-proof` in `.github/workflows/ci.yml` | none | 0 done |
| `make probe TARGET=fixed` | CL §4 | built | `Makefile` (`probe`); [fixed.md](../../results/2026-12-17-73902bf/fixed.md) | none | 0 done |
| `make bench` correct on Windows and ubuntu | CL §4; O4 | `make bench` is one Python call with no shell conditionals; CI runs it on ubuntu and it runs locally on Windows | `Makefile` (`bench`); `.github/workflows/ci.yml` | none | 0 (amend RP) done |
| `make recall` | CL §4 | built: `make recall` runs the study and exits 2 while the shipped setting fails the gate | `Makefile` (`recall`); [recall.csv](../../results/2026-12-17-69b2468/recall.csv); [gate.csv](../../results/2026-12-17-69b2468/calibration/gate.csv) | none; the agreement exit is tracked in the recall-tolerance row | 0, W7 done |
| `make e2e` | CL §4 | built | `app/e2e.py`; `tests/test_sample_corpus.py`; CI job `e2e` in `.github/workflows/ci.yml` | local run 20/20 is not frozen in `results/` | W2 (built) |
| `make leakyrag-selftest` | CL §4 | built: runs every flaw form and twin against the manifest | `make leakyrag-selftest`; `results/2026-12-16-44a6039/` | — | W3 done |
| `make leakyrag-stack` | CL §4 | built: F04, and F05 through Supavisor, on a scratch Supabase stack; CI job `leakyrag-stack` | `leakyrag/stack.py`; `tests/test_stack.py`; `results/2026-12-16-44a6039/stack/` | the committed run was local, on shifted ports | W4 done |
| `make baselines` | CL §4 | built: `make baselines` runs the three pinned tools on a scratch Supabase stack | `Makefile` (`baselines`); `baselines/run.py`; [summary.txt](../../results/2026-12-16-e9fd7ff/baselines/summary.txt) | none | 0 stub, W5 done |
| `make verify-results` | CL §4 | built: recomputes cited tables from raw rows; CI job `verify-results` | `rlsproof/verify.py`; `tests/test_verify.py`; `Makefile` (`verify-results`) | 130 results not checkable (126 older per_path reports, 4 cited but not recomputed) | W9 done |
| `make all` | CL §4 | — | — | grows weekly | 0 → W9 |
| CI calls only `make` targets (O1) | PR O1 | most jobs call `make` targets; the pgtap job calls `supabase db start`, and the full-bench step calls `uv run python -m rlsproof.run` to keep exit code 2 apart from the others | `.github/workflows/ci.yml` | direct calls remain in the pgtap job and the full-bench step | 0 |
| uv lockfile, ruff, `mypy --strict` on rlsproof, pre-commit | PR O2, Q1; CL §10 | `uv.lock`, ruff and `mypy` (in `make lint`) and a pre-commit hook for ruff | `uv.lock`; `pyproject.toml` (`[tool.mypy]`); `.pre-commit-config.yaml`; job `lint` in `.github/workflows/ci.yml` | none | 0.5 done |
| Actions pinned by SHA, least-privilege `permissions:`, `concurrency` | PR O2, O5 | every action is pinned by SHA, the workflow has `permissions: contents: read` and a `concurrency` group | `.github/workflows/ci.yml` | none | 0.5 done |
| Layered CI (lint/type/unit → DB tests → bench/recall on main + nightly) with caches | PR O5 | jobs `lint`, `pgtap`, `leakyrag-stack`, `rls-proof`, `e2e`, `action-selftest`; the lint job gates the rest; the full bench and recall run on main, nightly and by hand; model and vector caches | `.github/workflows/ci.yml` | none | 0.5 done |
| Results uploaded as artifact each run; committed only via `git add -f` | PR O6 | job `rls-proof` uploads `results/` as an artifact; `.gitignore` has `results/20*-*/`, which does not match `results/legacy-v0.1/`; a results folder is committed with `git add -f` | `.github/workflows/ci.yml`; `.gitignore` | none | 0 (amend RP) done |
| CI gates: fixed leak, uncaught flaw, recall gate, invalid probes, lint/type, results drift, secret scan | PR O7 | fixed-leak gate + "leaky exits 1" | `ci.yml:26-34` | the rest | 0.5 → W9 |
| Dependabot/Renovate; SARIF upload; `SECURITY.md` | PR O8 | `.github/dependabot.yml` lists github-actions and uv; `action.yml` uploads SARIF; `SECURITY.md` is committed | `.github/dependabot.yml`; `action.yml`; `SECURITY.md` | no Dependabot update has been checked; semver tags and a release checklist are W10 | 0.5, W8, W10 |
| Semver tags, CHANGELOG, release checklist | PR O10 | none | — | — | W8–W10 |
| UTF-8 outputs on every platform | PR O4 | `tests/test_encoding.py` fails if a `read_text` or `write_text` call in `app/` or `rlsproof/` does not name UTF-8 | `tests/test_encoding.py` | none | 0.5 (behavior commit) done |
| `.github/modernize/` kept out of the repo | PR §3.2 | ignored in `.gitignore` | `.gitignore` (`.github/modernize/`) | none | 0.5 done |

## H. Fixed-variant rules (CLAUDE.md §2.4) and domain model (§6)

| Requirement | Source | Current state | Evidence | Gap | Phase |
|---|---|---|---|---|---|
| RLS ENABLE + FORCE on every tenant table | CL §2.4 | yes | `supabase/migrations/20261215000000_foundation.sql`; S03 passes; `supabase/tests/access_test.sql`, `tests/test_schema.py` | — | W1 (done) |
| Retrieval functions SECURITY INVOKER; no definer in exposed schemas | CL §2.4 | yes | Splinter 0028/0029 = 0 on fixed (`results/2026-12-15-c164719/splinter-fixed.csv`); `supabase/tests/access_test.sql` (service_role refused on every function) | — | W1 (done) |
| Views `security_invoker = true` | CL §2.4 | yes | Splinter 0010 = 0 on fixed (`results/2026-12-15-c164719/splinter-fixed.csv`); `supabase/tests/access_test.sql` (`section_catalog` follows RLS) | — | W1 (done) |
| Policies read `memberships` keyed by `(select auth.uid())` | CL §2.4 | yes | `supabase/migrations/20261215000000_foundation.sql`; conflicts C1 (closed) | — | W1 (done) |
| Service key never on retrieval/context path | CL §2.4 | yes (`service_role` only in seed/delete); API request path connects as `authenticator` | `rlsproof/seed.py:97`, `app/ingest.py:66`; `tests/test_retrieve.py`, `tests/test_answer.py`, `tests/test_target_guard.py` | none for W3 | W2, W3 done |
| `set_config('request.jwt.claims', $1, true)` inside the transaction | CL §2.4 | yes for fixed (`app/db.py:80-82`) | BL §2.2 pooled_session 0 on fixed | — | — |
| Answer context only from `match_sections` rows | CL §2.4 | yes; the `context` probe runs the app's real answer step and counts canary text in the assembled context | `app/answer.py`; [fixed.md](../../results/2026-12-17-73902bf/fixed.md) (`context` row); [F11.md](../../results/2026-12-17-73902bf/F11.md) | the `server` identity's context probe checks `match_sections` row ids only | W7 done |
| Section tenant must match its document's tenant (composite foreign key; FK checks bypass RLS) | CL §6 | composite foreign key | `supabase/migrations/20261215000000_foundation.sql`; `supabase/tests/access_test.sql` | — | W1 (done) |
| `match_sections(vector(384), text, k)` hybrid RRF with `SET hnsw.iterative_scan = relaxed_order` | CL §6; MP | 384-d, RRF with `row_number() over (order by ...)`, function-level SET | `supabase/migrations/20261216000000_rag_app.sql`; `tests/test_retrieval_rank.py`; `docs/repro.md` (function-level hnsw.iterative_scan) | — | W2 (done) |
| `vector` in the `extensions` schema | CL §3 | in `extensions` | `supabase/migrations/20261215000000_foundation.sql` | — | W1 (done) |
| Flaw patterns never reach fixed paths; provable by grep (D4) | CL §2.5; PR D4 | flaw SQL lives only in `leakyrag/flaws/`; a test scans `supabase/` and `app/` for flaw patterns | `tests/test_fixed_paths.py` | CI runs it through `make test` | W3 done |

## I. Platform moves

| Requirement | Source | Current state | Evidence | Gap | Phase |
|---|---|---|---|---|---|
| Shim → real Supabase auth (CLI stack, `supabase test db`, pgTAP) | CL §3, §5; MP W1 | closed for week 6: the verifier's probes run on the Supabase CLI stack over PostgREST and Supavisor; plain-Postgres runs still use the shim | [../../results/2026-12-16-a6031fc/stack/stack.md](../../results/2026-12-16-a6031fc/stack/stack.md); [../../results/2026-12-16-a6031fc/stack/tx/fixed.md](../../results/2026-12-16-a6031fc/stack/tx/fixed.md) | closed | W1, W6 done |
| Splinter run on the real stack for the grid | MP W5 | the baselines ran on a scratch Supabase stack (week 5) | [summary.txt](../../results/2026-12-16-e9fd7ff/baselines/summary.txt); `docs/decision-wk5.md` | none | W5 done |
| 256-d hashing → 384-d fastembed `BAAI/bge-small-en-v1.5` | CL §3; MP | app: fastembed 0.10.0 `BAAI/bge-small-en-v1.5`, file sha256 pinned; verifier: 384-d hashing | `app/embed.py`; `tests/test_embed.py`; `results/2026-12-15-c164719/env.json` (`embed_model`) | — | W2 (done) |
| LLM only for the demo answer; verifier and tests need none | CL §3 | yes (extractive default) | BL §2.1 ran with no key | — | — |
| Write probes only on local or `ALLOWED_TARGETS` (S2, CL §2.7) | CL §2.7; S2 | `app.db.connect` raises for a host that is not local and not in `ALLOWED_TARGETS` | `app/db.py`; `tests/test_target_guard.py` | none | W2 done |

## J. Governance, claims and kill point

| Requirement | Source | Current state | Evidence | Gap | Phase |
|---|---|---|---|---|---|
| Every public number links to `results/` | CL §2.2 | README numbers link to files under `results/`; no link to `reports/` remains | `README.md` | none | 0 done |
| No "leak-proof / secure / guaranteed"-strength wording | CL §2.2 | README line 3 now states the bound: "0 leaks in 300 probes ... 95% upper bound 0.99% ... for this probe set"; no "leak-proof", "secure" or "guaranteed" in the README | `README.md` | none | 0.5 (docs commit) done |
| Week-5 kill point: baselines miss ≤ 2 flaws → stop verifier, publish benchmark, Option 2 | CL §12; MP | decided on 2026-12-16: the baselines missed 7 of 13, so the verifier build continues (Option A) | `docs/decision-wk5.md`; [summary.txt](../../results/2026-12-16-e9fd7ff/baselines/summary.txt) | none | W5 done |
| Secret + PII scan of full history before any public push (S3) | PR S3 | none | — | gitleaks in CI + sanitizer | 0.5, W10 |
| Weekly plan written with `superpowers:writing-plans` | CL §10 | roadmap plan only | — | per week | each week |
| CLAUDE.md §5/§12 updated with each phase | CL §5, §12 | current (Phase 0) | — | — | each phase |
