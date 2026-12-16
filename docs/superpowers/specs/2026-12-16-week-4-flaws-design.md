# Week 4 (remaining flaws): design

Date: 2026-12-16. Status: design approved in conversation; this document awaits review.
Roadmap row: week 4 in `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`.

## Goal

Plant F04 and F08–F12, rebuild F07, give each a fixed twin, and find out whether F05's claims
bleed also happens through Supavisor. Every flaw must leak by returned row ids or assembled
context, and every twin must be clean.

## Decisions

| # | Decision | Reason |
|---|---|---|
| D1 | F04 and the F05 Supavisor check run on a real local Supabase stack with their own command and CI job. Everything else stays on plain Postgres | A simulation would prove nothing about Edge Functions or Supavisor. The other flaws do not need the stack |
| D2 | F08's definer helper returns content, and the search does not join back to the tables for those rows | The fixed `match_sections` joins `document_sections` and `documents` at the end. That join runs as the caller and would hide the leak |
| D3 | F10 is planted in the `documents` policy, not in an RPC. CLAUDE.md §7 changes its path to "Any" | As a definer RPC the verifier could not tell it from F01 |
| D4 | F11's context builder fetches the documents pinned in the request | Re-fetching documents that the search returned cannot leak here: a chunk is readable only if its document is |
| D5 | F12 is planted on `match_sections_vector`. The docs say it has the same mechanism as F01 | It probes a path that nothing covers today. The week 5 kill point counts missed flaws, so the overlap must be visible |
| D6 | F07 gets a new main form with a metadata filter. The v0.1 form stays as `F07-tenant` | Without the old form, no flaw would prove that the `rpc_tenant_param` path can detect a leak |

## Flaws on plain Postgres

