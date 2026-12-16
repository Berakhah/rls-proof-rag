-- F02: the catalog view runs with its owner's rights (postgres), so the caller's RLS never applies.
alter view public.section_catalog set (security_invoker = false);
