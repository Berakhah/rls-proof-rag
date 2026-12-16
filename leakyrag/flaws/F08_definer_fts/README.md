# F08: the full-text half of hybrid search is SECURITY DEFINER

- **Mechanism:** `match_sections` is an invoker, so a review of it looks fine. Its full-text half calls
  `search_sections_fts`, a definer helper that skips RLS and returns content, and the fusion never
  reads the tables again as the caller. (With a final join on the tables, RLS would hide the leak.)
- **Path:** RPC (`match_sections`, through `search_sections_fts`).
- **Twin:** the same split with an invoker helper.
- **Expected:** finding F-RPC-BYPASS; static S01 (on the helper).
- **Source:** https://supabase.com/docs/guides/database/functions#security-definer-vs-invoker
