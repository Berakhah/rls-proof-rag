# Reproductions on the real Supabase stack

Every block below is pasted from a run on 2026-12-15. Nothing is retyped. Keys are not shown.

## Versions

| Item | Value |
|---|---|
| Supabase CLI | 3.6.0 |
| Postgres image | `public.ecr.aws/supabase/postgres:17.12.0.006` (`select version()`: PostgreSQL 17.12) |
| pgvector (`default_version`) | 0.8.2 |
| Auth image | `public.ecr.aws/supabase/gotrue:v2.199.0` |
| Splinter | commit `cc529aa9d3eeffd2e64576c7591e60b22abd205c`, sha256 `e652eb2be316eaf44ad523e8b0e6e76bb4952942be86692811064d0b72402b46` |
| Date | 2026-12-15 |

`auth.uid()` on this image (read after `db start` finished):

```
  select 
  coalesce(
    nullif(current_setting('request.jwt.claim.sub', true), ''),
    (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')
  )::uuid
```

## How to run

The stack is started with CLI 3.6.0, not the `supabase` on PATH:
`export SUPABASE="$HOME/AppData/Local/supabase-cli-3.6.0/supabase.exe"`.
For the real-token run, the stack was started with `start -x edge-runtime,logflare,vector,studio,imgproxy,realtime,storage-api,mailpit` (only Postgres, Auth, PostgREST, Kong and postgres-meta run), because the image pulls for the other services kept timing out. Auth is the same image either way.

```bash
P="docker exec -i supabase_db_rls-proof-rag psql -U postgres -X -q"
$P < docs/repro/01_rls_bypass.sql
# splinter.sql: download from the commit above, check the sha256, then
(cat docs/repro/02_user_metadata.sql splinter.sql; echo '; rollback;') | $P --csv
"$SUPABASE" start
"$SUPABASE" status -o env      # prints keys; do not paste them anywhere
uv run python docs/repro/03_f06_real_token.py http://127.0.0.1:54321/auth/v1 "<publishable or anon key>"
```

The SQL scripts run in a transaction that is rolled back. They are flawed on purpose and must not be applied anywhere else.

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

Result: `postgres` and `service_role` have `rolbypassrls` true; `anon` and `authenticated` do not. The `service_role` count in the next section confirms it reads every row.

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

Result: the table (1), the `SECURITY INVOKER` function (1) and the `security_invoker` view (1) respect the policy. The `SECURITY DEFINER` function (2) and the plain view (2) leak: both run as the table owner. `service_role` (2) and `postgres` (2) read everything, with `FORCE` on.

## auth.uid() and request.jwt.claims

Question: does `auth.uid()` read the `sub` set through `set_config('request.jwt.claims', ..., true)`?

```
     uid_from_request_jwt_claims      
--------------------------------------
 00000000-0000-4000-8000-000000000001
(1 row)

```

Result: yes, it returns the `sub` that was set. Direct DB code can therefore set claims with `set_config(..., true)` inside the transaction.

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

Result: they do. On CLI 3.6.0 with this image, new tables, sequences and functions created by `postgres` or `supabase_admin` in `public` are granted to `anon`, `authenticated` and `service_role`. The trial on the older 17.11 image did the same, so the expectation that CLI 3.6.0 would stop doing it did not hold. Every table in `public` needs RLS, or an explicit revoke.

## F06: user_metadata in the JWT

Question: can a user read tenant 2's row through a policy that reads `auth.jwt() -> 'user_metadata'`?

```
form,rows_read
jwt form,{2}
```

Splinter 0015 on the same transaction:

```
rls_references_user_metadata,RLS references user metadata,ERROR,EXTERNAL,{SECURITY},Detects when Supabase Auth user_metadata is referenced insecurely in a row level security (RLS) policy.,Table \`public.f06_jwt\` has a row level security policy \`f06_jwt_read\` that references Supabase Auth \`user_metadata\`. \`user_metadata\` is editable by end users and should never be used in a security context.,https://supabase.com/docs/guides/database/database-linter?lint=0015_rls_references_user_metadata,"{""name"": ""f06_jwt"", ""type"": ""table"", ""schema"": ""public""}",rls_references_user_metadata_public_f06_jwt_f06_jwt_read
```

Result: the user reads row 2, which belongs to tenant 2. Splinter 0015 (`rls_references_user_metadata`) flags this policy, and only this one (1 match across the three tables).

## F06: user_metadata through SQL

Question: does a policy that reads `auth.users.raw_user_meta_data` leak the same way?

```
auth_users_has_rls
t
form,rows_read
form,rows_read
ERROR:  permission denied for table users
form,rows_read
"sql form, with grant on auth.users",
```

Result: without a grant on `auth.users` the query fails with `permission denied for table users`. With the grant, the policy returns no rows (empty result), because `auth.users` has RLS on (`auth_users_has_rls` is `t`) and the user cannot see the row. The direct SQL form is not a leak on this stack.

## F06: user_metadata in a definer helper

Question: does the same read leak when it goes through a `SECURITY DEFINER` helper?

```
definer helper form,{2}
```

Splinter on the helper:

```
anon_security_definer_function_executable -> Function `public.f06_tenant()`
authenticated_security_definer_function_executable -> Function `public.f06_tenant()`
```

Result: the user reads row 2. Lint 0015 does not match it (only `f06_jwt_read` matched above). The definer-function lints (`anon_security_definer_function_executable`, `authenticated_security_definer_function_executable`) do match `public.f06_tenant()`. This is confirmed.

## F06 with a real token

Question: can a signed-in user change their own `user_metadata` and get a token carrying it? The script signs up a throwaway user with `tenant_id` 1, updates the metadata to 2, then refreshes the token. It prints only the `tenant_id` claim.

```
after signup:           1
old token after update: 1
token after refresh:    2
```

Result: the old token keeps `1`; the refreshed token carries `2`. A user can set their own tenant claim through the Auth API, so `user_metadata` must never decide access.

## pgvector 1.0.0 (C2)

The pgvector 1.0.0 changelog (2026-12-08) reads "Enabled iterative index scans by default for HNSW". Recall measured at "default" settings is therefore not comparable across 1.0.0. This stack runs pgvector 0.8.2, where iterative scans are off by default.
