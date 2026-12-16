-- F12: filtered vector search returned too few rows, so someone "fixed" recall by making the
-- function SECURITY DEFINER. It now ranks and returns every tenant's chunks.
alter function public.match_sections_vector(extensions.vector, int) security definer;
