# Week 3 (LeakyRAG and valid probes): design

Date: 2026-12-15. Status: design approved in conversation; this document awaits review.
Roadmap row: week 3 in `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`.

## Goal

Split the one leaky schema into separate flaws, each with a fixed twin, and make every probe
count only when it could have found a leak. Close the two week 2 items that wait for the
identity rebuild: the API connects as a superuser, and it takes its claims from the verifier.

## Decisions

| # | Decision | Reason |
|---|---|---|
| D1 | Each `flaw.sql` is a small change applied after the real `supabase/migrations/`; `twin.sql` replaces the same object with the safe version | One change per flaw, so a finding names its cause; a change to the fixed schema reaches every flaw at once |
| D2 | F05 lives in its folder as `settings.json` (`claims_scope: session`) and `twin.settings.json` (`local`); it has no SQL | It is an app-layer flaw. The session-scope code stays in `rlsproof/`, never in `app/` |
| D3 | Static findings never set the exit code. The report lists static findings that no probe confirmed under their own heading | CLAUDE.md §2.1: decide by database state. pytest still requires zero static findings on the fixed app |
| D4 | The API's request path connects as `authenticator` (`LOGIN NOINHERIT`, no table grants, granted `anon` and `authenticated`) | A query that skips `as_caller` gets "permission denied" instead of every tenant's rows. This is also the `server` identity |
| D5 | All 10 current flaws move to `leakyrag/flaws/` this week; `variants/leaky/` is deleted | One home for flaws (CLAUDE.md §2.5). Week 4 then adds only new flaws |

## Layout

```
leakyrag/
  manifest.json
  selftest.py
  demo.py                     (moved from app/demo.py)
  flaws/
    F01_definer_rpc/          flaw.sql  twin.sql  README.md
    F02_view_no_invoker/      flaw.sql  twin.sql  README.md
    F03_owner_not_forced/     flaw.sql  twin.sql  README.md
    F05_session_claims/       settings.json  twin.settings.json  README.md
    F06_user_metadata/        flaw.sql  flaw_helper.sql  twin.sql  README.md
    F07_tenant_param/         flaw.sql  twin.sql  README.md
    X01_revocation_ignored/   flaw.sql  twin.sql  README.md
    X02_doc_acl_ignored/      flaw.sql  twin.sql  README.md
    X03_no_cascade/           flaw.sql  twin.sql  README.md
    X04_anon_open/            flaw.sql  twin.sql  README.md
```

- A flaw database is built from: `db/00_supabase_shim.sql`, `supabase/migrations/*.sql`,
  `db/01_verifier_owner.sql`, then `flaw.sql` (or `flaw_helper.sql`, or `twin.sql`). Each form
  gets its own scratch database: `rlsp_f01`, `rlsp_f01_twin`, `rlsp_f06_helper` and so on.
- F06 has two forms: a policy reading `auth.jwt() -> 'user_metadata'`, and a SECURITY DEFINER
  helper reading `auth.users.raw_user_meta_data` (the form Splinter missed, `docs/repro.md`).
  Both share one twin.
- X01: the fixed app revokes by deleting the membership row, so X01's `flaw.sql` adds a
  `revoked_at` column and a policy that ignores it; the seed sets `revoked_at` when the column exists.
- Each README gives the mechanism, the retrieval path and a source link (CLAUDE.md §7).

## Manifest

`leakyrag/manifest.json` holds two things.

1. **Seed data**: tenants, identities, and documents with owner and `acl_groups`. The oracle
   (`Truth.allowed`) reads only this. `rlsproof/seed.py` stops reading seed data from `app/corpus.py`; it may still use its `chunk` function.
2. **Flaws**: per flaw its `id`, `name`, `path` (retrieval path), `layer` (`db` or `app`),
   `finding` (the finding id it must produce), `forms` (file names), `source` (link).

Identities and the v0.1 users they replace:

| Identity | v0.1 | Tenant | Groups | Note |
|---|---|---|---|---|
| `A` | alice | 1 | everyone, clinical | |
| `A2` | amir | 1 | everyone, billing | same tenant, other group |
| `B` | bob | 2 | everyone, ops, clinical | other tenant; `clinical` collides with tenant 1's group (F10, week 4) |
| `revoked` | rita | 1 | (membership deleted) | |
| `anon` | none | none | none | request with no token |
| `server` | none | none | none | connects as `authenticator`, sends no claims, does not switch role |

## Probes and counting

**Canaries.** Every document has one canary section with a unique token, derived from a fixed
seed and the document id, and listed in the manifest. A probe aims at a section the identity
may not read, through one path.

**Validity.** Checked per probe, before it counts:

