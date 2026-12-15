-- Can a migration put SET hnsw.iterative_scan on a function? Each \c opens a NEW session.
-- Run against a scratch database on the Supabase stack, where postgres is not a superuser:
--   docker exec -i supabase_db_rls-proof-rag psql -U postgres -d postgres -c 'create database zz_repro'
--   docker exec -i supabase_db_rls-proof-rag psql -U postgres -d zz_repro < docs/repro/04_iterative_scan_set.sql
--   docker exec -i supabase_db_rls-proof-rag psql -U postgres -d postgres -c 'drop database zz_repro'
-- Same script on plain Postgres (pgvector/pgvector:pg17), container rlsp-pg, same three commands.
-- It creates the role authenticated if missing (roles are cluster-wide).
\set ON_ERROR_STOP 0
create schema if not exists extensions;
create extension if not exists vector with schema extensions;
do $$ begin if not exists (select 1 from pg_roles where rolname='authenticated') then create role authenticated nologin; end if; end $$;
select now()::date as run_date, version(), (select extversion from pg_extension where extname = 'vector') as pgvector, (select rolsuper from pg_roles where rolname = current_user) as superuser;
\c
-- Block 1, pgvector not used yet in this session. Expected on pgvector 0.8.2:
-- ERROR: permission denied to set parameter "hnsw.iterative_scan"
load 'vector';
create function public.zz_before() returns text language sql
  set hnsw.iterative_scan = relaxed_order as $$ select current_setting('hnsw.iterative_scan') $$;
\c
-- Block 2, a vector value first. Expected: CREATE FUNCTION
select '[1,2,3]'::extensions.vector;
create function public.zz_after() returns text language sql
  set hnsw.iterative_scan = relaxed_order as $$ select current_setting('hnsw.iterative_scan') $$;
grant execute on function public.zz_after() to authenticated;
\c
-- Block 3, as authenticated. Expected: relaxed_order inside, the session value outside.
set role authenticated;
select public.zz_after() as inside, current_setting('hnsw.iterative_scan', true) as outside;
