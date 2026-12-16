# Baseline (Phase 1 DISCOVER)

Captured 2026-12-14 on branch `docs/roadmap-skill-matrix` at commit `8b28275` (code identical to `69b92e4`;
the two later commits are docs only). Harness outputs went to the session scratchpad with `--out`, so the
committed `reports/` were not overwritten. Nothing in this file is a public claim; numbers here are
evidence for the audit only.

## 1. Environment

| Item | Value | How read |
|---|---|---|
| OS / shell | Windows 11 Home 10.0.26300; Git Bash + PowerShell 5.1 | session env |
| Python (local) | **3.13.7** (CLAUDE.md §3 and CI say 3.12) | `python --version` |
| GNU make | 4.4.1 (WinGet) | `make --version` |
| Docker | engine 29.8.0 (Docker Desktop was not running; started it) | `docker version` |
| Postgres image | `pgvector/pgvector:pg17` @ `sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061` (created 2026-12-08) | `docker image inspect` |
| Postgres | **17.12** (Debian 17.12-1.pgdg13+1) | `show server_version` |
| pgvector | **1.0.0** | `select extversion from pg_extension where extname='vector'` |
| psycopg / numpy / fastapi / httpx / pytest / uvicorn | 3.3.6 / 2.2.6 / 0.136.1 / 0.28.1 / 8.3.5 / 0.46.0 | `pip show` |
| fastembed | **not installed** (`ModuleNotFoundError`) | `python -c "import fastembed"` |
| Embedder used | 256-d feature hashing (`rag/embed.py:19`) | code |
| `RAG_DSN` | `host=localhost port=5432 user=postgres password=postgres dbname=postgres` (local container `rlsp-pg`) | set for the run |

The code's default DSN (`rag/db.py:20`, `host=/tmp port=54329`) is a Unix socket and does not work on
Windows; `RAG_DSN` must be set.

## 2. Commands and verbatim output

### 2.1 `python -m pytest -q -rA` — exit 0, 26 s wall

```
PASSED tests/test_rls_proof.py::test_every_planted_flaw_is_caught
PASSED tests/test_rls_proof.py::test_no_unexpected_findings_on_leaky
PASSED tests/test_rls_proof.py::test_every_static_check_fires_on_leaky
PASSED tests/test_rls_proof.py::test_fixed_has_no_findings
PASSED tests/test_rls_proof.py::test_fixed_leak_bound
PASSED tests/test_rls_proof.py::test_oracle_rules
PASSED tests/test_rls_proof.py::test_app_does_not_answer_across_tenants
7 passed in 20.11s
```

### 2.2 `python -m harness.run --variant leaky --leak-probes 300` — exit 1 (expected), 4 s

```
leaky: 10 finding(s), 13 static finding(s), leak bound 221/300
```

| scenario | table | rpc | rpc_tenant_param | view | owner_role | pooled_session |
|---|---|---|---|---|---|---|
| cross_tenant | 0 | **8** | **10** | **10** | **12** | n/a |
| metadata_forged | **12** | **8** | **10** | **10** | **12** | n/a |
| other_group | **2** | **2** | **2** | **2** | **2** | n/a |
| other_private | **2** | **1** | **1** | **2** | **2** | n/a |
| revoked_user | **12** | **8** | **10** | **10** | **12** | n/a |
| deleted_document | **2** | 0 | 0 | 0 | **2** | n/a |
| anonymous | **18** | **15** | **16** | denied | n/a | n/a |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | **12** |

Leak bound per path: table 46/93, view 74/106, rpc 101/101 (221/300; Wilson 68.41–78.33%).
The `rpc_tenant_param` column differs from committed `reports/leaky.md` (pgvector 0.6.0) by ±1 in four
cells; the set of findings is identical. README already discloses ranking differences.

### 2.3 `python -m harness.run --variant fixed --leak-probes 300` — exit 0, 3 s

```
fixed: 0 finding(s), 0 static finding(s), leak bound 0/300
```

Per path: table 0/93, view 0/106, rpc 0/101. Reported "95% upper bound 1.00% (rule of three)".

