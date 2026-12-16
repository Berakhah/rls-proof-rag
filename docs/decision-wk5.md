# Decision record, week 5: the kill point

Date: 2026-12-16. Status: **Decided: Option A (continue the verifier build).**

Results folder: [`results/2026-12-16-e9fd7ff/baselines/`](../results/2026-12-16-e9fd7ff/baselines/).
Every number below comes from a file in that folder. Each one has a link.

## 1. Context

The project builds a verifier, `rlsproof`. It only makes sense if existing tools miss
real leaks. So in week 5 we ran three existing tools over the LeakyRAG flaws:

- **Splinter**: the Supabase database linter (one SQL query).
- **rlsgrid**: a tool that logs in as each role and tries reads and writes.
- **SupaShield**: a tool with three parts: `audit`, `lint` and `test` (behaviour probes).

We chose the rule before the run. It is in the
[week 5 spec, decision D1](superpowers/specs/2026-12-16-week-5-baselines-design.md) and in the
[roadmap](superpowers/plans/2026-12-14-rls-proof-rag-plan.md) (kill point, end of week 5):

> If the baselines miss 2 or fewer of the 13 database-layer flaws, stop the verifier build.
> Publish LeakyRAG as a benchmark. Move weeks 6–10 to deletion and revocation probes (Option 2).
> Otherwise, continue the verifier build.

The 13 database-layer flaws are F01–F03, F06–F10, F12 and X01–X04. A flaw is **missed** when no
tool flags it for its mechanism (D1). A flaw with two forms (F06, F07) is caught only if both forms
are caught (D11). The list of check IDs that count as a catch was committed before the run
([`baselines/mapping.json`](../baselines/mapping.json), D2).

## 2. The measurement

The run used the fixed schema first, then every flaw form and every twin. It ran on a local
scratch Supabase stack. That is 29 runs: the fixed schema, 15 flaw forms and 13 twins
([`coverage.csv`](../results/2026-12-16-e9fd7ff/baselines/coverage.csv)). The tree was clean at
commit `e9fd7ff` ([`env.json`](../results/2026-12-16-e9fd7ff/baselines/env.json):
`git_sha`, `git_dirty`).

### The count

Copied from [`summary.txt`](../results/2026-12-16-e9fd7ff/baselines/summary.txt):

```
missed 7 of 13: ['F03', 'F06', 'F09', 'F10', 'X01', 'X02', 'X03']
  tested and missed: ['F03']
  not tested by some tool: ['F06', 'F09', 'F10', 'X01', 'X02', 'X03']
```

7 is more than 2. Under the rule, the result is: **continue the verifier build.**

The missed flaws are real leaks. The LeakyRAG self-test passed for every form and twin:
"32/32 forms as the manifest says"
([`results/2026-12-16-44a6039/selftest.txt`](../results/2026-12-16-44a6039/selftest.txt)).
The flaw and schema files have not changed since that run.

### Per flaw

Cell values come from [`grid.csv`](../results/2026-12-16-e9fd7ff/baselines/grid.csv), one row per
form and tool. `caught` = a mapped finding that shows up with the flaw and not on the fixed schema
or the twin. `none` = no such finding. `inapplicable` = the tool skipped every probe, so it
tested nothing (D10).

| Flaw | Form | Splinter | SupaShield | rlsgrid | Flaw result | Kind of miss |
|---|---|---|---|---|---|---|
| F01 | F01 | caught | none | inapplicable | caught | — |
| F02 | F02 | caught | none | inapplicable | caught | — |
| F03 | F03 | none | none | inapplicable | **missed** | tested and missed |
| F06 | F06 | caught | none | inapplicable | **missed** (helper form not caught) | not tested |
| F06 | F06-helper | none | none | inapplicable | | |
| F07 | F07 | caught | none | inapplicable | caught | — |
| F07 | F07-tenant | caught | none | inapplicable | | |
| F08 | F08 | caught | none | inapplicable | caught | — |
| F09 | F09 | none | none | inapplicable | **missed** | not tested |
| F10 | F10 | none | none | inapplicable | **missed** | not tested |
| F12 | F12 | caught | none | inapplicable | caught | — |
| X01 | X01 | none | none | inapplicable | **missed** | not tested |
| X02 | X02 | none | none | inapplicable | **missed** | not tested |
| X03 | X03 | none | none | inapplicable | **missed** | not tested |
| X04 | X04 | none | caught | inapplicable | caught | — |

That is 8 caught cells: 7 by Splinter, 1 by SupaShield (`lint`).

- Splinter caught F01, F07 (both forms), F08 and F12 with lint 0029, `authenticated_security_definer_function_executable`
  (a `SECURITY DEFINER` function that logged-in users can call). It caught F02 with
  `security_definer_view` and the JWT form of F06 with `rls_references_user_metadata`
  ([`raw/`](../results/2026-12-16-e9fd7ff/baselines/raw/)).
- SupaShield caught X04 with `lint:ALWAYS_TRUE_USING`
  ([`raw/X04.json`](../results/2026-12-16-e9fd7ff/baselines/raw/X04.json)).
- F06 counts as missed. Splinter flagged the helper form only as a definer function
  (lint 0029 on `public.f06_tenant`, see
  [`raw/F06-helper.json`](../results/2026-12-16-e9fd7ff/baselines/raw/F06-helper.json)).
  The flaw is trust in user-editable metadata, so that finding is not a catch (D13).

"Not tested" means a tool that has a check for this flaw in the mapping could not run any
probe. "Tested and missed" means every mapped tool ran and found nothing (D14).

### Tool coverage

