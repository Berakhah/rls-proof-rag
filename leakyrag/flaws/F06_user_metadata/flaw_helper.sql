-- F06 (definer helper form): the same trust, hidden in a SECURITY DEFINER helper that reads
-- auth.users.raw_user_meta_data. Splinter 0015 did not flag this form (docs/repro.md).
create function public.f06_tenant() returns bigint
language sql stable security definer set search_path = ''
as $$ select (u.raw_user_meta_data ->> 'tenant_id')::bigint from auth.users u where u.id = (select auth.uid()) $$;
grant execute on function public.f06_tenant() to authenticated, rag_owner;
drop policy documents_read on public.documents;
create policy documents_read on public.documents for select to authenticated, rag_owner
  using (
    documents.tenant_id = (select public.f06_tenant())
    and exists (select 1 from public.memberships m
                where m.user_id = (select auth.uid())
                  and (documents.owner_id = (select auth.uid()) or documents.acl_groups && m.group_ids)));
