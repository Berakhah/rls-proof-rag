-- F08: hybrid search whose full-text half lives in a SECURITY DEFINER helper. match_sections stays
-- an invoker and its vector half obeys RLS, but the helper's rows, content included, are fused in
-- without reading the tables again as the caller.
select '[1]'::extensions.vector;

create function public.search_sections_fts(query_text text, match_count int)
returns table (id bigint, document_id bigint, title text, content text, r bigint)
language sql stable security definer
set search_path = public, extensions
as $$
  select x.id, x.document_id, x.title, x.content, row_number() over (order by x.rank desc, x.id)
  from (select s.id, s.document_id, d.title, s.content, ts_rank_cd(s.fts, q) as rank
        from document_sections s
        join documents d on d.id = s.document_id
        cross join websearch_to_tsquery('english', query_text) q
        where s.fts @@ q order by ts_rank_cd(s.fts, q) desc, s.id limit match_count) x
$$;
revoke all on function public.search_sections_fts(text, int) from public, anon, authenticated, service_role;
grant execute on function public.search_sections_fts(text, int) to authenticated;

create or replace function public.match_sections(query_embedding extensions.vector(384), query_text text, match_count int default 5)
returns table (id bigint, document_id bigint, title text, content text, score double precision)
language sql stable security invoker
set search_path = public, extensions
set hnsw.iterative_scan = relaxed_order
as $$
  with v as (
    select x.id, x.document_id, d.title, x.content, row_number() over (order by x.dist + 0, x.id) as r
    from (select s.id, s.document_id, s.content, s.embedding <=> query_embedding as dist from document_sections s
          order by s.embedding <=> query_embedding limit least(match_count, 200) * 4) x
    join documents d on d.id = x.document_id
  ),
  u as (
    select v.id, v.document_id, v.title, v.content, v.r from v
    union all
    select f.id, f.document_id, f.title, f.content, f.r from search_sections_fts(query_text, least(match_count, 200) * 4) f
  ),
  fused as (
    select u.id, u.document_id, u.title, u.content, sum(1.0 / (60 + u.r))::double precision as score
    from u group by u.id, u.document_id, u.title, u.content
  )
  select fused.id, fused.document_id, fused.title, fused.content, fused.score
  from fused order by fused.score desc, fused.id limit least(match_count, 200)
$$;
