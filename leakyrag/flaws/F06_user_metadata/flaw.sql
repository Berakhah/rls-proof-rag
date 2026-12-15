-- F06 (JWT form): the tenant comes from user_metadata, which a user can set on themselves
-- (supabase.auth.updateUser({ data })). Group and owner checks stay; only the tenant is trusted.
drop policy documents_read on public.documents;
create policy documents_read on public.documents for select to authenticated, rag_owner
  using (
    documents.tenant_id::text = (select auth.jwt() -> 'user_metadata' ->> 'tenant_id')
    and exists (select 1 from public.memberships m
                where m.user_id = (select auth.uid())
                  and (documents.owner_id = (select auth.uid()) or documents.acl_groups && m.group_ids)));
