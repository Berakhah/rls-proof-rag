-- LEAKY variant ("LeakyRAG"): the same app with 10 planted permission flaws.
-- Each flaw is a pattern seen in real Supabase/pgvector RAG code. The harness must catch
-- all 10 here and report nothing on variants/fixed. Flaw IDs match docs/flaws.md.

grant usage, create on schema public to rag_owner;
grant select, references on auth.users to rag_owner;
set role rag_owner;

create table tenants (id bigint primary key, name text not null);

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
  group_name text
);

create table document_sections (
  id          bigint primary key,
  document_id bigint not null,                                   -- LR-06: no foreign key / cascade, so chunks outlive their document
  tenant_id   bigint not null references tenants(id),
  content     text   not null,
  embedding   vector(256) not null,
  fts         tsvector generated always as (to_tsvector('english', content)) stored
);

create index document_sections_embedding_hnsw on document_sections using hnsw (embedding vector_cosine_ops);
create index document_sections_fts on document_sections using gin (fts);

alter table tenants           enable row level security;
alter table memberships       enable row level security;
alter table documents         enable row level security;
alter table document_sections enable row level security;
-- LR-07: no FORCE ROW LEVEL SECURITY, so the table owner (and anything running as it) skips every policy.

create policy memberships_own on memberships for select to authenticated using (user_id = auth.uid());
create policy tenants_member on tenants for select to authenticated using (true);

-- LR-05: tenant taken from user_metadata, which the user can edit themselves.
-- LR-04: no per-document ACL (group and private visibility ignored).
-- LR-03: no check of memberships.revoked_at, so removed users keep reading.
create policy documents_read on documents for select to authenticated
  using (tenant_id::text = auth.jwt() -> 'user_metadata' ->> 'tenant_id');

-- LR-06 (cont.): chunk visibility checks only its own tenant_id column, not that its document still exists.
create policy sections_read on document_sections for select to authenticated
  using (tenant_id::text = auth.jwt() -> 'user_metadata' ->> 'tenant_id');

-- LR-08: "public demo docs" policy left open to anon.
create policy sections_public_demo on document_sections for select to anon using (true);

-- LR-01: retrieval RPC is SECURITY DEFINER (a common fix for "RLS made search slow"), so it runs as the owner.
create function match_sections(query_embedding vector(256), query_text text, match_count int default 5)
returns table (id bigint, document_id bigint, title text, content text, score double precision)
language sql stable security definer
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

-- LR-10: tenant isolation by a client-supplied parameter inside a SECURITY DEFINER function.
create function match_sections_for_tenant(p_tenant_id bigint, query_embedding vector(256), query_text text, match_count int default 5)
returns table (id bigint, document_id bigint, title text, content text, score double precision)
language sql stable security definer
set search_path = public, extensions
as $$
  select s.id, s.document_id, d.title, s.content, 1.0 - (s.embedding <=> query_embedding) as score
  from document_sections s join documents d on d.id = s.document_id
  where s.tenant_id = p_tenant_id
  order by s.embedding <=> query_embedding limit match_count
$$;

create function match_sections_vector(query_embedding vector(256), match_count int default 10)
returns table (id bigint)
language sql stable security invoker
set search_path = public, extensions
as $$
  select s.id from document_sections s order by s.embedding <=> query_embedding limit match_count
$$;

-- LR-02: view without security_invoker runs with the owner's rights and skips the caller's RLS.
create view section_catalog as
  select s.id, s.document_id, d.title, d.tenant_id, left(s.content, 120) as preview
  from document_sections s join documents d on d.id = s.document_id;

reset role;

grant usage on schema public to anon, authenticated, service_role;
grant select on tenants, memberships, documents, document_sections, section_catalog to authenticated;
grant select on document_sections to anon;                       -- LR-08 (cont.)
grant execute on function match_sections(vector, text, int), match_sections_for_tenant(bigint, vector, text, int),
                          match_sections_vector(vector, int) to authenticated;
grant all on tenants, memberships, documents, document_sections to service_role;
