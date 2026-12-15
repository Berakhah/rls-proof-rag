-- F01 twin: the same function as SECURITY INVOKER, so RLS filters every row as the caller.
alter function public.match_sections(extensions.vector, text, int) security invoker;
