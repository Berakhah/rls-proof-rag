-- F10: the document policy compares group names but not the tenant. Group names repeat across
-- tenants ("everyone", "clinical"), so a member of one tenant reads the other's shared documents.
alter policy documents_read on public.documents using (exists (
  select 1 from public.memberships m
  where m.user_id = (select auth.uid())
    and (documents.owner_id = (select auth.uid()) or documents.acl_groups && m.group_ids)));
