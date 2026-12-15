-- Which paths skip RLS on the real stack. Flawed on purpose; everything is rolled back.
begin;
select version();
select rolname, rolsuper, rolbypassrls from pg_roles
  where rolname in ('postgres', 'anon', 'authenticated', 'service_role') order by 1;
select pg_get_userbyid(defaclrole) as creator, defaclobjtype, defaclacl
  from pg_default_acl where defaclnamespace = 'public'::regnamespace order by 1, 2;

create table public.repro (id int primary key, owner uuid);
alter table public.repro enable row level security;
alter table public.repro force row level security;
create policy repro_own on public.repro for select to authenticated using (owner = (select auth.uid()));
insert into public.repro values (1, '00000000-0000-4000-8000-000000000001'), (2, '00000000-0000-4000-8000-000000000002');
create function public.repro_definer() returns setof public.repro language sql security definer
  set search_path = public as 'select * from repro';
create function public.repro_invoker() returns setof public.repro language sql security invoker
  set search_path = public as 'select * from repro';
create view public.repro_view as select * from public.repro;
create view public.repro_view_invoker with (security_invoker = true) as select * from public.repro;
grant select on public.repro, public.repro_view, public.repro_view_invoker to authenticated, service_role;
grant execute on function public.repro_definer(), public.repro_invoker() to authenticated;

-- User 1 owns one row, so every count above 1 is a leak.
select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8000-000000000001","role":"authenticated"}', true);
set local role authenticated;
select auth.uid() as uid_from_request_jwt_claims;
select (select count(*) from public.repro)              as table_rows,
       (select count(*) from public.repro_definer())    as definer_rows,
       (select count(*) from public.repro_invoker())    as invoker_rows,
       (select count(*) from public.repro_view)         as plain_view_rows,
       (select count(*) from public.repro_view_invoker) as invoker_view_rows;
reset role;
set local role service_role;
select count(*) as service_role_rows from public.repro;
reset role;
select count(*) as postgres_rows from public.repro;
rollback;