### 2.4 `python -m harness.run --variant fixed --leak-probes 0 --recall` — exit 0, 28 s; run twice

```
fixed: 0 finding(s), 0 static finding(s)
```

| tenant | rows | mode | run 1 | run 2 | README (1.0.0 table) |
|---|---|---|---|---|---|
| tiny | 95 | ef_search=40 | 83.50% | 83.75% | 83.75% |
| tiny | 95 | ef_search=400 | 89.50% | 89.75% | 89.75% |
| tiny | 95 | iterative relaxed_order | 94.50% | 94.75% | 94.75% |
| small | 591 | ef_search=40 | 97.00% | 97.00% | 97.25% |
| small | 591 | ef_search=400 | 99.00% | 99.00% | 99.00% |
| small | 591 | iterative relaxed_order | 99.75% | 99.75% | 99.75% |
| large | 4977 | ef_search=40 | 99.25% | 99.25% | 99.25% |
| large | 4977 | ef_search=400 | 100.00% | 100.00% | 100.00% |
| large | 4977 | iterative relaxed_order | 99.50% | 99.50% | 99.50% |

Unfiltered baseline 99.25%. Queries with < 10 results: 0/40 in every cell on 1.0.0. (`diff` of runs 1
and 2 showed only the three tiny rows changed.)

**B1 (determinism, E5):** two identical runs on one machine differ by one hit (0.25 pt) for the tiny
tenant. Same seeds and data; the HNSW graph build is not deterministic. Results need a stated tolerance
(or a repeatable build) before `make verify-results` can pass.

**B2 (encoding, O4):** report Markdown contains byte `0x96` (cp1252 en dash) because `Path.write_text`
uses the locale encoding (`locale.getpreferredencoding()` = `cp1252`). Fix: `encoding="utf-8"` on every write.

### 2.5 Versions query

```
1.0.0
17.12 (Debian 17.12-1.pgdg13+1)
```

### 2.6 Splinter (pinned file) against the two baseline databases

`splinter.sql` fetched 2026-12-14 from `raw.githubusercontent.com/supabase/splinter/main/splinter.sql`,
sha256 `e652eb2be316eaf44ad523e8b0e6e76bb4952942be86692811064d0b72402b46` (the commit-SHA API call timed
out; pin by commit in week 5). Run with `psql -d <db> -f splinter.sql` on the shim databases. It runs
without error (one harmless `SET LOCAL can only be used in transaction blocks` warning).

| lint | rlsp_leaky | rlsp_fixed |
|---|---|---|
| anon_security_definer_function_executable (0028) | 2 | 0 |
| authenticated_security_definer_function_executable (0029) | 2 | 0 |
| security_definer_view (0010) | 1 | 0 |
| rls_references_user_metadata (0015) | 2 | 0 |
| auth_rls_initplan (performance) | 3 | **3** |
| extension_in_public | 1 | **1** |
| unindexed_foreign_keys / unused_index (performance) | 4 / 0 | 4 / 2 |

Not flagged on leaky: RLS not forced (F03), anon SELECT `USING (true)` (X04 — Splinter's lint text: SELECT
`USING (true)` policies "are intentionally excluded"), revocation (X01), document ACL (X02), no cascade (X03),
session-scoped claims (F05).

**B3:** the *fixed* variant breaks two CLAUDE.md rules that the harness does not check: `auth.uid()` in
policies is not wrapped as `(select auth.uid())` (Splinter `auth_rls_initplan` ×3), and `vector` is
installed in `public`, not `extensions`.

## 3. Known suspects (prompt §3.4)