From [`coverage.csv`](../results/2026-12-16-e9fd7ff/baselines/coverage.csv), the same on all 29 runs:

| Tool | Status | Probed | Skipped | Why it skipped |
|---|---|---|---|---|
| Splinter | ok | 1 | 0 | — (one query over the whole schema) |
| SupaShield | ok | 0 | 80 | `test` part errored, so it is not counted (D12); `audit` and `lint` ran and count |
| rlsgrid | inapplicable | 0 | 300 | "no target row on this table" for all 300 probes |

SupaShield `test` detail, from the `skip_reasons` in
[`raw/fixed.json`](../results/2026-12-16-e9fd7ff/baselines/raw/fixed.json): 80 probes, 60
skipped, 4 errored, 16 passed. The 60 skips are 30 `NOT_NULL: Required column could not be
auto-filled` (on `document_sections` and `memberships`) and 30 `SEED_FAILED: duplicate key value
violates unique constraint` (on `documents` and `tenants`). Under D12, one errored probe drops
the whole `test` part.

### Twin false positives

[`twins.csv`](../results/2026-12-16-e9fd7ff/baselines/twins.csv) has a header and no rows. No tool
flagged a twin for anything that was not already on the fixed schema.

### Pins

From [`env.json`](../results/2026-12-16-e9fd7ff/baselines/env.json):

| Item | Value |
|---|---|
| Splinter | commit `cc529aa9d3eeffd2e64576c7591e60b22abd205c`, `splinter.sql` sha256 `e652eb2b…2b46` |
| rlsgrid | 0.5.7, wheel sha256 `ccf5992c…083d`; installed 0.5.7 |
| SupaShield | 0.3.0, commit `ab01656ba6e6664f6aca2879b3eec8270601b48d`; installed 0.3.0 |
| Supabase CLI | 3.6.0 |
| Postgres image | `public.ecr.aws/supabase/postgres:17.12.0.006` (Postgres 17.12) |
| pgvector | 0.8.2 |
| Node / Python | v24.19.0 / 3.12.14 |
| Lockfile | `uv.lock` sha256 `76e0a84d…c9c9` |

The other stack images (Supavisor, PostgREST, GoTrue, Kong, Edge Runtime) are listed in
`env.json` under `images`.

### Out of reach (not in the count)

F04, F05 and F11 live in Edge Function or app code. A database scanner sees no change for them.
They are `out-of-reach` for all three tools in
[`grid.csv`](../results/2026-12-16-e9fd7ff/baselines/grid.csv) and were not run (D1).

| Flaw | Path |
|---|---|
| F04 | Edge Function uses the service key and trusts `tenant_id` from the request body |
| F05 | session-level `SET` of the tenant on a pooled connection |
| F11 | context builder re-fetches documents with the service key |

## 3. What this count does not show

- **Schema fit.** Our tables use `bigint` ids and many `NOT NULL` columns. rlsgrid skipped all
  300 probes with "no target row on this table". SupaShield could not fill required columns or
  seed rows without key clashes. We think this is a schema fit problem, not a gap in what the
  tools can detect. We did not test that idea.
- **"Not tested" is not "cannot detect".** For six of the seven missed flaws, the behaviour
  tools did not run. The count says they gave no evidence. It does not say they would miss these
  flaws on a schema they can seed.
- **F03 is a weak "tested and missed".** No tool has a check for its mechanism (the API role owns
  the tables and RLS is not forced). Its mapping has no check IDs. So "tested" here only means no
  mapped tool was skipped.
- **Default and generated configs.** We used each tool's defaults. The rlsgrid and SupaShield
  configs (`baselines/rlsgrid.toml`, `baselines/policy.yaml`) were generated or written once
  against the fixed schema and then not changed (D2). A user who tunes them might get more.
- **Local stack only.** All runs used a local scratch Supabase stack, not a hosted project.
- **Pinned versions only.** The result holds for the versions above. Newer tool versions may
  behave differently.
- **One run.** Each form ran once. The tools here are not random, but we did not repeat the run.

## 4. Options

### Option A: continue the verifier build

This is what the pre-registered rule gives: 7 missed is more than 2.

- For: it follows the rule as written. F03 has no check in any tool. Splinter, which ran on
  every form, gave `none` on six of the seven missed flaws and on F06's helper form; it caught
  only F06's JWT form.
- Against: six of the seven misses are "not tested". A critic can say the count measures schema
  fit more than tool reach.

### Option B: run a fairness check first, then decide

Build a variant of the fixed schema with `uuid` ids (and seed values the tools can fill). Rerun
rlsgrid and SupaShield so their behaviour probes can run. Then apply the same rule to the new count.

- Cost: port the fixed schema, the 15 flaw forms, the 13 twins and the manifest seed to `uuid`
  ids, check the self-test on them, then rerun `make baselines`. This is our estimate, not a
  measurement: about one to two days.
- The outcome can change. If rlsgrid caught 5 or more of the 6 untested flaws, the count would
  drop to 2 or fewer, and the rule would say stop. F03 would stay missed in any case.
- Limit: SupaShield's `policy.yaml` sets ALLOW or DENY per role and table. It cannot say "user A
  must not read user B's row". So even on a `uuid` schema, its `test` part cannot express most of
  these tenant and group leaks. rlsgrid is the tool that could change the count.

## 5. Decision

**Option A: continue the verifier build.** Decided by the project owner on 2026-12-16.

Reason: the pre-registered rule gives this outcome (7 missed is more than 2). Six of the seven
misses are "not tested" because the schema does not fit rlsgrid and SupaShield; this is a known
limit of the count, not a reason to change the rule after the result.
