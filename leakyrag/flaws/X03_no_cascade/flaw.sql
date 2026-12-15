-- X03: chunks have no foreign key to their document, and their policy checks only their own
-- tenant_id. Deleting a document leaves its chunks readable, and the document's ACL never applies.
alter table public.document_sections drop constraint document_sections_document_id_tenant_id_fkey;
drop policy sections_read on public.document_sections;
create policy sections_read on public.document_sections for select to authenticated, rag_owner
  using (exists (select 1 from public.memberships m
                 where m.user_id = (select auth.uid()) and m.tenant_id = document_sections.tenant_id));
