# Week 8 design: GitHub Action, SARIF 2.1.0, pgTAP replay, report, docs

Date: 2026-12-17. Branch: `feat/week-8-action-sarif` (from `b4043ee`).
Repo plan row: week 8, exit "Action green on a fresh demo repo in ≤ 10 lines of YAML".

## Decisions (agreed in brainstorming)

- D1. The Action probes the **caller's own migrations**, which must follow the CLAUDE.md §6 contract.
  A schema that does not match exits 4 with the missing objects named. No generic table mapping.
- D2. The exit test runs on a **new public GitHub demo repo**. Files are prepared here under
  `examples/demo-repo/`; the user creates and pushes the repo (or approves `gh repo create`).
- D3. Packaging: **composite action**, `action.yml` at the repo root. It starts Postgres itself
  (`docker run`), since a composite action cannot declare `services:`.
- D4. SARIF location comes from a **text search** of the caller's migrations, not a SQL parser.
- D5. pgTAP replay covers the `sql` transport only; other transports are listed, not dropped.
- D6. No flaw SQL is committed outside `leakyrag/flaws/` (rule 5). The CI fixture that must leak is
  assembled at job time by copying `leakyrag/flaws/F01_definer_rpc/flaw.sql` into a temp folder.
- D7. `db/01_verifier_owner.sql` stops naming our policies. It becomes a `do` block over
  `pg_policies` on the four contract tables, so it works on any schema that meets the contract
  and the `owner_role` probe (F-OWNER-BYPASS) still runs on callers' migrations. Added after
  review: the old file named `memberships_own`, `tenants_member`, `documents_read` and
  `sections_read`, so any other schema would have failed in the overlay with exit 4.
- D8. The pgTAP replay tests run under `make pgtap` (Supabase stack), not in the plain `pgvector`
  image: that image very likely has no pgTAP, and installing it with `apt-get` at run time
  would be unpinned (rule 6). The plan keeps a one-command check (`create extension pgtap` in
  the pinned image) only to confirm this.

## 1. Verifier input: `--migrations DIR`

`rlsproof.run` gets a third target kind beside `fixed` and the flaw forms:

```
python -m rlsproof.run --migrations DIR [--probes-per-path N] [--out DIR]
```

`--variant` and `--migrations` are mutually exclusive; one is required (usage error → exit 4).

Steps:
1. Create a scratch database `rlsp_migrations` (existing `create_database`, rule 7 guard unchanged).
2. Apply `db/00_supabase_shim.sql`, then every `DIR/*.sql` in filename order. A migration that
   errors → exit 4, file name in the message.
3. **Contract check**, before the overlay (new `rlsproof/contract.py`, one function
   `check(conn) -> list[str]`):
   tables `tenants`, `memberships(user_id, tenant_id, group_ids)`,
   `documents(id, tenant_id, owner_id, title, acl_groups)`,
   `document_sections(id, document_id, tenant_id, content, embedding, fts)` with `embedding`
   of type `vector(384)`, and function `match_sections(vector, text, integer)`. Any missing item
   → exit 4 listing all of them. Nothing is seeded into a non-matching schema.
4. Apply `db/01_verifier_owner.sql` (generic, D7): give `rag_owner` the four tables, and add
   `rag_owner` to each of their policies' roles unless the policy already applies to `public`.
   An overlay error → exit 4, named as the overlay, not as a caller migration.
5. Seed, delete, discover, probe, bound: unchanged (`run_on`). Variant name: `migrations`.

The `fixed` variant and the flaw forms use the same generic overlay, so `make probe TARGET=fixed`
and `make leakyrag-selftest` re-prove it; their order (overlay before the flaw SQL) is unchanged.

The fixed app's own `supabase/migrations/` must pass this path with 0 leaks — that is the
regression check that `--migrations` and `--variant fixed` agree.

## 2. Outputs

All built from the report dict `run_on` returns. No probe is re-run.

### 2.1 SARIF 2.1.0 → `<variant>.sarif` (`rlsproof/sarif.py`)

