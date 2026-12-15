-- Verifier only, never part of supabase/. Applied after the migrations on scratch databases, so
-- the owner-path probe (F03) runs as a table owner that is not a superuser.
grant usage, create on schema public to rag_owner;

alter table tenants           owner to rag_owner;
alter table memberships       owner to rag_owner;
alter table documents         owner to rag_owner;
alter table document_sections owner to rag_owner;

alter policy memberships_own on memberships       to authenticated, rag_owner;
alter policy tenants_member  on tenants           to authenticated, rag_owner;
alter policy documents_read  on documents         to authenticated, rag_owner;
alter policy sections_read   on document_sections to authenticated, rag_owner;
