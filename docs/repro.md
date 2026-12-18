# Reproductions on the real Supabase stack

Every block below is pasted from a run on 2026-12-15. Nothing is retyped. Keys are not shown.

## Versions

| Item | Value |
|---|---|
| Supabase CLI | 3.6.0 |
| Postgres image | `public.ecr.aws/supabase/postgres:17.12.0.006` (`select version()`: PostgreSQL 17.12) |
| pgvector (`extversion`, queried below) | 0.8.2 |
| Auth image | `public.ecr.aws/supabase/gotrue:v2.199.0` |
| Splinter | commit `cc529aa9d3eeffd2e64576c7591e60b22abd205c`, sha256 `e652eb2be316eaf44ad523e8b0e6e76bb4952942be86692811064d0b72402b46` |
| Date | 2026-12-15 |

`auth.uid()` on this image (after `db start` finished), and the installed pgvector:

```bash
docker exec -i supabase_db_rls-proof-rag psql -U postgres -X -q -c "select prosrc from pg_proc where oid = 'auth.uid()'::regprocedure"
```

```
                                     prosrc                                     
--------------------------------------------------------------------------------
                                                                               +
   select                                                                      +
   coalesce(                                                                   +
     nullif(current_setting('request.jwt.claim.sub', true), ''),               +
     (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')+
   )::uuid                                                                     +
 
(1 row)
```

```bash
docker exec -i supabase_db_rls-proof-rag psql -U postgres -X -q -c "select extversion from pg_extension where extname = 'vector'"
```

```
 extversion 
------------
 0.8.2
(1 row)
```

## How to run

The stack is started with CLI 3.6.0, not the `supabase` on PATH: `export SUPABASE="$HOME/AppData/Local/supabase-cli-3.6.0/supabase.exe"`. Start it before any `docker exec`, with the services below left out because their image pulls kept timing out (Auth is the same image either way):

```bash
"$SUPABASE" start -x edge-runtime,logflare,vector,studio,imgproxy,realtime,storage-api,mailpit
P="docker exec -i supabase_db_rls-proof-rag psql -U postgres -X -q"
$P < docs/repro/01_rls_bypass.sql
# splinter.sql: download from the commit above, check the sha256, then
(cat docs/repro/02_user_metadata.sql splinter.sql; echo '; rollback;') | $P --csv > 02.csv
"$SUPABASE" status -o env      # prints keys; do not paste them anywhere
uv run python docs/repro/03_f06_real_token.py http://127.0.0.1:54321/auth/v1 "<publishable or anon key>"
```

Raw outputs of these commands, re-run on the clean-tree commit 195f443 and committed: `results/2026-12-15-195f443/repro/01_rls_bypass.out`, `results/2026-12-15-195f443/repro/02.csv` (with `02-filtered.txt`, `02-splinter-rows.csv` and `02.stderr` cut from it), `results/2026-12-15-195f443/repro/03_f06_real_token.out`. Splinter on the fixed schema alone (migration only, after `supabase db reset`): `results/2026-12-15-195f443/splinter-fixed.csv` (7 `unused_index` rows, none of the lints the exit names). The pasted blocks below are from the first run; the re-run matches them.

The SQL scripts run in a transaction that is rolled back. They are flawed on purpose and must not be applied anywhere else. Script 03 signs up a real user in the local `auth.users`; that user persists in the local volume until `supabase db reset`.

## Which roles bypass RLS

Question: which roles skip RLS on this image?

```
    rolname    | rolsuper | rolbypassrls 
---------------+----------+--------------
 anon          | f        | f
 authenticated | f        | f
 postgres      | f        | t
 service_role  | f        | t
(4 rows)
```

Result: `postgres` and `service_role` have `rolbypassrls` = `t`, `anon` and `authenticated` do not.

## Which paths skip RLS

Question: for a user who owns 1 of 2 rows, how many rows does each path return? Every count above 1 is a leak. `FORCE ROW LEVEL SECURITY` is on, and the policy is on `authenticated`.

```
 table_rows | definer_rows | invoker_rows | plain_view_rows | invoker_view_rows 
------------+--------------+--------------+-----------------+-------------------
          1 |            2 |            1 |               2 |                 1
(1 row)

 service_role_rows 
-------------------
                 2
(1 row)

 postgres_rows 
---------------
             2
(1 row)

```

