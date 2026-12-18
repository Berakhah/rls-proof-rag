-- Access rules of the fixed schema. Run with `supabase test db`.
-- The runner connects as postgres, which has BYPASSRLS, so every check switches role first.
begin;
create extension if not exists pgtap with schema extensions;
select plan(44);

-- Call only after `reset role`.
create function pg_temp.act_as(p_role text, p_user uuid default null) returns void language sql as $$
  select set_config('request.jwt.claims',
                    case when p_user is null then '' else json_build_object('sub', p_user, 'role', p_role)::text end, true),
         set_config('role', p_role, true)
$$;

-- alice, amir, rita: tenant 1. bob: tenant 2, in a group whose name also exists in tenant 1.
insert into auth.users (id, email) values
  ('00000000-0000-4000-8000-00000000a11c', 'alice@example.test'),
  ('00000000-0000-4000-8000-0000000a2a2a', 'amir@example.test'),
  ('00000000-0000-4000-8000-0000000041fa', 'rita@example.test'),
  ('00000000-0000-4000-8000-000000000b0b', 'bob@example.test');
insert into tenants values (1, 'clinic'), (2, 'logistics');
insert into memberships (user_id, tenant_id, group_ids) values
  ('00000000-0000-4000-8000-00000000a11c', 1, '{everyone,clinical}'),
  ('00000000-0000-4000-8000-0000000a2a2a', 1, '{everyone,billing}'),
  ('00000000-0000-4000-8000-0000000041fa', 1, '{everyone,clinical}'),
  ('00000000-0000-4000-8000-000000000b0b', 2, '{everyone,clinical}');
insert into documents (id, tenant_id, owner_id, title, acl_groups) values
  (1, 1, '00000000-0000-4000-8000-00000000a11c', 'tenant-wide',               '{everyone}'),
  (2, 1, '00000000-0000-4000-8000-0000000a2a2a', 'clinical, owner not in it', '{clinical}'),
  (3, 1, '00000000-0000-4000-8000-00000000a11c', 'private to alice',          '{}'),
  (4, 1, '00000000-0000-4000-8000-0000000041fa', 'tenant-wide, by rita',      '{everyone}'),
  (5, 1, '00000000-0000-4000-8000-0000000041fa', 'private to rita',           '{}'),
  (6, 2, '00000000-0000-4000-8000-000000000b0b', 'other tenant, same group',  '{clinical}'),
  (7, 1, '00000000-0000-4000-8000-0000000a2a2a', 'billing, alice not in it',  '{billing}');
insert into document_sections (id, document_id, tenant_id, content, embedding)
  select id * 10, id, tenant_id, 'canary text', array_fill(0.1::real, array[384])::extensions.vector from documents;
-- Revoke rita the way the app does.
delete from memberships where user_id = '00000000-0000-4000-8000-0000000041fa';

-- 1. Each policy allows and denies as the access rule says.
select pg_temp.act_as('authenticated', '00000000-0000-4000-8000-00000000a11c');
select results_eq('select id from documents order by id', array[1,2,3,4]::bigint[], 'alice: own, tenant-wide and clinical documents');
select results_eq('select id from document_sections order by id', array[10,20,30,40]::bigint[], 'alice: chunks of those documents only');
select results_eq('select id from section_catalog order by id', array[10,20,30,40]::bigint[], 'alice: the view follows her RLS');
select results_eq($$select id from match_sections(array_fill(0.1::real, array[384])::extensions.vector, 'canary', 50) order by id$$,
                  array[10,20,30,40]::bigint[], 'alice: match_sections follows her RLS');
select is_empty($$select id from match_sections_for_tenant(2, array_fill(0.1::real, array[384])::extensions.vector, 'canary', 50)$$,
                'alice: asking for tenant 2 widens nothing');