| # | Suspect | Verdict | Evidence |
|---|---|---|---|
| 1a | `.gitignore` `results/*-*/` also matches `results/legacy-v0.1/` | **CONFIRMED** (planned pattern; not in `.gitignore` yet) | Scratch repo: `git check-ignore -v results/legacy-v0.1/fixed.md` → `.gitignore:1:results/*-*/`; `git add results/legacy-v0.1` → "paths are ignored … Use -f". Effect on the plan: Task 2 Step 6 writes `results/legacy-v0.1/README.md`, Step 8 adds the ignore, Step 9 `git add results/legacy-v0.1` skips that README. Files moved with `git mv` stay tracked. |
| 1b | CI glob `results/*-*/fixed.md` picks up the legacy folder | **CONFIRMED** | Same scratch repo: `ls results/*-*/fixed.md` → `results/2026-12-14-abc1234/fixed.md results/legacy-v0.1/fixed.md`. |
| 2 | `make db` fails when container `rlsp-pg` exists | **CONFIRMED** (planned recipe) | Re-ran the plan's exact `docker run -d --name rlsp-pg …` with the container up: `Conflict. The container name "/rlsp-pg" is already in use`, exit 125. |
| 3 | `bench` recipe `cmd; test $$? -eq 1` under Git Bash and `sh` | **CONFIRMED BROKEN on Windows — gate inverted** | Scratch Makefile, same recipe. Git Bash (`SHELL=C:/Program Files/Git/usr/bin/sh.exe`): child exits 1 → make 0; child exits 0 → make 2 (correct). **PowerShell** (`sh` not on PATH; make falls back to `cmd.exe`: `%COMSPEC%` expanded and `$$0` printed `$0`): child exits 1 → **make 2**; child exits 0 → **make 0**. Under cmd, `;` and `test $? -eq 1` become python arguments. From PowerShell, `make bench` succeeds exactly when the flaws are *not* caught. Ubuntu `sh` not run here; CI must prove it. |
| 4 | F06 uses `user_metadata` on the shim; real Supabase uses `raw_user_meta_data` | **CONFIRMED, with nuance** | Leaky policies read `auth.jwt() -> 'user_metadata' ->> 'tenant_id'` (`variants/leaky/schema.sql:53,57`). Supabase lint 0015 doc: user metadata "is designed to be manipulated by the user themselves"; its example insecure policy is `auth.jwt() -> 'user_metadata'`. Splinter matches `user_metadata` in policy text (`splinter.sql:827`). On real auth the JWT `user_metadata` claim comes from `auth.users.raw_user_meta_data`, which the user edits with `updateUser({data})`. What changes on real auth: (a) the forged value must reach the JWT via a real `updateUser` plus token refresh, not a hand-built claim (today `claims_for(..., metadata_tenant=1)` forges the claim directly); (b) a variant reading `auth.users.raw_user_meta_data` in SQL needs a grant on `auth.users`; whether 0015 also matches that form must be tested in week 1. |
| 5 | F05 proven on an app-side pool, not Supavisor transaction mode | **CONFIRMED** | `harness/probes.py:78-87` runs two `as_caller` blocks on one psycopg connection with `claims_scope="session"` (`set_config(..., false)`). No pooler is involved. Supabase "Accessing Postgres": transaction mode "Does not support session-level features (`SET` …)". "Not supported" is not "leaks"; must be reproduced on port 6543. |
| 6 | v0.1 recall used 40 queries/tenant and synthetic vectors | **CONFIRMED** | `harness/recall.py:65` `n_queries: int = 40`; vectors are Gaussian clusters (`recall.py:36,45`), 256-d. `reports/fixed.json` `queries_per_tenant: 40`. Also: 3 of 4 settings (no partition/partial index), no latency, Wilson computed over chunk hits rather than over full-recall queries, `ef_search=400` instead of the planned 200. |
| 7 | Actions pinned by tag; no `permissions:`; no `concurrency` | **CONFIRMED** | `.github/workflows/ci.yml:21,22,38`: `actions/checkout@v4`, `actions/setup-python@v5`, `actions/upload-artifact@v4`. No `permissions:` or `concurrency:` key. Service image by tag only. One job, no cache. |
| 8 | Splinter assumes Supabase roles/schemas; how to run it on the shim | **REFUTED as a blocker** | It ran on both shim DBs (§2.6). Needs roles `anon`/`authenticated` (the shim creates them); guards `storage.buckets` with `to_regclass`; `pgrst.db_schemas` defaults to `public`. Caveat: lints needing `pg_graphql` or other Supabase-only objects cannot fire on the shim, so the week-5 grid must run Splinter on the real CLI stack. |
| 9 | `harness/static_checks.py` duplicates Splinter | **CONFIRMED (partly)** | S01 ≈ 0028/0029 (fired on the same two functions); S02 ≈ 0010; S05 ≈ 0015; S03 "RLS not enabled" ≈ 0013. **Not** duplicated: S03 "not forced" (no `relforcerowsecurity` in splinter.sql), S04 SELECT `using(true)` (Splinter excludes SELECT), S06 anon SELECT grant (Splinter only via `pg_graphql_anon_table_exposed`), S07 cascade FK, S08 session-scoped claims. |
| — | Does `.github/modernize/` belong in the repo? | **No** | Untracked; has its own `.gitignore` = `*` (`git check-ignore` → `.github/modernize/.runtime/agent-hooks/.gitignore:1:*`). Written by the VS Code extension `vscjava.migrate-java-to-azure-1.25.0` (path in `telemetrySender.path`); hooks pipe agent payloads to that extension's `telemetrySender.js`. Not part of this project, and it holds an absolute local user-profile path. Recommend adding `.github/modernize/` to the root `.gitignore` in Phase 0.5 so it cannot be published by `git add -f` or a changed inner ignore. |