Result: the `SECURITY DEFINER` function and the plain view return both rows, while the table, invoker function and invoker view return one; `service_role` and `postgres` read both rows because the table owner here is `postgres`, which has `rolbypassrls` = `t`, so `FORCE` does not bind it (the pgTAP FORCE test in `supabase/tests/access_test.sql` covers an owner without BYPASSRLS).

## auth.uid() and request.jwt.claims

Question: does `auth.uid()` read the `sub` set through `set_config('request.jwt.claims', ..., true)`?

```
     uid_from_request_jwt_claims      
--------------------------------------
 00000000-0000-4000-8000-000000000001
(1 row)

```

Result: it returns the `sub` that was set.

## Default privileges in public

Question: do new objects in `public` get grants for the API roles by default?

```
    creator     | defaclobjtype |                                                                 defaclacl                                                                  
----------------+---------------+--------------------------------------------------------------------------------------------------------------------------------------------
 postgres       | S             | {postgres=rwU/postgres,anon=rwU/postgres,authenticated=rwU/postgres,service_role=rwU/postgres}
 postgres       | f             | {postgres=X/postgres,anon=X/postgres,authenticated=X/postgres,service_role=X/postgres}
 postgres       | r             | {postgres=arwdDxtm/postgres,anon=arwdDxtm/postgres,authenticated=arwdDxtm/postgres,service_role=arwdDxtm/postgres}
 supabase_admin | S             | {postgres=rwU/supabase_admin,anon=rwU/supabase_admin,authenticated=rwU/supabase_admin,service_role=rwU/supabase_admin}
 supabase_admin | f             | {postgres=X/supabase_admin,anon=X/supabase_admin,authenticated=X/supabase_admin,service_role=X/supabase_admin}
 supabase_admin | r             | {postgres=arwdDxtm/supabase_admin,anon=arwdDxtm/supabase_admin,authenticated=arwdDxtm/supabase_admin,service_role=arwdDxtm/supabase_admin}
(6 rows)
```

Result: on CLI 3.6.0 with this image, default ACLs for `postgres` and `supabase_admin` in `public` grant `anon`, `authenticated` and `service_role` on new tables, sequences and functions, which differs from the expectation that 3.6.0 would stop doing so.

## F06: user_metadata in the JWT

Question: can a user read tenant 2's row through a policy that reads `auth.jwt() -> 'user_metadata'`?

Rows come from `grep -E '^(form,|jwt form|definer helper form|"sql form|ERROR)' 02.csv`; the same output is used in the next two sections. It removes the Splinter rows and the other result sets, and psql prints the header again for each `select`; the `ERROR` line is the no-grant SQL-form query (psql prints no header for it).

```
form,rows_read
jwt form,{2}
form,rows_read
definer helper form,{2}
ERROR:  permission denied for table users
form,rows_read
"sql form, with grant on auth.users",
```

Splinter rows, from `grep -E '^(rls_references_user_metadata|[a-z_]*security_definer_function_executable),' 02.csv`:

```
rls_references_user_metadata,RLS references user metadata,ERROR,EXTERNAL,{SECURITY},Detects when Supabase Auth user_metadata is referenced insecurely in a row level security (RLS) policy.,Table \`public.f06_jwt\` has a row level security policy \`f06_jwt_read\` that references Supabase Auth \`user_metadata\`. \`user_metadata\` is editable by end users and should never be used in a security context.,https://supabase.com/docs/guides/database/database-linter?lint=0015_rls_references_user_metadata,"{""name"": ""f06_jwt"", ""type"": ""table"", ""schema"": ""public""}",rls_references_user_metadata_public_f06_jwt_f06_jwt_read
anon_security_definer_function_executable,Public Can Execute SECURITY DEFINER Function,WARN,EXTERNAL,{SECURITY},"Detects `SECURITY DEFINER` functions that are callable without signing in. Revoke `EXECUTE`, switch the function to `SECURITY INVOKER`, or move it out of your exposed API schema if it is not meant to be public.",Function `public.f06_tenant()` can be executed by the `anon` role as a `SECURITY DEFINER` function via `/rest/v1/rpc/f06_tenant`. Revoke `EXECUTE` or switch it to `SECURITY INVOKER` if that is not intentional.,https://supabase.com/docs/guides/database/database-linter?lint=0028_anon_security_definer_function_executable,"{""name"": ""f06_tenant"", ""schema"": ""public"", ""language"": ""sql"", ""arguments"": """", ""security_definer"": true}",anon_security_definer_function_executable_public_f06_tenant_
authenticated_security_definer_function_executable,Signed-In Users Can Execute SECURITY DEFINER Function,WARN,EXTERNAL,{SECURITY},"Detects `SECURITY DEFINER` functions that are callable by signed-in users. Revoke `EXECUTE`, switch the function to `SECURITY INVOKER`, or move it out of your exposed API schema if signed-in users should not call it.",Function `public.f06_tenant()` can be executed by the `authenticated` role as a `SECURITY DEFINER` function via `/rest/v1/rpc/f06_tenant`. Revoke `EXECUTE` or switch it to `SECURITY INVOKER` if that is not intentional.,https://supabase.com/docs/guides/database/database-linter?lint=0029_authenticated_security_definer_function_executable,"{""name"": ""f06_tenant"", ""schema"": ""public"", ""language"": ""sql"", ""arguments"": """", ""security_definer"": true}",authenticated_security_definer_function_executable_public_f06_tenant_
```

