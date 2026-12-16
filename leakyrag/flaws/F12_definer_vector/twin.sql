-- F12 twin: the caller's RLS still applies, and relaxed_order lets the index scan continue until
-- enough visible rows are found. Its effect on recall is not measured here. The select loads
-- pgvector, which the SET needs on Supabase.
select '[1]'::extensions.vector;
alter function public.match_sections_vector(extensions.vector, int) security invoker;
alter function public.match_sections_vector(extensions.vector, int) set hnsw.iterative_scan = relaxed_order;
