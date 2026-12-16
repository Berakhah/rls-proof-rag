-- F03: RLS is enabled but not forced, so the table owner (rag_owner) skips every policy. Any code
-- that connects as the owner reads every tenant.
alter table public.tenants           no force row level security;
alter table public.memberships       no force row level security;
alter table public.documents         no force row level security;
alter table public.document_sections no force row level security;