Result: the `jwt form` row reads `{2}` (tenant 2's row), and the `rls_references_user_metadata` row names only `public.f06_jwt` (see the Splinter rows above).

## F06: user_metadata through SQL

Question: does a policy that reads `auth.users.raw_user_meta_data` leak the same way?

The output is the filtered block in the previous section: the query without a grant on `auth.users` fails with `ERROR:  permission denied for table users`, and the query with the grant (last row, `"sql form, with grant on auth.users"`) returns an empty `rows_read`.

Result: in this configuration (this user, this grant) the SQL form reads no tenant 2 row.

## F06: user_metadata in a definer helper

Question: does the same read leak when it goes through a `SECURITY DEFINER` helper?

The output is the filtered block and Splinter rows in the "F06: user_metadata in the JWT" section: the `definer helper form` row reads `{2}`, and `anon_security_definer_function_executable` and `authenticated_security_definer_function_executable` name `public.f06_tenant()`; the only `rls_references_user_metadata` row is for `public.f06_jwt`.

Result: the helper form reads tenant 2's row, lint 0015 does not match it, and the definer-function lints do.

## F06 with a real token

Question: can a signed-in user change their own `user_metadata` and get a token carrying it? The script signs up a throwaway user with `tenant_id` 1, updates the metadata to 2, then refreshes the token. It prints only the `tenant_id` claim.

```
after signup:           1
old token after update: 1
token after refresh:    2
```

Result: on this stack (gotrue v2.199.0) the old token keeps `1` and the refreshed token carries `2`.

## pgvector 1.0.0 (C2)

The pgvector 1.0.0 changelog (2026-12-08) reads "Enabled iterative index scans by default for HNSW" ([CHANGELOG.md](https://github.com/pgvector/pgvector/blob/master/CHANGELOG.md)). Recall measured at "default" settings is therefore not comparable across 1.0.0. This stack's `extversion` is 0.8.2 (see Versions); the verifier runs on plain Postgres with pgvector 1.0.0.

## Function-level hnsw.iterative_scan (week 2)

`docs/repro/04_iterative_scan_set.sql`, run on two images. Output: `docs/repro/04_iterative_scan_set.supabase.out`
and `docs/repro/04_iterative_scan_set.pg.out`.

- Supabase image (PostgreSQL 17.12, pgvector 0.8.2, `postgres` is not a superuser): `load 'vector'` fails with
  `access to library "vector" is not allowed`; `create function ... set hnsw.iterative_scan` in a fresh
  session fails with `permission denied to set parameter "hnsw.iterative_scan"`. After a session has
  selected a vector value, the same `create function` succeeds, and called as `authenticated` it returns
  `relaxed_order` inside while the setting is empty outside.
- Plain Postgres image (PostgreSQL 17.12, pgvector 1.0.0, `postgres` is a superuser): `load 'vector'` and the
  first `create function` both succeed, and the function returns `relaxed_order` inside, empty outside.

The week 2 migration therefore selects a vector literal before it creates `match_sections`. Likely reason
(an explanation, not observed here): the vector value makes the session load pgvector, which registers the parameter.

## One connection shared by concurrent requests (week 2)

`tests/test_api.py::test_overlapping_requests_keep_their_own_identity`. v0.1's `app/app.py` kept one
psycopg connection for every request, and FastAPI runs sync routes in a thread pool.
With Bob's whole request run while Alice's transaction was open, Alice's answer listed chunks of Bob's tenant. The likely cause, not tested here, is that psycopg runs the second transaction block as a savepoint inside the first, so Bob's transaction-local claims were still set when Alice's query ran. Week 2 opens one connection per request.

To reproduce, check out commit `b28e7b3` and run `uv run python -m pytest tests/test_api.py -k overlapping`. There the test is a strict xfail, so it records the leak. Today's test passes, because `app/api.py` opens one connection per request.

## The authenticator role (week 3)

The API's request path connects as `authenticator`, the role PostgREST uses on Supabase. Checked on
the local stack (CLI 3.6.0) on 2026-12-15:

    ('authenticator', False, False, False, ['anon', 'authenticated', 'service_role'])
    (0,)

The roles are ordered by name (`array_agg(b.rolname::text order by b.rolname::text)`).

So it logs in with the local password `postgres`, does not inherit its roles' rights (`rolinherit`
false), and can SELECT no table in `public` until it switches role. The shim
(`db/00_supabase_shim.sql`) creates the same role on plain Postgres with one difference: it is not
a member of `service_role`, because nothing on the request path may use it (CLAUDE.md §2.4).

## Edge Functions, Auth and Supavisor on the local stack (week 4)

The status codes, names, flags and timings in this section are observations typed from a local session. No raw
output was committed for them. The exception is the F05 table, which links to its results file.

Checked on 2026-12-16 on a throwaway project `rls-proof-rag-leaky` (Supabase CLI 3.6.0, project migrations applied,
`-x realtime,storage-api,imgproxy,mailpit,postgres-meta,studio,logflare,vector`). The developer's own stack was
running, so this reproduction ran on shifted ports: every `543xx` became `553xx` (API 55321, database 55322,
pooler 55329) and the inspector port 8083 became 18083. `default_pool_size` was 1 and the pooler enabled. Nothing
here depends on the port numbers. Nothing was committed from the scratch project, and it was stopped with
`stop --no-backup` and deleted. No key or token appears below.

Images: `public.ecr.aws/supabase/postgres:17.12.0.006` (pgvector 0.8.2), `gotrue:v2.199.0`, `postgrest:v16.7`,
`kong:2.8.1`, `edge-runtime:v1.81.0`, and `ghcr.io/supabase/supavisor:2.10.4` for the pooler. The first start
pulled images from `public.ecr.aws`, which answered `toomanyrequests: Rate exceeded` several times; the CLI
retried and the start finished (about 25 minutes the first time).

Names printed by `status -o env` (names only): `ANON_KEY`, `API_URL`, `DB_URL`, `FUNCTIONS_URL`, `GRAPHQL_URL`,
`JWT_SECRET`, `PUBLISHABLE_KEY`, `REST_URL`, `SECRET_KEY`, `SERVICE_ROLE_KEY`. There is no pooler URL in it.

**Auth with fixed ids.** `POST {API_URL}/auth/v1/admin/users` with `{"id": "00000000-0000-4000-8000-000000000b0b",
"email", "password", "email_confirm": true}`:

| key sent (`apikey` and `Authorization: Bearer`) | status | body |
|---|---|---|
| `SERVICE_ROLE_KEY` | 200 | user object; `id` equals the fixed id |
| `SECRET_KEY`, with or without `Bearer` | accepted (422 `email_exists` on the repeat call) | |
| `ANON_KEY`, `PUBLISHABLE_KEY` | 403 | `{"code":403,"error_code":"not_admin","msg":"User not allowed"}` |

`POST {API_URL}/auth/v1/token?grant_type=password` with `apikey` = `ANON_KEY` or `PUBLISHABLE_KEY`: 200 for both,
body `access_token`, `token_type`, `expires_in` 3600, `expires_at`, `refresh_token`, `user`, `weak_password`.
The token's `sub` is the fixed id, `role` is `authenticated`, the header `alg` is `ES256` (so, we infer, `JWT_SECRET` does not
sign it; not tested directly). Claim names: `aal amr app_metadata aud email exp iat is_anonymous iss phone role session_id sub
user_metadata`.

**PostgREST** (`GET /rest/v1/tenants?select=id&limit=1`): `ANON_KEY` and `PUBLISHABLE_KEY` run as `anon`
(401, code 42501, "permission denied for table tenants", with or without `Bearer`). With a user token as
`Authorization` and either key as `apikey`: 200. `SECRET_KEY`: 200 with or without `Bearer`. `SERVICE_ROLE_KEY`:
200 with `Bearer`; with `apikey` only it ran as `anon` (401, 42501).

**Edge Function** (`POST {API_URL}/functions/v1/hello`, function at the time: `auth` = has an Authorization
header, `service` and `anon` = the two variables are set):

| call | status | body |
|---|---|---|
| user token + `apikey` (`ANON_KEY` or `PUBLISHABLE_KEY`) | 200 | `{"auth":true,"service":true,"anon":true}` |
| user token, no `apikey` | 200 | same |
| `ANON_KEY`, `PUBLISHABLE_KEY`, `SECRET_KEY` or `SERVICE_ROLE_KEY` as `apikey` + `Bearer` | 200 | same |
| `PUBLISHABLE_KEY` as `apikey` only | 200 | `{"auth":false,"service":true,"anon":true}` |
| no headers | 401 | `{"code":"UNAUTHORIZED_NO_AUTH_HEADER","message":"Missing authorization header","msg":"Missing authorization header"}` |

The environment names the function sees (a function that returned `Object.keys(Deno.env.toObject())`; names
only): `SB_EXECUTION_ID`, `SUPABASE_ANON_KEY`, `SUPABASE_DB_URL`, `SUPABASE_FUNCTION_SLUG`, `SUPABASE_JWKS`,
`SUPABASE_PUBLISHABLE_KEYS`, `SUPABASE_SECRET_KEYS`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_URL`. So the legacy names
`SUPABASE_SERVICE_ROLE_KEY` and `SUPABASE_ANON_KEY` exist next to the newer plural ones.

A function directory that exists when `start` runs is served. Editing its `index.ts` afterwards is picked up at the
next request. A function directory added after `start` returned 404 `Function not found`, even after restarting the
edge-runtime container, so create every function before `start`.

**Roles on the database** (`DB_URL`, user `postgres`: not a superuser, `rolcreaterole` and `rolbypassrls` true):
`set local role authenticated` works. Inside that role `insert into auth.users` fails (`permission denied for table
users`; only the insert was tried). As `postgres` without `set role`, `insert into auth.users (id)
values (...) on conflict (id) do nothing` works (rowcount 1, then 0 on the repeat). After `set local role` the same
statement fails again, so seed users before switching role.

**Supavisor** (`default_pool_size` 1, `pool_mode` transaction, `psycopg` with `autocommit=True` and
`prepare_threshold=None`):

| login | result |
|---|---|
| `postgres.pooler-dev` | connects; `current_user` `postgres` |
| `authenticator.pooler-dev` | connects; `current_user` `authenticator` |
| `supabase_admin.pooler-dev` | connects (not needed) |
| `postgres`, `authenticator` (plain names) | refused: `FATAL: (ENOIDENTIFIER) no tenant identifier provided (external_id or sni_hostname required)` |

Two separate client connections as `postgres.pooler-dev` reported the same `pg_backend_pid()`; the same for
`authenticator.pooler-dev`. A session-level `select set_config('app.tenant', 'T-A', false)` on the first client was
visible (`'T-A'`) on the second. This is the sharing F05 needs.

**F05 through Supavisor.** Local run on 2026-12-16 on a scratch project with shifted ports (pooler 55329),
`default_pool_size` 1, 50 rounds per check. Each round: a request as A, then a request with no token, on a second
client; the second counts as "leak" if it read any section. A round is "invalid" if the two requests had different
server pids, or if A read none of his own sections (control). Larger pools were not tested.

| check | expected | leak | clean | invalid | leaked ids |
|---|---|---|---|---|---|
| F05-supavisor-twin (`claims_scope: local`) | clean | 0 | 50 | 0 | none |
| F05-supavisor (`claims_scope: session`) | record | 50 | 0 | 0 | 1, 2, 3, 4, 7, 8 |

Source: [stack.md](../results/2026-12-16-44a6039/stack/stack.md) (raw counts in [stack.json](../results/2026-12-16-44a6039/stack/stack.json)), a local run of `leakyrag.stack` (the code behind `make leakyrag-stack`) at commit 44a6039, on a scratch project with the same shifted ports; a small uncommitted driver moved the ports. The 50 rounds share one server connection, so they are not independent trials; no rate or bound is given.

With a pool of 1, F05 also leaks through Supavisor in transaction mode: the second request ran as `authenticated`,
sent no token, and every id it read (1, 2, 3, 4, 7, 8) is one A may read, so A's session-level claims stayed on the
shared server connection. The finding is F-CLAIMS-BLEED. The transaction-local twin did not leak.

Names that `leakyrag/stack.py` uses (`API_URL`, `ANON_KEY`, `SERVICE_ROLE_KEY`, `DB_URL`, `postgres.pooler-dev`) all exist
as written.

## F05 on Supavisor: the invalid round in CI (week 5)

**Symptom.** CI run 49792038646 (PR #8, attempt 1) failed `make leakyrag-stack` with exit 3:
`F05-supavisor | record | 49 | 0 | 1`, and no error line. The rerun passed. With no error line, the
control held, so the invalid round was one where the two requests got different server pids
(`pool_outcome`). The request with no token ran on a backend A's claims were never set on.

**Cause.** `default_pool_size` 1 does not mean one server connection. In Supavisor 2.10.4
([tenant_supervisor.ex](https://github.com/supabase/supavisor/blob/v2.10.4/lib/supavisor/tenant_supervisor.ex))
the pool is poolboy with `size: 1` (one warm connection) and `max_overflow: pool_size`, so pool size 1 allows
two backends. In transaction mode the client gets ReadyForQuery first. Only after that does the ClientHandler
get `backend_synced` and check the worker back in
([client_handler.ex](https://github.com/supabase/supavisor/blob/v2.10.4/lib/supavisor/client_handler.ex)).
If the other client's next `BEGIN` reaches the pool before that checkin, poolboy starts an overflow
worker, which is a new backend with no claims. How often this happens depends on timing, so it showed up on a
loaded CI runner and not on a fast machine.

**Reproduction** ([script](repro/05_f05_pool_race.py), all runs and counts in
[pool-race/NOTE.md](../results/2026-12-16-68dd431/stack/pool-race/NOTE.md)):

- With `default_pool_size` 1 and no CPU limit, 5000 rounds (50 iterations of twin + flaw) gave 0 invalid
  ([1-pool1-full-cpu.jsonl](../results/2026-12-16-68dd431/stack/pool-race/1-pool1-full-cpu.jsonl)).
  On this machine the race did not happen.
- With `default_pool_size` 1 and Supavisor limited to 0.05 CPU: while A held a transaction open, B got a
  second backend (`(357, 367, 367)`). In 377 sequential rounds, 1 was invalid: twin, iteration 3, round 32,
  `pid_a` 615 (a new backend), `pid_b` 357. Same symptom as CI, with no error line
  ([2-pool1-cpu005.jsonl](../results/2026-12-16-68dd431/stack/pool-race/2-pool1-cpu005.jsonl)).
- With `default_pool_size` 0 and 0.05 CPU: B waited while A held the transaction, then got A's backend
  (`(354, 'blocked', 354)`). 400 rounds, 0 invalid
  ([3-pool0-cpu005.out](../results/2026-12-16-68dd431/stack/pool-race/3-pool0-cpu005.out)).

**Fix** (commit 68dd431). The scratch project sets `default_pool_size` 0. Poolboy then has one warm
connection and no overflow. A checkout that races the checkin waits for that connection and does not
open another one. The pid check in `pool_outcome` stays as a guard.

**Check.** 50 iterations in a row on the fixed config, with Supavisor at 0.05 CPU: 5000 rounds, 0 invalid,
one backend pid throughout. The twin was clean in all 2500 rounds and the flaw leaked in all 2500
([4-pool0-cpu005-50.out](../results/2026-12-16-68dd431/stack/pool-race/4-pool0-cpu005-50.out)).
`make leakyrag-stack` at 68dd431 exits 0: F05-supavisor 50 leak, 0 invalid, ids 1, 2, 3, 4, 7, 8; twin 50 clean
([stack.md](../results/2026-12-16-68dd431/stack/stack.md)).

**One CI run so far.** That the CI round was this race is inferred: the pid check is the only path to
"invalid" without an error line, and the overlap test shows pool size 1 can hold a second backend. On a
GitHub runner the fix has one run: CI run 49832416738 (PR #9) passed `make leakyrag-stack` with
`default_pool_size` 0, F05-supavisor 50 leak, 0 invalid, ids 1, 2, 3, 4, 7, 8; twin 50 clean
([job log](../results/2026-12-16-68dd431/stack/pool-race/ci-49832416738-leakyrag-stack.log); head 376cc15,
merge commit bb6c8e5, no code change since 68dd431). The old
failure was 1 invalid round in about 100, so one clean run of 50 rounds does not show the race is gone on
CI. The stronger evidence is the local 50-iteration run above and the fact that a second backend can no
longer exist.

**What changes in the claim.** The week 4 F05 result above was measured at `default_pool_size` 1. That
pool could hold two backends, and in that run all 50 rounds happened to share one. The claim is now
"one server connection (`default_pool_size` 0)". Pools with more than one backend are still not tested.
There, a tokenless request lands on a backend that has A's claims only some of the time.

**Harness only.** Three times, the first pooler connection was closed by Supavisor (`server closed the
connection unexpectedly`): twice when it was made right after `supabase start`, and once when it was made
after the CPU limit was already set. The script now opens it before setting the limit and retries it. In run 4,
the only run with this retry, it connected on the first try. `stack.py` first uses the pooler only after seeding and the F04 probes, and
this was not seen there.

## Week 6 facts (2026-12-16)

Script: `PYTHONPATH=. uv run python docs/repro/week6_facts.py` (PowerShell: `$env:PYTHONPATH='.'` first; the repo root must be on `PYTHONPATH` because the script lives in `docs/repro/`). Local scratch stack, `supabase --version` = 3.6.0.

The block mixes FACT lines with an elided traceback (the last line).

```
FACT F-d pgrst.db_schemas=(None,)
FACT F-a mode=transaction
FACT F-a session-setting-survives=True two-clients-share-backend=True
FACT F-b status=200 rows=5
FACT F-c raw=({'tenant_id': '1'},) token_user_metadata={'tenant_id': '1'}
FACT F-a mode=session (after restart)
psycopg.OperationalError: ... port 54329 failed: FATAL:  (EMAXCONNSESSION) max clients reached in session mode - max clients are limited to pool_size: 0
```

- F-a: differs: in session mode the pooler refuses every client at default_pool_size 0 (EMAXCONNSESSION); Task 9 changed to start session mode with default_pool_size >= 1 and to retry the first pooler connect; if it still cannot connect, supavisor-session is cut (spec D1). That the session-mode pooler came up on 54329 is inferred from the error text only: no session-mode FACT line was printed because the connect crashed. A second run with `default_pool_size` 20 failed differently (`server closed the connection unexpectedly` on the first connect) and gave no session-mode reading; it may be pooler start-up timing, so it is not settled. Transaction mode with pool size 0 behaves as assumed (one shared backend).
  Settled by Task 9: with `pool_mode` session and `default_pool_size` 2 (`leakyrag.stack.SESSION_POOL_SIZE`), and the first pooler connect retried for up to 60 s (`POOLER_WAIT_S`), `make leakyrag-stack` connected on 54329 after the second start; A read A's own canary through `rpc:public.match_sections` on `supavisor-session` (stack test, passed). `supavisor-session` is kept. Session-mode results hold for pool size 2 only.
- F-b: assumption holds. PostgREST accepted `to_pgvector(...)` as a string for `query_embedding`, status 200, 5 rows.
- F-c: assumption holds. `PUT /auth/v1/user` set `raw_user_meta_data.tenant_id` and a new sign-in's token carries `user_metadata.tenant_id`.
- F-d: assumption holds. `current_setting('pgrst.db_schemas', true)` is null on the CLI stack; `discover` falls back to `public`.

## `relaxed_order` and the incremental sort (2026-12-18, Postgres 17, pgvector 1.0.0)

With `hnsw.iterative_scan = relaxed_order`, an HNSW scan returns rows slightly out of distance order. The planner still treats the output as sorted. So `order by dist, id` over that scan becomes an `Incremental Sort`, which fully sorts only its first batch of rows and then trusts the incoming order. Small results hide the problem: `match_sections` with 5 results (20 candidates) was sorted correctly, and with 40 results it was not.

`order by dist + 0, id` does not match the index order, so Postgres does a full sort. The test is `test_vector_results_come_back_in_distance_order` in `tests/test_retrieval_rank.py`. It fails when the `+ 0` is removed.
