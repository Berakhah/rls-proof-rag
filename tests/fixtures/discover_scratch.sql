-- Objects test_discover classifies. Test-only: nothing outside tests applies this file.
create view public.v_sections with (security_invoker = true) as select id, content from public.document_sections;
create view public.v_on_view with (security_invoker = true) as select id from public.v_sections;
grant select on public.v_sections, public.v_on_view to authenticated;

create function public.count_helper() returns setof bigint language sql stable as $$ select 1::bigint $$;
grant execute on function public.count_helper() to authenticated;

create function public.by_uuid(owner uuid) returns table (id bigint, content text)
language sql stable security invoker as $$ select id, content from public.document_sections where false $$;
grant execute on function public.by_uuid(uuid) to authenticated;

create function public.hidden_search(query_text text) returns table (id bigint, content text)
language sql stable security invoker as $$ select id, content from public.document_sections where false $$;
revoke all on function public.hidden_search(text) from public, anon, authenticated, service_role;

create table public.titles_only (title varchar(255));
create function public.titles() returns setof public.titles_only language sql stable security invoker as $$ select * from public.titles_only $$;
grant execute on function public.titles() to authenticated;

create view public.v_cols_only with (security_invoker = true) as select id, content from public.document_sections;
revoke all on public.v_cols_only from public, anon, authenticated, service_role;
grant select (id) on public.v_cols_only to authenticated;

create function public.by_text_tenant(p_tenant text, query_text text) returns table (id bigint, content text)
language sql stable security invoker as $$ select id, content from public.document_sections where false $$;
grant execute on function public.by_text_tenant(text, text) to authenticated;

create function public.match_count_one() returns integer language sql stable as $$ select 1 $$;
grant execute on function public.match_count_one() to authenticated;