## 4. Other defects found while reading (recorded, not fixed)

| ID | Where | What |
|---|---|---|
| B4 | `harness/run.py:172` | Exit codes are 0/1 only. No 2 (recall gate) or 3 (invalid probes). |
| B5 | `harness/probes.py` | No canary validation: nothing proves by exact search that a probe's canary would be in the true top-k. A probe that cannot reach its canary counts as a pass (CLAUDE.md §2.3). |
| B6 | `harness/probes.py:115-116,151-153` | `InsufficientPrivilege` is a pass and, in `leak_bound`, still counts in N. Denied anon probes inflate N for the zero-leak bound. |
| B7 | `harness/probes.py:165`, `tests/test_rls_proof.py:52` | Zero-leak bound uses 3/N; CLAUDE.md §8 says `1 - 0.05**(1/N)`. The test pins 3/N via `approx(0.001)`. |
| B8 | `rag/embed.py`, schema `vector(256)` | 256-d hashing; CLAUDE.md §3 says fastembed 384-d. `RAG_EMBEDDER=fastembed` projects 384→256 with a random matrix. |
| B9 | `variants/fixed/schema.sql` | Policies use `memberships` lookups, not `auth.jwt()->'app_metadata'` (see conflicts C1). No `(select …)` wrap. No tenant-match trigger on sections (CLAUDE.md §6). `match_sections` has no `SET hnsw.iterative_scan`. Columns `visibility/group_name` vs §6 `acl_groups[]/sensitivity`. |
| B10 | `harness/probes.py:87` | `pooled_session` cleans the session only on the success path; an exception leaves session claims on the shared connection for the next probe. |
| B11 | `rag/answer.py:46-47` | App swallows `InsufficientPrivilege` and returns "could not find". Fine for the app; the verifier must not reuse it. Closed in week 6: the verifier maps a refusal to denied or invalid by the D5 rule and keeps it out of N (`tests/test_transports.py`; [fixed.md](../../results/2026-12-16-a6031fc/fixed.md)). |
| B12 | `requirements.txt` | Loose `>=` pins, no lockfile; `fastembed` absent. |
| B13 | CI | 3,000 probes on every push; no lint/type job; one job; no `env.json`. |
| B14 | `LICENSE`, README | Apache-2.0; ledger "Definition of done" says MIT (conflicts C4). |

## 5. Summary of state

- Works: the v0.1 loop end to end on pgvector 1.0.0 / PG 17.12 — 7/7 tests, 10/10 planted findings, 13
  static findings, fixed variant 0 findings and 0/300 leaks, recall runs including the iterative mode.
- Broken or risky: the planned `make bench` inverts from PowerShell; planned `make db` is not idempotent; the
  planned results ignore drops the legacy README and pollutes the CI summary; recall is not bit-reproducible;
  reports are not UTF-8 on Windows; no exit 2/3; no canary validation; fixed variant fails two CLAUDE.md rules.
