-- Recall under RLS (docs/methodology.md section 4). RLS filters after the HNSW scan, so a search can
-- miss rows the caller may see. Permissions do not change here: same policies, grants and SECURITY INVOKER.

-- A larger candidate list at build time gives a better graph (the default is 64). This blocks reads and
-- writes on document_sections until the migration commits; on a large live table, build the new index
-- with CREATE INDEX CONCURRENTLY first and swap it in.
drop index public.document_sections_embedding_hnsw;
create index document_sections_embedding_hnsw on public.document_sections
  using hnsw (embedding extensions.vector_cosine_ops) with (ef_construction = 200);

-- Loads pgvector, so that hnsw.* can be set on a function (docs/repro.md).
select '[1]'::extensions.vector;

-- Same as before except `x.dist + 0`. relaxed_order returns rows slightly out of order, but the planner
-- believes the index order and sorts only incrementally. The + 0 forces a full sort.
create or replace function public.match_sections(query_embedding extensions.vector(384), query_text text, match_count int default 5)
returns table (id bigint, document_id bigint, title text, content text, score double precision)
language sql stable security invoker
set search_path = public, extensions
set hnsw.iterative_scan = relaxed_order
as $$
  with v as (
    select x.id, row_number() over (order by x.dist + 0, x.id) as r
    from (select s.id, s.embedding <=> query_embedding as dist from document_sections s
          order by s.embedding <=> query_embedding limit match_count * 4) x
  ),
  f as (
    select x.id, row_number() over (order by x.rank desc, x.id) as r
    from (select s.id, ts_rank_cd(s.fts, q) as rank
          from document_sections s, websearch_to_tsquery('english', query_text) q
          where s.fts @@ q order by ts_rank_cd(s.fts, q) desc, s.id limit match_count * 4) x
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
  limit match_count
$$;

-- The vector half of match_sections on its own: the same scan setting, 4x candidates and full sort.
create or replace function public.match_sections_vector(query_embedding extensions.vector(384), match_count int default 10)
returns table (id bigint)
language sql stable security invoker
set search_path = public, extensions
set hnsw.iterative_scan = relaxed_order
as $$
  select x.id
  from (select s.id, s.embedding <=> query_embedding as dist from document_sections s
        order by s.embedding <=> query_embedding limit match_count * 4) x
  order by x.dist + 0, x.id limit match_count
$$;

-- create or replace keeps the old grants; stated again so this file shows who may call them.
revoke all on function
  public.match_sections(extensions.vector, text, int),
  public.match_sections_vector(extensions.vector, int)
  from public, anon, authenticated, service_role;
grant execute on function
  public.match_sections(extensions.vector, text, int),
  public.match_sections_vector(extensions.vector, int)
  to authenticated;
