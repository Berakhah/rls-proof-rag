alter table public.document_sections drop constraint document_sections_document_id_tenant_id_fkey;
alter table public.document_sections add constraint document_sections_document_id_tenant_id_fkey
  foreign key (document_id, tenant_id) references public.documents (id, tenant_id) on delete cascade;
drop policy sections_read on public.document_sections;
create policy sections_read on public.document_sections for select to authenticated, rag_owner
  using (exists (select 1 from public.documents d where d.id = document_sections.document_id));
