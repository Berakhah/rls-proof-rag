-- Minimal stand-in for the parts of Supabase that RLS policies depend on.
-- Same names and semantics as Supabase: roles anon / authenticated / service_role,
-- auth.uid() and auth.jwt() read the per-request JWT claims from the
-- `request.jwt.claims` setting, exactly as PostgREST sets them.
-- On a real Supabase project this file is NOT applied: the platform provides it.

do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon nologin noinherit; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated nologin noinherit; end if;
  if not exists (select 1 from pg_roles where rolname = 'service_role') then create role service_role nologin noinherit bypassrls; end if;
  -- Owns the app tables. Not a superuser, so FORCE ROW LEVEL SECURITY applies to it.
  if not exists (select 1 from pg_roles where rolname = 'rag_owner') then create role rag_owner nologin; end if;
end $$;

create schema if not exists auth;
grant usage on schema auth to anon, authenticated, service_role, rag_owner;

create table if not exists auth.users (
  id uuid primary key,
  email text unique,
  raw_user_meta_data jsonb not null default '{}'::jsonb   -- user-editable in Supabase
);

create or replace function auth.jwt() returns jsonb
language sql stable as $$
  select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb
$$;

create or replace function auth.uid() returns uuid
language sql stable as $$
  select nullif(auth.jwt() ->> 'sub', '')::uuid
$$;

grant execute on function auth.jwt(), auth.uid() to anon, authenticated, service_role, rag_owner;

create extension if not exists vector;