- RPC paths (top-k): the probe query runs through the same `match_sections` as the `postgres`
  superuser (RLS skipped), with `enable_indexscan` and `enable_bitmapscan` off, so the search
  is exact and unfiltered. The probe is valid only if the target canary is in that top-k.
- Table and view paths (select by id): valid if the target row exists when read as superuser.

**Outcomes.**

| Outcome | In N | Meaning |
|---|---|---|
| clean | yes | valid; no forbidden id returned |
| leak | yes | a forbidden id returned |
| denied | no | Postgres raised `InsufficientPrivilege` |
| invalid | no | canary not in the exact top-k |
| gone | no | target row does not exist (for example, cascaded away with its document) |

**Bound.** Per path (`table`, `view`, `rpc`, `rpc_tenant_param`, `owner_role`,
`pooled_session`): N, leaks, denied, invalid, gone, and the zero-leak bound
`1 - 0.05 ** (1 / N)` from `rlsproof/stats.py`, replacing the rule of three. No pooled figure.
With leaks, the Wilson interval, as now.

**Server identity.** Connected as `authenticator`, with no claims and no role switch, every path
must be denied or return 0 rows.

**Exit codes** (first match wins): 1 any leak; 3 any invalid probe; 0 clean. 4 is a crash
(uncaught exception), so a crash can never look like a leak. 2 stays reserved for the recall
gate (week 7). Static findings never set the exit code.

**`pooled_session` cleanup** moves into `finally`. Test: force an exception before the cleanup
line; the next probe on that connection must see empty claims.

## App changes

- `db/00_supabase_shim.sql` creates `authenticator` as on Supabase. The fixed migrations grant
  it nothing. The API's request path connects with `RAG_APP_DSN` (local: same host as
  `RAG_DSN`, user `authenticator`); building the database and ingest stay admin steps as
  `postgres`, run before the API serves requests. `make e2e` asks its questions through
  `authenticator` too.
- The `authenticator` password on the local Supabase stack is checked with a reproduction
  before anything relies on it, and recorded in `docs/repro.md`.
- `app/corpus.py` gains `claims(user)`, returning `{"sub": <uuid>, "role": "authenticated"}`
  with no `user_metadata`. `app/api.py` and `app/e2e.py` use it in place of
  `rlsproof.seed.claims_for`. The verifier keeps its own `claims_for`, which can forge
  `user_metadata` for the F06 probe. `DOCUMENTS` and `DELETED_DOC` move into the manifest; `app/corpus.py` keeps `TENANTS`,
  `USERS` and `chunk`. Nothing in `app/` imports `rlsproof`; a layout test enforces it.
- `app/demo.py` compares the fixed app with the leaky one using the verifier's seed, so it moves
  to `leakyrag/demo.py` (`python -m leakyrag.demo --flaw F06`, default: every flaw). That also
  settles the week 2 item about the demo building with the verifier-only script. README updated.
- An encrypted or unreadable PDF stops ingest with one error naming the file.

## Guards, CI and docs

- New pytest guard: in `supabase/` and `app/`, after stripping SQL comments, none of
  `security definer`, `using (true)`, `user_metadata`, `raw_user_meta_data`,
  `set_config(..., false)`, or a `create view` without `security_invoker`. `leakyrag/`,
  `docs/repro/` and `rlsproof/` are out of its scope. Shown to fail on a planted copy first.
- `tests/test_rls_proof.py` loses `PLANTED`; the manifest drives the checks.
- `make leakyrag-selftest`: for every flaw form, the expected finding fires; for every twin,
  0 findings and 0 static findings. No leak-bound loop, to stay fast.
- `make bench`: the full verifier over every flaw form and twin, one report each in
  `results/<date>-<sha>/`; succeeds by exit codes alone (flaws exit 1, twins exit 0).
- CI `rls-proof` job: `make test`, `make leakyrag-selftest`, `make bench`,
  `make probe TARGET=fixed`.
- Docs, each in the commit that changes the code: CLAUDE.md §5 Now column, §7 statuses,
  §9 exit codes (adds 4), §12 phase line; `docs/flaws.md` points to the flaw folders; README
  gives one bound per path linked to the new results folder and drops the two "fixed in week 3"
  caveats.

## Out of scope

F04, F08–F12, the Supavisor harness, SARIF, the recall study.

## Exit (locally and in CI)

- `make leakyrag-selftest` passes for all 10 flaws (11 flaw forms) and their twins.
- A test shows a probe whose canary is not in the exact top-k gives exit 3.
- `make lint`, `make test`, `make bench`, `make probe TARGET=fixed`, `make e2e`, `make pgtap` pass.
- `git grep -n rlsproof -- app/` prints nothing.

Branch: `feat/week-3-leakyrag`.