| Form | Planted change | Twin | Path | Finding | Static |
|---|---|---|---|---|---|
| F07 | new function `match_sections_filtered(query_embedding, filter jsonb, match_count)`, SECURITY DEFINER; the caller's `filter` is the only isolation | same function, SECURITY INVOKER | `rpc_filter` (new) | F-TENANT-PARAM | S01 |
| F07-tenant | `match_sections_for_tenant` as SECURITY DEFINER (today's F07) | shared with F07 | `rpc_tenant_param` | F-TENANT-PARAM | S01 |
| F08 | full-text branch moved to a definer helper that returns content; `match_sections` stays an invoker | same helper as invoker | `rpc` | F-RPC-BYPASS | S01 |
| F09 | composite key replaced by `document_id` alone, still `ON DELETE CASCADE` | composite key restored | `table` | F-TENANT-MISMATCH (new) | S09 (new) |
| F10 | `documents_read` compares group names and does not compare the tenant | the fixed policy | `table` | F-CROSS-TENANT | none |
| F11 | `settings.json`: pinned documents are read as `service_role` | `twin.settings.json`: context comes only from `match_sections` rows | `context` (new) | F-CONTEXT-BYPASS (new) | S10 (new) |
| F12 | `match_sections_vector` as SECURITY DEFINER | invoker, with `hnsw.iterative_scan = relaxed_order` | `rpc_vector` (new) | F-RPC-BYPASS | S01 |

The manifest lists findings per flaw, so both F07 forms must give the same finding. Every new
function in a flaw or twin revokes its default grants, then grants execute to `authenticated` only.

### Verifier changes

- **Function paths.** `match_sections_filtered` exists only in the F07 databases. A path whose
  function is absent shows as "n/a" and is left out of the leak bound. To stop a missing function
  from passing as clean, the self-test also requires at least one valid probe on the manifest's
  `path` for every form, twins included.
- **Misfiled chunk (F09).** The manifest gains one section that belongs to a tenant 1 clinical
  document but is stored with a tenant 2 document's id. The oracle judges it by the document it
  belongs to. The seed inserts it in a savepoint and accepts exactly one error, a foreign key
  violation. With the key in place the row does not exist, so its probes count as "gone".
  A new scenario, `misfiled_chunk`, has B aim at it. The other tenant 1 scenarios leave it out.
- **X03 also has no foreign key**, so the misfiled chunk lands there too. B cannot read it under
  X03's policy; A2 can, which is the F-DOC-ACL finding X03 already expects.
- **S09** fires when a foreign key to `documents` exists but leaves out `tenant_id`. With no key at
  all only S07 fires, so X03's expected checks do not change.
- **Forged metadata (F10).** The `metadata_forged` scenario uses B, so any plain cross-tenant leak
  also shows there. It is reported as F-METADATA-TRUST only for ids that B cannot read without
  forging.
- **Context path (F11).** The probe sends the query with the target's document id pinned, then
  looks for canary tokens in the assembled context text. The builder lives in `rlsproof/`, next
  to the F05 helper, and never in `app/`. A leak here that also shows on the `rpc` path is
  reported under `rpc` only, so F01 and F08 keep one finding each.
- **S10** fires when the settings make the context builder read as `service_role`.

After this, plain Postgres has 15 flaws: 17 flaw forms and 15 twins, 32 in total. F04 and its twin
bring the set to 16 flaws.

## Flaws on the Supabase stack

`make leakyrag-stack` runs `python -m leakyrag.stack`. It builds a scratch project in a temporary
folder: a copy of `supabase/` with its own project id, the pooler enabled in transaction mode, and
the F04 functions added. The committed `supabase/` folder gets no flawed code, and the
developer's own local database is not reset. The ports are the same, so the command stops with a
clear message if another stack is running; it does not stop that stack itself. At the end it stops
and removes only its own project.

**F04.** `leakyrag/flaws/F04_edge_service_key/` holds `index.ts` (flaw) and `twin.ts`.

- Flaw: creates a client with the service key and reads `document_sections` filtered by the
  body's `tenant_id`.
- Twin: forwards the caller's `Authorization` header and calls `match_sections`.
- Probe: B signs in and sends `tenant_id: 1`. The outcome is judged by returned section ids, with
  the same exact top-k validity rule.
- Expected: F-EDGE-SERVICE-KEY (new) for the flaw, no finding for the twin.
- The manifest marks F04 as a stack flaw, so the plain Postgres self-test does not list it as
  passed or skipped in silence: it prints that F04 runs under `make leakyrag-stack`.

**F05 on Supavisor.** Clients share a small pool in transaction mode. One sets A's claims with
`set_config(..., false)`; the next sends no claims and reads.

- A probe is valid only if `pg_backend_pid()` shows that both requests used the same server
  connection. Otherwise it is invalid, not clean.
- The twin, with transaction-local claims, runs through the same pooler and must be clean.
- The result is recorded either way. The docs claim bleed on Supavisor only if this run shows it.
  F05 stays a kept flaw through the app pool whatever the result.

**Settle by reproduction first** (recorded in `docs/repro.md`), because none of these is shown yet:

1. The CLI serves a function from the scratch project, and its image can be pulled.
2. Seeded users with fixed ids can get real tokens from Auth.
3. Which login name Supavisor accepts locally, and whether `authenticator` can use it.

**Limit.** If F04 does not leak after one day of work, it is dropped and the reason is recorded
(CLAUDE.md §7). It is also the first item to cut if the week runs late.

## Outputs, CI and docs

- Stack reports and `env.json` go to `results/<date>-<sha>/stack/`, including the CLI, Postgres,
  edge-runtime and Supavisor image versions. Exit codes are those of CLAUDE.md §9.
- CI gains a `leakyrag-stack` job with the CLI pinned as in the `pgtap` job. It is separate, so a
  failed image pull does not hide the plain Postgres results.
- `make bench` is rerun and the new results folder replaces the week 3 one in README links.
- Docs, each in the commit that changes the code: CLAUDE.md §4 (new command), §5 Now column, §7
  statuses with F10's path and F12's note, `docs/flaws.md`, README, and one README per flaw folder.

## Testing

Each flaw is test-first: the self-test must fail because the leak is expected and the flaw is
missing, then pass with the flaw, then pass with the twin. Separate tests cover what could hide a
leak:

- a path with no valid probes fails the self-test;
- the seed re-raises any error other than the foreign key violation;
- F10 reports no F-METADATA-TRUST, and F06 still does;
- S09 fires for F09 and not for X03;
- a pooler probe served by a different server connection is invalid.

The pull request bench uses 300 probes, and only a few can hit the single misfiled chunk. The
random seed is fixed, so the result repeats. If that run finds no F09 leak, the pull request bench
gets more probes; the check is not relaxed.

## Out of scope

Baseline tools (week 5), automatic discovery of functions (week 6), Edge Function and context
probes against arbitrary apps (week 7), and any hosted Supabase project.

## Exit (locally and in CI)

- `make leakyrag-selftest` passes for all 32 plain Postgres forms, or for those kept.
- `make leakyrag-stack` passes for F04 and its twin, and records the F05 Supavisor result.
- `make lint`, `make test`, `make bench`, `make probe TARGET=fixed`, `make e2e`, `make pgtap` pass.
- Every dropped flaw is recorded in `docs/flaws.md` with its reason.

Branch: `feat/week-4-leakyrag`.
