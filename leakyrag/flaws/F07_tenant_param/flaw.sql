-- F07 (v0.1 form): the tenant-parameter RPC is SECURITY DEFINER, so the tenant id the caller
-- sends is the only isolation. Week 4 rebuilds F07 as "isolation only by a caller filter".
alter function public.match_sections_for_tenant(bigint, extensions.vector, text, int) security definer;
