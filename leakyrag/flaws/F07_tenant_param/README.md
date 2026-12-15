# F07: tenant isolation only by a caller-supplied id

- **Mechanism:** `match_sections_for_tenant` is SECURITY DEFINER, so the tenant id the caller sends is the only isolation. Week 4 rebuilds F07 as isolation only by a caller-supplied filter.
- **Path:** RPC (`match_sections_for_tenant`).
- **Twin:** the same function as SECURITY INVOKER.
- **Expected:** finding F-TENANT-PARAM; static S01.
- **Source:** https://supabase.com/docs/guides/database/database-linter?lint=0029_authenticated_security_definer_function_executable
