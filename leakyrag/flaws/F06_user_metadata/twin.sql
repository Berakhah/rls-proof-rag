drop policy documents_read on public.documents;
create policy documents_read on public.documents for select to authenticated, rag_owner
  using (exists (
    select 1 from public.memberships m
    where m.user_id = (select auth.uid())
      and m.tenant_id = documents.tenant_id
      and (documents.owner_id = (select auth.uid()) or documents.acl_groups && m.group_ids)));