select results_eq($$select id from match_sections_for_tenant(1, array_fill(0.1::real, array[384])::extensions.vector, 'canary', 50) order by id$$,
                  array[10,20,30,40]::bigint[], 'alice: asking for her own tenant returns her chunks');
select results_eq('select id from tenants', array[1]::bigint[], 'alice: her tenant only');
select results_eq('select user_id from memberships', array['00000000-0000-4000-8000-00000000a11c']::uuid[], 'alice: her membership only');
reset role;

select pg_temp.act_as('authenticated', '00000000-0000-4000-8000-0000000a2a2a');
select results_eq('select id from documents order by id', array[1,2,4,7]::bigint[], 'amir: reads document 2 as owner, outside its group');
select results_eq('select id from document_sections order by id', array[10,20,40,70]::bigint[], 'amir: same for chunks');
reset role;

select pg_temp.act_as('authenticated', '00000000-0000-4000-8000-000000000b0b');
select results_eq('select id from documents', array[6]::bigint[], 'bob: a group name shared with tenant 1 gives nothing there');
select results_eq('select id from document_sections', array[60]::bigint[], 'bob: same for chunks');
reset role;

-- 2. A removed member reads nothing, including documents they own.
select pg_temp.act_as('authenticated', '00000000-0000-4000-8000-0000000041fa');
select is_empty('select id from documents', 'rita: no documents, not even her own');
select is_empty('select id from document_sections', 'rita: no chunks');
select is_empty('select id from tenants', 'rita: no tenant');
reset role;

-- 3. anon is refused on every path.
select pg_temp.act_as('anon');
select throws_ok('select * from tenants',           '42501', null, 'anon: tenants refused');
select throws_ok('select * from memberships',       '42501', null, 'anon: memberships refused');
select throws_ok('select * from documents',         '42501', null, 'anon: documents refused');
select throws_ok('select * from document_sections', '42501', null, 'anon: document_sections refused');
select throws_ok('select * from section_catalog',   '42501', null, 'anon: view refused');
select throws_ok($$select * from match_sections(array_fill(0.1::real, array[384])::extensions.vector, 'x')$$,
                 '42501', null, 'anon: match_sections refused');
select throws_ok($$select * from match_sections_for_tenant(1, array_fill(0.1::real, array[384])::extensions.vector, 'x')$$,
                 '42501', null, 'anon: match_sections_for_tenant refused');
select throws_ok($$select * from match_sections_vector(array_fill(0.1::real, array[384])::extensions.vector)$$,
                 '42501', null, 'anon: match_sections_vector refused');
reset role;

-- 4. No write grant. RLS alone would also block an insert, and would not block TRUNCATE, so read the grants.
select is_empty($$
  select r, c.relname, p from unnest(array['anon','authenticated']) r, pg_class c,
    unnest(array['INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER']) p
  where c.relnamespace = 'public'::regnamespace and c.relkind in ('r','v','m','p')
    and (has_table_privilege(r, c.oid, p)
         or (p in ('INSERT','UPDATE','REFERENCES') and has_any_column_privilege(r, c.oid, p)))$$,
  'anon and authenticated hold no write privilege on any public relation, column grants included');
select is_empty($$select relname from pg_class
  where relnamespace = 'public'::regnamespace and relkind = 'r' and not (relrowsecurity and relforcerowsecurity)$$,
  'every public table has RLS enabled and forced');
select pg_temp.act_as('authenticated', '00000000-0000-4000-8000-00000000a11c');
select throws_ok($$insert into tenants values (9, 'x')$$, '42501', null, 'authenticated: insert into tenants refused');
select throws_ok($$insert into memberships values ('00000000-0000-4000-8000-00000000a11c', 2, '{everyone}')$$,
                 '42501', null, 'authenticated: cannot add own membership');
select throws_ok($$insert into documents (id, tenant_id, title) values (9, 1, 'x')$$,
                 '42501', null, 'authenticated: insert into documents refused');
