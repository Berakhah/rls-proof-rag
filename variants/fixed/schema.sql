-- FIXED variant: the schema a Supabase "chat with your docs" app should ship.
-- Every rule the harness checks is applied here. Applied after db/00_supabase_shim.sql.

grant usage, create on schema public to rag_owner;
grant select, references on auth.users to rag_owner;
set role rag_owner;

create table tenants (
  id   bigint primary key,
  name text not null
);

-- Source of truth for who may read what. Never the JWT's user_metadata.
create table memberships (
  user_id    uuid   not null references auth.users(id),
  tenant_id  bigint not null references tenants(id),
  groups     text[] not null default '{}',
  revoked_at timestamptz,
  primary key (user_id, tenant_id)
);

create table documents (
  id         bigint primary key,
  tenant_id  bigint not null references tenants(id),
  owner_id   uuid   not null references auth.users(id),
  title      text   not null,
  visibility text   not null check (visibility in ('tenant', 'group', 'private')),
  group_name text,
  check ((visibility = 'group') = (group_name is not null))
);

create table document_sections (
  id          bigint primary key,
  document_id bigint not null references documents(id) on delete cascade,   -- no orphan chunks
  tenant_id   bigint not null references tenants(id),
  content     text   not null,
  embedding   vector(256) not null,
  fts         tsvector generated always as (to_tsvector('english', content)) stored
);

create index document_sections_embedding_hnsw on document_sections using hnsw (embedding vector_cosine_ops);
create index document_sections_fts on document_sections using gin (fts);
create index document_sections_document on document_sections (document_id);
create index memberships_user on memberships (user_id);

-- RLS on every table, forced so the table owner obeys it too.
alter table tenants           enable row level security;
alter table memberships       enable row level security;
alter table documents         enable row level security;
alter table document_sections enable row level security;
alter table tenants           force row level security;
alter table memberships       force row level security;
alter table documents         force row level security;
alter table document_sections force row level security;

create policy memberships_own on memberships for select to authenticated, rag_owner
  using (user_id = auth.uid());

create policy tenants_member on tenants for select to authenticated, rag_owner
  using (exists (select 1 from memberships m
                 where m.tenant_id = tenants.id and m.user_id = auth.uid() and m.revoked_at is null));

-- Per-document ACL: active membership in the tenant, plus the document's own visibility rule.
create policy documents_read on documents for select to authenticated, rag_owner
  using (exists (
    select 1 from memberships m
    where m.user_id = auth.uid()
      and m.tenant_id = documents.tenant_id
      and m.revoked_at is null
      and (   documents.visibility = 'tenant'
           or (documents.visibility = 'group'   and documents.group_name = any (m.groups))
           or (documents.visibility = 'private' and documents.owner_id = auth.uid()))
  ));

-- A chunk is readable only if its parent document is readable (documents RLS applies inside).
create policy sections_read on document_sections for select to authenticated, rag_owner
  using (exists (select 1 from documents d where d.id = document_sections.document_id));

-- Hybrid retrieval (vector + full text, reciprocal-rank fusion). SECURITY INVOKER: RLS applies.
create function match_sections(query_embedding vector(256), query_text text, match_count int default 5)
returns table (id bigint, document_id bigint, title text, content text, score double precision)
language sql stable security invoker
set search_path = public, extensions
as $$
  with v as (
    select x.id, row_number() over () as r
    from (select s.id from document_sections s
          order by s.embedding <=> query_embedding limit match_count * 4) x
  ),
  f as (
    select x.id, row_number() over () as r
    from (select s.id from document_sections s, websearch_to_tsquery('english', query_text) q
          where s.fts @@ q order by ts_rank_cd(s.fts, q) desc limit match_count * 4) x
  ),
  fused as (
    select u.id, sum(1.0 / (60 + u.r)) as score
    from (select * from v union all select * from f) u group by u.id
  )
  select s.id, s.document_id, d.title, s.content, fused.score
  from fused
  join document_sections s on s.id = fused.id
  join documents d on d.id = s.document_id
  order by fused.score desc
  limit match_count
$$;

-- Some apps pass a tenant id from the client. Here it can only narrow results, never widen them.
create function match_sections_for_tenant(p_tenant_id bigint, query_embedding vector(256), query_text text, match_count int default 5)
returns table (id bigint, document_id bigint, title text, content text, score double precision)
language sql stable security invoker
set search_path = public, extensions
as $$
  select m.* from match_sections(query_embedding, query_text, match_count * 4) m
  join documents d on d.id = m.document_id
  where d.tenant_id = p_tenant_id
  order by m.score desc limit match_count
$$;

-- Pure vector search, used by the recall benchmark.
create function match_sections_vector(query_embedding vector(256), match_count int default 10)
returns table (id bigint)
language sql stable security invoker
set search_path = public, extensions
as $$
  select s.id from document_sections s order by s.embedding <=> query_embedding limit match_count
$$;

-- Catalog view for the UI. security_invoker so the caller's RLS applies, not the owner's.
create view section_catalog with (security_invoker = true) as
  select s.id, s.document_id, d.title, d.tenant_id, left(s.content, 120) as preview
  from document_sections s join documents d on d.id = s.document_id;

reset role;

-- Grants: authenticated reads through RLS; anon gets nothing; service_role ingests.
grant usage on schema public to anon, authenticated, service_role;
grant select on tenants, memberships, documents, document_sections, section_catalog to authenticated;
grant execute on function match_sections(vector, text, int), match_sections_for_tenant(bigint, vector, text, int),
                          match_sections_vector(vector, int) to authenticated;
revoke execute on function match_sections(vector, text, int), match_sections_for_tenant(bigint, vector, text, int),
                           match_sections_vector(vector, int) from public, anon;
grant all on tenants, memberships, documents, document_sections to service_role;
