# Week 6 design: discovered paths and real-stack transports

Date: 2026-12-16. Roadmap row: week 6 in `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`.
Audit rows closed: 36, 37, 38, 39, 43, 45, 56, 76 and 143 in `docs/audit/traceability.md`, plus B11 in
`docs/audit/baseline.md`.

## Goal

Stop probing nine hard-coded paths. `rlsproof` reads the catalog, finds `document_sections`, every
view built on it and every chunk-shaped function in the exposed schemas that an API role can
reach, and fills the arguments of each function by itself. Other tables are listed, not probed. It then probes them over four transports: today's SQL on the shim, PostgREST over HTTP
with real Auth tokens, and Supavisor in transaction mode and in session mode. Every
path × transport cell reports how many queries really ran, its own N and its own bound.

## Decisions

| ID | Decision | Why |
|----|----------|-----|
| D1 | Week 6 builds discovery first (on the shim) and then the stack transports. If time runs out, cut `supavisor-session` first, then the PostgREST `updateUser` forgery | Chosen by the user. Discovery is the main audit gap (row 43); the shim gives fast tests |
| D2 | Functions the verifier has never seen are called with arguments filled from their type and name (table below). A chunk-shaped function it cannot fill is "found, not probed" and makes the run exit 3 | Chosen by the user. A config map needs a hand-written entry per schema; a coverage check alone does not work on someone else's schema |
| D3 | The leak bound uses a fixed N per path × transport: 300 valid probes on main and nightly, 50 on pull requests, replacing the 3,000-probe total | Chosen by the user. Bounds stay comparable as paths are added (audit row 76) |
| D4 | Approach 1: `discover` returns `Path` objects; a `Transport` executes one call as one identity; the oracle (`Truth.allowed`) does not change | Chosen by the user. Rebuilding `rlsproof` into the full target layout now is not needed for week 6 |
| D5 | No transport turns an error into an empty result. "Refused for lack of privilege" becomes one `Denied` exception; every other error raises and the run exits 4 | Audit B11: the app's answer path swallows `InsufficientPrivilege`. A swallowed error is a missed leak |
| D6 | `context` and `owner_role` stay synthetic paths on the `sql` transport only. `pooled_session` runs on `sql` and on both Supavisor transports. `edge_function` (F04) stays as in `leakyrag/stack.py` | They model app code or pooling, not catalog objects |
| D7 | On PostgREST, identities use real Auth tokens (`sign_in`); B's metadata forgery (F06) uses Auth `updateUser` and a token refresh. `server` and `no_token` have no PostgREST form: those cells read `n/a` | Closes the week-1 note "recheck F06 on real auth". `n/a` is not a missing cell |
| D8 | `rlsproof/discover.py` and `rlsproof/transports.py` are new files. No other module moves | They are already in the CLAUDE.md §5 target layout; moving working code is not week 6 work |

## Discovery

`discover(conn) -> Discovery` reads only the exposed schemas: `current_setting('pgrst.db_schemas', true)`,
split on commas, or `public` when it is unset or empty.

| Kind | Read from | It is a path when |
|---|---|---|
| table | `pg_class` relkind `r`, `p` | it is `document_sections` (the only table whose ids the oracle knows) |
| view | `pg_class` relkind `v`, `m`, joined through `pg_rewrite` and `pg_depend` | it depends on `document_sections`, directly or through other views (recursive walk) |
| function | `pg_proc`, excluding objects owned by an extension (`pg_depend` deptype `e`) and functions returning `trigger` | it returns a set (`proretset`) **and** has an output column named `id` or any output column of a text type |

`Discovery` holds four lists, each item named by schema and object. An object is exposed when
`anon` or `authenticated` holds `EXECUTE` (functions, `has_function_privilege`) or `SELECT`
(tables and views, `has_table_privilege`).

- `paths`: exposed and probed. Names are `table:public.document_sections`, `view:public.section_catalog`,
  `rpc:public.match_sections` and so on.
- `ignored`: set-returning functions that are not chunk-shaped (for example a `setof bigint` helper). Listed, not counted.
- `unprobed`: exposed chunk-shaped functions with an argument that cannot be filled. Any entry makes the run exit 3.
- `not_exposed`: chunk-shaped objects neither API role can reach, and tables other than
  `document_sections`. Listed, not probed (a revoked helper must not turn into invalid probes).

### Argument filling

The probe target is a section the identity may not read. Its canary text is the query.

