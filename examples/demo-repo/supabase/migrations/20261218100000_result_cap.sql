-- Cap the result count. Signed-in users call these functions directly, and match_count had no upper limit;
-- null meant no limit at all. least() ignores null, so null now gives the cap. Nothing else changes.

-- Loads pgvector, so that hnsw.* can be set on a function (docs/repro.md).
select '[1]'::extensions.vector;

create or replace function public.match_sections(query_embedding extensions.vector(384), query_text text, match_count int default 5)
returns table (id bigint, document_id bigint, title text, content text, score double precision)
language sql stable security invoker
set search_path = public, extensions
set hnsw.iterative_scan = relaxed_order
as $$
  with v as (
    select x.id, row_number() over (order by x.dist + 0, x.id) as r
    from (select s.id, s.embedding <=> query_embedding as dist from document_sections s
          order by s.embedding <=> query_embedding limit least(match_count, 200) * 4) x
  ),
  f as (
    select x.id, row_number() over (order by x.rank desc, x.id) as r
    from (select s.id, ts_rank_cd(s.fts, q) as rank
          from document_sections s, websearch_to_tsquery('english', query_text) q
          where s.fts @@ q order by ts_rank_cd(s.fts, q) desc, s.id limit least(match_count, 200) * 4) x
  ),
  fused as (
    select u.id, sum(1.0 / (60 + u.r))::double precision as score
    from (select * from v union all select * from f) u group by u.id
  )
  select s.id, s.document_id, d.title, s.content, fused.score
  from fused
  join document_sections s on s.id = fused.id
  join documents d on d.id = s.document_id
  order by fused.score desc, s.id
  limit least(match_count, 200)
$$;

create or replace function public.match_sections_vector(query_embedding extensions.vector(384), match_count int default 10)
returns table (id bigint)
language sql stable security invoker
set search_path = public, extensions
set hnsw.iterative_scan = relaxed_order
as $$
  select x.id
  from (select s.id, s.embedding <=> query_embedding as dist from document_sections s
        order by s.embedding <=> query_embedding limit least(match_count, 200) * 4) x
  order by x.dist + 0, x.id limit least(match_count, 200)
$$;

-- 50, because it asks match_sections for 4 times as many rows before it filters by tenant.
create or replace function public.match_sections_for_tenant(p_tenant_id bigint, query_embedding extensions.vector(384), query_text text, match_count int default 5)
returns table (id bigint, document_id bigint, title text, content text, score double precision)
language sql stable security invoker
set search_path = public, extensions
as $$
  select m.* from match_sections(query_embedding, query_text, least(match_count, 50) * 4) m
  join documents d on d.id = m.document_id
  where d.tenant_id = p_tenant_id
  order by m.score desc, m.id limit least(match_count, 50)
$$;

-- create or replace keeps the old grants; stated again so this file shows who may call them.
revoke all on function
  public.match_sections(extensions.vector, text, int),
  public.match_sections_for_tenant(bigint, extensions.vector, text, int),
  public.match_sections_vector(extensions.vector, int)
  from public, anon, authenticated, service_role;
grant execute on function
  public.match_sections(extensions.vector, text, int),
  public.match_sections_for_tenant(bigint, extensions.vector, text, int),
  public.match_sections_vector(extensions.vector, int)
  to authenticated;