- `tool.driver.name = "rlsproof"`, `version` = git sha, `rules[]` = every finding class in
  `run.py` (`TABLE_FINDINGS`, `SYNTHETIC_FINDINGS`, `RPC_BYPASS`, `TENANT_PARAM`, `VIEW_BYPASS`,
  `EDGE_FINDING`), `shortDescription` = its title, `properties.static_checks` = its S-ids.
- One `result` per (finding id, path). `level = "error"`. `message.text` lists scenarios,
  transport and leaked section IDs (database state, rule 1).
- `locations[0].physicalLocation`: search the migrations folder for
  `create (or replace )?(function|view|table|policy)` naming the path's object; take the last
  match in filename order (the definition in force). Not found → first migration file, line 1,
  `properties.located = false`. For the `fixed`/flaw-form variants, search `supabase/migrations/`
  plus the form's `flaw.sql`.
- Invalid probes, unprobed paths and short-of-N paths →
  `invocations[0].toolExecutionNotifications` (level `warning`), and
  `invocations[0].exitCode` = the verifier's exit code. Never `results`.
- Test: validate output against the SARIF 2.1.0 schema, vendored at
  `tests/fixtures/sarif-schema-2.1.0.json`, using `jsonschema` (dev dependency; reason: the only
  way to prove the file is valid SARIF without uploading it).

### 2.2 pgTAP replay → `replay/<finding>-<n>.sql`

One file per failing (scenario, path) cell whose transport is `sql` and whose path kind is
`table`, `view` or `rpc`. Each file is self-contained:

```sql
begin;
select plan(1);
-- rows the probe needs: tenants, the identity's membership, leaked documents + sections
insert into ... ;                       -- embeddings as vector literals
set local role authenticated;           -- or anon
select set_config('request.jwt.claims', '<claims json>', true);
select is_empty($$ <path call> where id = any('{...}'::bigint[]) $$, '<finding>: <scenario> on <path>');
select * from finish();
rollback;
```

It runs with `supabase test db` against the caller's migrations: fails now, passes once fixed.
Paths `pooled_session`, `context`, `owner_role`, `edge` get no replay; the report lists them under
"No pgTAP replay (needs pooler / app / HTTP)".

Test: for F01 (rpc), F02 (view) and X04 (table), the emitted replay fails on the flaw form and
passes on its twin. The test runs under `make pgtap` on the Supabase stack (D8) and reads
`ok`/`not ok`; pytest only checks that the emitter writes the expected files and SQL.

### 2.3 Markdown

`render()` gains a "Files" section: link to `<variant>.sarif`, the replay files, and the
no-replay list. The per-path N / leaks / bound table is unchanged.

## 3. Action, demo repo, docs, traceability

### 3.1 `action.yml`

Inputs: `migrations` (default `supabase/migrations`), `probes` (default `300`),
`upload-sarif` (default `true`). Outputs: `exit-code` (the verifier's code) and `sarif` (path of
`migrations.sarif`), so a caller can tell a leak (1) from a crash (4). Steps:

1. `docker run -d` the pgvector image pinned by digest (same digest as `ci.yml`), published on a
   free port; wait on `pg_isready` (timeout → exit 4).
2. `astral-sh/setup-uv` pinned by SHA; `uv sync --locked` in `${{ github.action_path }}`.
3. `uv run python -m rlsproof.run --migrations "$GITHUB_WORKSPACE/<input>" --probes-per-path <probes> --out "$RUNNER_TEMP/rlsproof"`
   with `RAG_DSN` pointing at the container; record the exit code.
4. `if: always()`: append `migrations.md` to `$GITHUB_STEP_SUMMARY`; upload the folder (incl.
   `replay/`) with `actions/upload-artifact` pinned by SHA; if `upload-sarif` and the run is not a
   pull request from a fork (its token cannot write `security-events`), upload with
   `github/codeql-action/upload-sarif` pinned by SHA. A skipped upload is noted in the step summary.
5. Exit with the verifier's code.

### 3.2 CI job `action-selftest` (in `ci.yml`)

- `uses: ./` with `migrations: supabase/migrations` → must exit 0.
- Build `$RUNNER_TEMP/leaky/` = `supabase/migrations/*` + `leakyrag/flaws/F01_definer_rpc/flaw.sql`
  (renamed to sort last); `uses: ./` with an `id`, `upload-sarif: false`, `continue-on-error: true`;
  then assert `steps.<id>.outputs.exit-code == 1` and `F-RPC-BYPASS` in the file at
  `steps.<id>.outputs.sarif`. Nothing flawed is committed (D6).
