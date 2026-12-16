-- F01: the retrieval RPC is SECURITY DEFINER, so it runs as its owner (postgres here; postgres has
-- BYPASSRLS on Supabase) and the caller's RLS never applies. A common "fix" for slow RLS search.
alter function public.match_sections(extensions.vector, text, int) security definer;
