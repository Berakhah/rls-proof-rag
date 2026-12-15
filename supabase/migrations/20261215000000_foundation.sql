-- The fixed schema: what a multi-tenant "chat with your docs" app should ship.
-- The verifier replays this same file on plain Postgres (app/db.py::create_database).

create extension if not exists vector with schema extensions;

create table public.tenants (
  id   bigint primary key,
  name text not null
);

-- Source of truth for who may read what. Revoking access deletes the row.
create table public.memberships (
  user_id   uuid   not null references auth.users (id) on delete cascade,
  tenant_id bigint not null references public.tenants (id),
  group_ids text[] not null default '{}',
  primary key (user_id, tenant_id)
);

-- acl_groups = '{}' means owner only. 'everyone' is the group every member of a tenant has.
create table public.documents (
  id         bigint primary key,
  tenant_id  bigint not null references public.tenants (id),
  owner_id   uuid references auth.users (id) on delete set null,
  title      text   not null,
  acl_groups text[] not null default '{}',
  unique (id, tenant_id)
);

-- The composite key stops a chunk from naming another tenant's document, for every role.
create table public.document_sections (
  id          bigint primary key,
  document_id bigint not null,
  tenant_id   bigint not null references public.tenants (id),
  content     text   not null,
  embedding   extensions.vector(256) not null,
  fts         tsvector generated always as (to_tsvector('english', content)) stored,
  foreign key (document_id, tenant_id) references public.documents (id, tenant_id) on delete cascade
);

create index document_sections_embedding_hnsw on public.document_sections
  using hnsw (embedding extensions.vector_cosine_ops);
create index document_sections_fts on public.document_sections using gin (fts);
-- One index per foreign key, columns in the key's order (Splinter 0001 compares the order).
create index document_sections_document on public.document_sections (document_id, tenant_id);
create index document_sections_tenant on public.document_sections (tenant_id);
create index documents_tenant on public.documents (tenant_id);
create index documents_owner on public.documents (owner_id);
create index memberships_tenant on public.memberships (tenant_id);

alter table public.tenants           enable row level security;
alter table public.memberships       enable row level security;
alter table public.documents         enable row level security;
alter table public.document_sections enable row level security;
alter table public.tenants           force row level security;
alter table public.memberships       force row level security;
alter table public.documents         force row level security;
alter table public.document_sections force row level security;

create policy memberships_own on public.memberships for select to authenticated
  using (user_id = (select auth.uid()));

create policy tenants_member on public.tenants for select to authenticated
  using (exists (select 1 from public.memberships m
                 where m.tenant_id = tenants.id and m.user_id = (select auth.uid())));

-- Same tenant AND (owner OR shared group). Owning a document without a membership gives nothing.
create policy documents_read on public.documents for select to authenticated
  using (exists (
    select 1 from public.memberships m
    where m.user_id = (select auth.uid())
      and m.tenant_id = documents.tenant_id
      and (documents.owner_id = (select auth.uid()) or documents.acl_groups && m.group_ids)
  ));

-- A chunk is readable only if its parent document is (documents RLS applies inside).
create policy sections_read on public.document_sections for select to authenticated
  using (exists (select 1 from public.documents d where d.id = document_sections.document_id));

-- Hybrid retrieval (vector + full text, reciprocal-rank fusion). SECURITY INVOKER: RLS applies.
create function public.match_sections(query_embedding extensions.vector(256), query_text text, match_count int default 5)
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
create function public.match_sections_for_tenant(p_tenant_id bigint, query_embedding extensions.vector(256), query_text text, match_count int default 5)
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
create function public.match_sections_vector(query_embedding extensions.vector(256), match_count int default 10)
returns table (id bigint)
language sql stable security invoker
set search_path = public, extensions
as $$
  select s.id from document_sections s order by s.embedding <=> query_embedding limit match_count
$$;

-- Catalog view for the UI. security_invoker so the caller's RLS applies, not the owner's.
create view public.section_catalog with (security_invoker = true) as
  select s.id, s.document_id, d.title, d.tenant_id, left(s.content, 120) as preview
  from public.document_sections s join public.documents d on d.id = s.document_id;

-- Older Supabase projects grant ALL on new objects to the API roles, and RLS does not stop
-- TRUNCATE. So revoke everything, then grant back only what each role needs.
revoke all on public.tenants, public.memberships, public.documents, public.document_sections,
              public.section_catalog from public, anon, authenticated, service_role;
grant select on public.tenants, public.memberships, public.documents, public.document_sections,
                public.section_catalog to authenticated;
grant select, insert, update, delete
  on public.tenants, public.memberships, public.documents, public.document_sections to service_role;

-- Retrieval never runs with the service key, so service_role gets no execute.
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
