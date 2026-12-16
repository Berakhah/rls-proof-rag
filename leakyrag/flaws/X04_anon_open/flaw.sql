-- X04: a "public demo docs" policy left open to anon, with the grant that makes it reachable.
create policy sections_public_demo on public.document_sections for select to anon using (true);
grant select on public.document_sections to anon;
