-- F09 twin: the key carries the tenant, so Postgres refuses the misfiled chunk for every role.
alter table public.document_sections drop constraint document_sections_document_id_tenant_id_fkey;
alter table public.document_sections add constraint document_sections_document_id_tenant_id_fkey
  foreign key (document_id, tenant_id) references public.documents (id, tenant_id) on delete cascade;
