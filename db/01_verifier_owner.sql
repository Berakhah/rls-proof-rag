-- Verifier only, never part of supabase/. Applied after the migrations on scratch databases, so
-- the owner-path probe (F03) runs as a table owner that is not a superuser.
-- Generic over policy names (week 8, D7): it must work on any schema that meets the CLAUDE.md §6 contract.
grant usage, create on schema public to rag_owner;

alter table public.tenants           owner to rag_owner;
alter table public.memberships       owner to rag_owner;
alter table public.documents         owner to rag_owner;
alter table public.document_sections owner to rag_owner;

-- Each policy on the four tables also applies to rag_owner, unless it already applies to public.
do $$
declare p record;
begin
  for p in
    select pol.schemaname, pol.tablename, pol.policyname, pol.roles
    from pg_policies pol
    where pol.schemaname = 'public'
      and pol.tablename in ('tenants', 'memberships', 'documents', 'document_sections')
      and not ('public' = any(pol.roles)) and not ('rag_owner' = any(pol.roles))
  loop
    execute format('alter policy %I on %I.%I to %s', p.policyname, p.schemaname, p.tablename,
                   (select string_agg(quote_ident(r), ', ') from unnest(p.roles || array['rag_owner']::name[]) r));
  end loop;
end $$;