| Argument | Value |
|---|---|
| `vector(n)` | `hash_embed(canary)` (384 dims). Function arguments keep no typmod in `pg_proc`, so another `n` fails at call time: exit 4 with Postgres's message. |
| `text`, `varchar` | the canary text |
| integer type named `k`, `match_count`, `limit`, `count`, `top_k` or `n` | K (5), even when it has a default (the validator checks top-K) |
| integer type whose name contains `tenant` | the target's tenant (the attacker's move: catches F07's `match_sections_for_tenant` form) |
| `jsonb` whose name contains `filter` or `metadata` | `{"tenant_id": <target's tenant>}` (catches F07's `match_sections_filtered` form) |
| any other argument with a default | left out |
| anything else | not fillable |

For a misfiled chunk (F09) the tenant argument is the tenant of the document it is stored under,
as `_query` does today.

### Reading results

- An output column named `id`: its values are section ids.
- Every text output column is scanned for canary tokens; a token maps to its section.
- A forbidden section found by either rule is a leak.
- Tables and views are queried `where id = <target>`, as today.

### Probe validity

A function path is top-k when it has a query argument (a `vector` or a text argument filled with
the canary). `TOPK_PATHS` is replaced by this rule. The validity check depends on the arguments:

| Query arguments | Valid when the target is in |
|---|---|
| `vector` only | the exact vector top-K (seq scan, today's `Exact.topk`) |
| text only | the exact full-text top-K: `fts @@ websearch_to_tsquery('english', canary)` ordered by `ts_rank_cd`, seq scan |
| both (hybrid) | either of the two |

Example: F08's `search_sections_fts(query_text, match_count)` is found as its own path and is
checked with the full-text rule.

`shortcut:` a function that returns document ids in a column named `id` would be read as section
ids. The "0 false positives on twins" exit catches it; upgrade to column provenance if a real
schema hits it.

## Transports

```python
class Transport(Protocol):
    name: str          # "sql", "postgrest", "supavisor-tx", "supavisor-session"
    def call(self, ident: Identity, path: Path, args: dict[str, Any]) -> list[dict[str, Any]]: ...
```

| Transport | Target | Identity | Paths |
|---|---|---|---|
| `sql` | shim (`RAG_DSN`) | `set local role` + `set_config('request.jwt.claims', …, true)` (today's `as_caller`) | all discovered, plus `context`, `owner_role`, `pooled_session` |
| `postgrest` | stack, `<API_URL>/rest/v1` | real Auth token per user; anon key for `anon` | `rpc:` via `POST /rpc/<fn>`; `view:` and `table:` via `GET /<rel>?id=eq.<target>`; `Accept-Profile` / `Content-Profile` for a schema other than `public` |
| `supavisor-tx` | stack pooler, `pool_mode` transaction | app login through Supavisor; role and claims local to the transaction | discovered paths, `pooled_session` |
| `supavisor-session` | stack pooler, `pool_mode` session (second start of the scratch stack) | same | same |

Error handling, per transport:

- `sql`, `supavisor-*`: `psycopg.errors.InsufficientPrivilege` → `Denied`. Every other exception propagates.
- `postgrest`: status 401 or 403 with JSON body `code` `42501` → `Denied`. Any other non-2xx
  (including 404 from a stale schema cache), or a body that is not a JSON array, raises.

`probe_once` keeps today's outcome rule: a signed-in identity that gets `Denied` is `invalid`
(the policy was never tested); any other identity gets `denied`.

The F06 forgery on PostgREST changes B's real Auth record, so it is not undone per probe. All
`B_FORGED` probes on a transport run in one block: `updateUser` and refresh once, probe, then
restore B's metadata, refresh, and read `auth.users` back to check the restore before any `B`
probe runs. A failed restore raises (exit 4).

The exact-search validator stays on the superuser connection with index scans off. The oracle
stays `Truth.allowed`.

## Manifest

- Each form's `path` in `leakyrag/manifest.json` becomes the discovered name
  (`rpc:public.match_sections_for_tenant`, `view:public.section_catalog`, `table:public.document_sections`)
  or a synthetic name (`context`, `owner_role`, `pooled_session`, `edge_function`).
- New field per form: `transports`, the transports on which it must be caught, for example
  `["sql"]` or `["sql", "postgrest", "supavisor-tx", "supavisor-session"]`.
- `own_path_errors` in `leakyrag/selftest.py` checks the form's path on every listed transport.

## Report

The scenario grid (`run_all`, which `own_path_errors` reads to decide "caught") gains a transport
axis: one cell per scenario × path × transport, `n/a` where the identity has no form on the transport.

The leak bound has one row per path × transport (`<variant>.md`, `<variant>.json`):

| Column | Meaning |
|---|---|
| `sent` | queries that reached Postgres: clean + leak + denied + refused signed-in probes (counted as `invalid`) |
| `clean`, `leak`, `denied`, `invalid`, `gone` | outcome counts |
| `N` | clean + leak |
| bound | `rlsproof.probes.bound` (exact `1 - 0.05^(1/N)` at 0 leaks, Wilson otherwise) |
| state | `probed`, `n/a` (identity has no form on this transport), or `not present` |

A cell with `sent` 0 says so (audit row 45). The report also lists the `Discovery` sections
"Discovered", "Ignored (not chunk-shaped)" and "Found, not probed", each with object names.

Leak bound: `--probes-per-path N` draws a random identity and a random forbidden target per path ×
transport until it has N valid probes, or stops after 3·N attempts. A cell short of N is listed and
the run exits 3.

Exit order stays as in `rlsproof/run.py` `exit_code`: unprobed entries and short cells add to
`invalid`, so a leak (exit 1) still wins over exit 3; a crash is exit 4.

## Running on the stack

- `prepare(work, dsn, sql)` moves from `baselines/run.py` into `leakyrag/stack.py` and both use it:
  `db reset`, the overlay, `db/01_verifier_owner.sql`, the form's SQL, the seed, the deleted document.
  `create_users` runs again after it, because a reset clears Auth users.
- Per stack start: fixed, then every form and twin whose `transports` include a stack transport,
  probed on `postgrest` and `supavisor-tx`. Then the scratch config's `pool_mode` is set to
  `session`, the stack restarts, and the same list runs on `supavisor-session`.
- The F04 and F05 checks stay as they are.

## Make and CI

| Target | Runs | CI |
|---|---|---|
| `make leakyrag-selftest` | every form and twin on `sql`, through discovery | each PR |
| `make leakyrag-stack` | fixed + stack forms and twins, both pool modes, + F04/F05 | main and nightly. PRs: fixed + smoke set F01, F02, F06, F07 (filter form), each with its twin (`STACK_SET=smoke`) |
| `make probe TARGET=fixed` | fixed on `sql`, `--probes-per-path` | PR 50, main 300 |
| `make bench` | selftest + `--probes-per-path` | main (300), PR (50) |

## Tests (written first)

1. `discover` on a scratch schema finds each flaw's function and view, puts a `setof bigint`
   helper in `ignored`, puts a function with a `uuid` argument in `unprobed`, puts a chunk-shaped
   function revoked from `anon` and `authenticated` in `not_exposed`, and finds a view built on a
   view over `document_sections`.
2. A run whose discovery has an `unprobed` entry exits 3.
3. Argument filling gives the target's tenant to `p_tenant_id`, `{"tenant_id": …}` to a `filter`
   jsonb, and K to `match_count` even though it has a default.
4. A fake transport that raises a non-privilege error makes the run exit 4.
5. PostgREST error mapping: a 403 with code `42501` → `Denied`; 404 and 500 → raise.
6. `test_manifest.py`: every `rpc:`/`view:`/`table:` path in the manifest is found by `discover` on its flaw's schema.
7. A cell with zero sent queries renders `0 sent`, not a clean result.
8. Stack (marked like the existing stack tests): A reads A's own canary on all three stack
   transports (the control that identities took effect).
9. Validity: a text-only function is judged with the full-text top-K, not the vector top-K.
10. After the `B_FORGED` block on PostgREST, B's `raw_user_meta_data` equals its value before.

## Exit (week 6 done when)

1. `make leakyrag-selftest`: every flaw on rpc, view, table and SQL paths is caught through its
   discovered path; every twin is clean.
2. `make leakyrag-stack`: the same on `postgrest`, `supavisor-tx` and `supavisor-session`, 0 invalid probes.
3. `make probe TARGET=fixed`: exit 0; every path × transport row shows `sent`, N and the bound.
4. `make lint test bench` green.
5. CLAUDE.md §5 and §12, `docs/audit/traceability.md` (rows listed at the top) and README numbers
   updated from the new `results/` folder.

## Open facts the plan must verify first

- The CLI's local pooler: does `supabase/config.jsonc` `db.pooler.pool_mode = "session"` take effect
  on restart, and which port and login does the pooler expose in each mode?
- PostgREST passes a `vector` argument as a JSON string `"[...]"` to `extensions.vector`: confirm on the stack.
- Auth `PUT /auth/v1/user` with `data` updates `raw_user_meta_data`, and the refreshed token carries
  the new `user_metadata`.
- `pgrst.db_schemas` is readable from the database on the CLI stack (or only in the PostgREST config).