select throws_ok($$insert into document_sections (id, document_id, tenant_id, content, embedding)
  values (99, 1, 1, 'x', array_fill(0.1::real, array[384])::extensions.vector)$$,
                 '42501', null, 'authenticated: insert into document_sections refused');
reset role;

-- 5 and 6. Tenant match holds even for service_role, which bypasses RLS.
select pg_temp.act_as('service_role');
select throws_ok($$insert into document_sections (id, document_id, tenant_id, content, embedding)
  values (99, 6, 1, 'x', array_fill(0.1::real, array[384])::extensions.vector)$$,
                 '23503', null, 'a chunk cannot name another tenant''s document');
select throws_ok('update documents set tenant_id = 2 where id = 1', '23503', null, 'a document with chunks cannot change tenant');
select throws_ok($$select * from match_sections(array_fill(0.1::real, array[384])::extensions.vector, 'x')$$,
                 '42501', null, 'service_role: match_sections refused');
select throws_ok($$select * from match_sections_for_tenant(1, array_fill(0.1::real, array[384])::extensions.vector, 'x')$$,
                 '42501', null, 'service_role: match_sections_for_tenant refused');
select throws_ok($$select * from match_sections_vector(array_fill(0.1::real, array[384])::extensions.vector)$$,
                 '42501', null, 'service_role: match_sections_vector refused');
reset role;

-- 9. Week 2 migration.
select ok((select 'hnsw.iterative_scan=relaxed_order' = any(proconfig) from pg_proc
           where oid = 'public.match_sections(extensions.vector, text, int)'::regprocedure),
          'match_sections runs with relaxed_order iterative scans');
select ok((select 'hnsw.iterative_scan=relaxed_order' = any(proconfig) from pg_proc
           where oid = 'public.match_sections_vector(extensions.vector, int)'::regprocedure),
          'match_sections_vector runs with relaxed_order iterative scans');
select is((select reloptions from pg_class where oid = 'public.document_sections_embedding_hnsw'::regclass),
          array['ef_construction=200'], 'the embedding index is built with ef_construction 200');
select is_empty($$select r, c.relname from unnest(array['anon', 'authenticated', 'service_role']) r, pg_class c
                  where c.relnamespace = 'public'::regnamespace and c.relkind = 'S'
                    and (has_sequence_privilege(r, c.oid, 'usage') or has_sequence_privilege(r, c.oid, 'select')
                         or has_sequence_privilege(r, c.oid, 'update'))$$,
                'API roles hold no privilege on the id sequences');

-- 8. Deleting a user removes the membership, keeps the document and clears its owner.
delete from auth.users where id = '00000000-0000-4000-8000-00000000a11c';
select is_empty($$select 1 from memberships where user_id = '00000000-0000-4000-8000-00000000a11c'$$, 'deleted user: membership gone');
select results_eq('select id from documents where owner_id is null order by id', array[1,3]::bigint[], 'deleted user: documents kept, owner cleared');

-- 7. FORCE binds an owner that does not bypass RLS. Last, because it changes the owner.
create role pgtap_owner nologin;
grant pgtap_owner to postgres;
grant usage, create on schema public to pgtap_owner;
grant usage on schema extensions to pgtap_owner;   -- pgTAP itself lives there
alter table documents owner to pgtap_owner;
set local role pgtap_owner;
select is_empty('select id from documents', 'FORCE: the owner reads nothing without a policy');
alter table documents no force row level security;
select isnt_empty('select id from documents', 'control: without FORCE the owner reads everything');
reset role;

-- The API's login role reads nothing by itself (docs/repro.md, "The authenticator role").
select is((select rolinherit from pg_roles where rolname = 'authenticator'), false,
          'authenticator does not inherit the API roles');
select is(has_table_privilege('authenticator', 'public.document_sections', 'SELECT'), false,
          'authenticator cannot read sections without switching role');

select * from finish();
rollback;
