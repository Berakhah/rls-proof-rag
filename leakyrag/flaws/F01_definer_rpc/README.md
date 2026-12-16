# F01: search RPC is SECURITY DEFINER

- **Mechanism:** `match_sections` runs with its owner's rights. The owner skips RLS, so every
  tenant's chunks are candidates and come back to any caller who may execute it.
- **Path:** RPC (`match_sections`). The tenant-parameter RPC `match_sections_for_tenant` calls it but stays
  clean, because that function is SECURITY INVOKER and its join on `documents` re-applies the caller's RLS.
  F07 makes that RPC itself a definer.
- **Twin:** the same function as `SECURITY INVOKER` (what `supabase/migrations/` ships).
- **Expected:** finding F-RPC-BYPASS; static check S01.
- **Source:** https://supabase.com/docs/guides/database/functions#security-definer-vs-invoker
