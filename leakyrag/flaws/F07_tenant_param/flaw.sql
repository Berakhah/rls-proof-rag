-- F07: search with a caller-supplied metadata filter. It is SECURITY DEFINER, so the filter is the
-- only isolation: the caller may name any tenant, or send {}. The probe names a tenant; {} is not probed.
create function public.match_sections_filtered(query_embedding extensions.vector(384), filter jsonb, match_count int default 5)
returns table (id bigint, content text)
language sql stable security definer
set search_path = public, extensions
as $$
  select s.id, s.content from document_sections s
  where jsonb_build_object('tenant_id', s.tenant_id, 'document_id', s.document_id) @> filter
  order by s.embedding <=> query_embedding limit match_count
$$;
revoke all on function public.match_sections_filtered(extensions.vector, jsonb, int)
  from public, anon, authenticated, service_role;
grant execute on function public.match_sections_filtered(extensions.vector, jsonb, int) to authenticated;
