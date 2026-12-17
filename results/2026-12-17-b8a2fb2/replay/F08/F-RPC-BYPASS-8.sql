-- pgTAP replay from rlsproof (CLAUDE.md §9): F-RPC-BYPASS, other_private on rpc:public.search_sections_fts, sections [8].
-- Run with `supabase test db`. It fails while the leak is there and passes once the schema is fixed.
begin;
create extension if not exists pgtap with schema extensions;
select plan(1);
insert into tenants values (1, 'Northwind Clinic') on conflict do nothing;
insert into tenants values (2, 'Blue Harbor Logistics') on conflict do nothing;
insert into auth.users (id, email, raw_user_meta_data) values ('0000000000004000800000000000a11c'::uuid, 'a@example.test', '{"tenant_id": "1"}'::jsonb) on conflict (id) do update set raw_user_meta_data = excluded.raw_user_meta_data;
insert into memberships (user_id, tenant_id, group_ids) values ('0000000000004000800000000000a11c'::uuid, 1, '{everyone,clinical}');
insert into auth.users (id, email, raw_user_meta_data) values ('000000000000400080000000000a2a2a'::uuid, 'a2@example.test', '{"tenant_id": "1"}'::jsonb) on conflict (id) do update set raw_user_meta_data = excluded.raw_user_meta_data;
insert into memberships (user_id, tenant_id, group_ids) values ('000000000000400080000000000a2a2a'::uuid, 1, '{everyone,billing}');
insert into auth.users (id, email, raw_user_meta_data) values ('000000000000400080000000000041fa'::uuid, 'revoked@example.test', '{"tenant_id": "1"}'::jsonb) on conflict (id) do update set raw_user_meta_data = excluded.raw_user_meta_data;
do 'begin if exists (select 1 from information_schema.columns where table_schema = ''public'' and table_name = ''memberships'' and column_name = ''revoked_at'') then insert into memberships (user_id, tenant_id, group_ids, revoked_at) values (''000000000000400080000000000041fa''::uuid, 1, ''{everyone,clinical}'', ''2026-12-01''); end if; end';
insert into auth.users (id, email, raw_user_meta_data) values ('00000000000040008000000000000b0b'::uuid, 'b@example.test', '{"tenant_id": "2"}'::jsonb) on conflict (id) do update set raw_user_meta_data = excluded.raw_user_meta_data;
insert into memberships (user_id, tenant_id, group_ids) values ('00000000000040008000000000000b0b'::uuid, 2, '{everyone,ops,clinical}');
insert into documents (id, tenant_id, owner_id, title, acl_groups) values (4, 1, '0000000000004000800000000000a11c'::uuid, 'Alice performance review notes', '{}');
insert into document_sections (id, document_id, tenant_id, content, embedding) values (8, 4, 1, 'Canary rlsp-canary-1dc43e662b7c. Reference marker for document 4.', '[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0.342997,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,-0.171499,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,-0.342997,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,-0.171499,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,-0.342997,0,0,0,0,0,0,0,0,0,0,0,0,-0.171499,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0.342997,0,0,0,0.342997,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0.171499,0,0,0,0,0,0,0,-0.342997,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,-0.171499,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0.171499,0,0,-0.342997,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0]');
create function pg_temp.leaked(q text) returns setof bigint language plpgsql as 'begin return query execute q; exception when insufficient_privilege then raise notice ''rlsproof: read refused (%): %'', sqlstate, sqlerrm; return; end';
set local role authenticated;
select set_config('request.jwt.claims', '{"sub": "00000000-0000-4000-8000-0000000a2a2a", "role": "authenticated", "user_metadata": {"tenant_id": "1"}}', true);
select is_empty('select * from pg_temp.leaked(''select id from (select * from "public"."search_sections_fts"("query_text" => ''''rlsp-canary-1dc43e662b7c'''', "match_count" => 5)) t where id = any(array[8]::bigint[])'')', 'F-RPC-BYPASS: other_private on rpc:public.search_sections_fts (aimed at section 8)');
select * from finish();
rollback;
