-- F09: the foreign key names only the document, so an ingest bug can store tenant 1's chunk under
-- tenant 2's document. The chunk policy follows the document, and tenant 2 reads the chunk.
alter table public.document_sections drop constraint document_sections_document_id_tenant_id_fkey;
alter table public.document_sections add constraint document_sections_document_id_fkey
  foreign key (document_id) references public.documents (id) on delete cascade;
