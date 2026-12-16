# F07: isolation only by a caller-supplied filter

- **Mechanism:** the search function is SECURITY DEFINER and runs as its owner, who bypasses RLS, so RLS never
  applies and the filter the caller sends is the only isolation. The caller can name another tenant.
- **Forms:** `F07` is `match_sections_filtered` with a metadata filter. `F07-tenant` (v0.1) is
  `match_sections_for_tenant` with a tenant id.
- **Path:** RPC.
- **Twin:** both functions as SECURITY INVOKER; a filter can then only narrow the results.
- **Expected:** finding F-TENANT-PARAM; static S01.
- **Source:** https://supabase.com/docs/guides/database/database-linter?lint=0029_authenticated_security_definer_function_executable