- Same, with the four policies of `supabase/migrations/` renamed by `sed` at job time → must exit 0.
  Proves the generic overlay (D7) on a schema whose names differ from ours.

### 3.3 Demo repo (`examples/demo-repo/`)

- `supabase/migrations/` copied from this repo; `.github/workflows/rls-proof.yml` ≤ 10 lines:
  `on`, one job with `permissions: security-events: write, contents: read`, checkout,
  `uses: <owner>/rls-proof-rag@<full sha>`.
- `README.md`: what it shows; how to see it fail (add F01's SQL from this repo as a migration).
- Order: merge week 8 → push this repo → user creates the demo repo → green run URL recorded in
  `docs/` as the exit evidence.

### 3.4 Docs

- README: "Use it in CI" with the YAML; extend `## Limits` with: §6 contract required; migrations
  run on plain Postgres plus `db/00_supabase_shim.sql`, so objects the shim lacks (for example
  `storage`, or `auth` tables beyond what the shim fakes) make the run exit 4; hashing
  embedder (probes do not measure real-model recall); no replay for pooler/app/edge paths; regex
  SARIF location; local throwaway database only (rule 7). Every number links to `results/`.
- `SECURITY.md`: how to report; planted flaws are intentional and live only in `leakyrag/flaws/`;
  the Action sends nothing off the runner and never connects to a non-local database.

### 3.5 Traceability

Refresh every row in `docs/audit/traceability.md` that is not marked done and whose Phase tags
are all ≤ W7 (35 rows at `b4043ee`), plus the one row tagged `W7, W9`: 36 rows in all.
Tags: `0` (9), `0.5` (6), `0 (amend RP)` (3), `W5` (3), `W7` (4), `W7, W9` (1), and one row each
of `0, W7`, `0 stub, W5`, `0.5 (behavior commit)`, `0.5 (docs commit)`, `0.5 (env), W6–W7`,
`W2`, `W2 (built)`, `W2, W7`, `W3–W4`, `W4, W7`. Rows that name a week after W7 (`0 → W9`,
`0 stub, W9`, `0.5 → W9`, `0.5, W10`, `0.5, W8, W10`, `W8–W10`) are left for their later week.
Check each row against the repo, update state and evidence links. Close the two W8 rows at the end. Update the header's "How current" line.
Rows already marked done are not re-checked.

## Error handling

| Case | Result |
|---|---|
| neither or both of `--variant` / `--migrations` | exit 4 (usage) |
| migration SQL error | exit 4, file named |
| overlay SQL error (after a passing contract check) | exit 4, named as the overlay |
| contract mismatch | exit 4, every missing object named |
| Postgres container not ready in time | exit 4 (action step) |
| SARIF/replay write fails | exit 4 (a crash never looks like clean or leak) |
| object not found for SARIF location | result kept, `located=false` |

## Testing and proof

- pytest (TDD, failing test first): contract check (missing table/column/function → names);
  `--migrations supabase/migrations` → 0 findings, exit 0; `--migrations` with F01 added → exit 1;
  SARIF schema-valid for a leaking and a clean report; location search (found / not found);
  replay fail-on-flaw, pass-on-twin; exit-4 paths in the table above.
- Proof commands: `make lint`, `make test`, `make probe TARGET=fixed`, `make leakyrag-selftest`,
  CI `action-selftest` green, demo repo run green (URL recorded).
- Reviewers (CLAUDE.md §11): `ecc:code-reviewer` (Action, SARIF, emitter); `ecc:python-reviewer` +
  `ecc:silent-failure-hunter` (`--migrations`, contract); `ecc:security-reviewer` (no flaw SQL
  outside `leakyrag/flaws/`, Action never touches remote DBs); `ecc:doc-updater` (README, SECURITY,
  traceability).

## Out of scope

Generic schema mapping; replay for pooler/app/edge paths; a Marketplace listing; recall in the
Action (`--recall` stays a `make recall` concern); agreement redesign from week 7a.
