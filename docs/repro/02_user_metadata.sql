-- F06: JWT form, SQL form, and SQL form through a definer helper. Leaves the transaction open on purpose: append splinter.sql and `; rollback;`
-- so lint 0015 is run against these policies (command in docs/repro.md).
begin;
insert into auth.users (id, email, raw_user_meta_data) values
  ('00000000-0000-4000-8000-000000000001', 'mallory@example.test', '{"tenant_id":"2"}');
create table public.f06_jwt (id int primary key, tenant_id text);
create table public.f06_sql (id int primary key, tenant_id text);
insert into public.f06_jwt values (1, '1'), (2, '2');
insert into public.f06_sql values (1, '1'), (2, '2');
alter table public.f06_jwt enable row level security;
alter table public.f06_sql enable row level security;
create policy f06_jwt_read on public.f06_jwt for select to authenticated
  using (tenant_id = (select auth.jwt() -> 'user_metadata' ->> 'tenant_id'));
create policy f06_sql_read on public.f06_sql for select to authenticated
  using (tenant_id = (select u.raw_user_meta_data ->> 'tenant_id' from auth.users u where u.id = (select auth.uid())));
create function public.f06_tenant() returns text language sql stable security definer set search_path = '' as
  $$ select raw_user_meta_data ->> 'tenant_id' from auth.users where id = (select auth.uid()) $$;
create table public.f06_helper (id int primary key, tenant_id text);
insert into public.f06_helper values (1, '1'), (2, '2');
alter table public.f06_helper enable row level security;
create policy f06_helper_read on public.f06_helper for select to authenticated
  using (tenant_id = (select public.f06_tenant()));
grant select on public.f06_jwt, public.f06_sql, public.f06_helper to authenticated;
grant execute on function public.f06_tenant() to authenticated;
select relrowsecurity as auth_users_has_rls from pg_class where oid = 'auth.users'::regclass;

-- Mallory belongs to tenant 1 and has set her own metadata to tenant 2.
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8000-000000000001","role":"authenticated","user_metadata":{"tenant_id":"2"}}', true);
set local role authenticated;
select 'jwt form' as form, array_agg(id) as rows_read from public.f06_jwt;
select 'definer helper form' as form, array_agg(id) as rows_read from public.f06_helper;
reset role;
savepoint before_sql_form;
set local role authenticated;
select 'sql form, no grant on auth.users' as form, array_agg(id) as rows_read from public.f06_sql;
rollback to before_sql_form;
grant select on auth.users to authenticated;
set local role authenticated;
select 'sql form, with grant on auth.users' as form, array_agg(id) as rows_read from public.f06_sql;
reset role;
