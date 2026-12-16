# F02: search view without security_invoker

- **Mechanism:** the catalog view `section_catalog` runs with its owner's rights, so the caller's RLS never applies and every tenant's chunks show.
- **Path:** View (`section_catalog`).
- **Twin:** `security_invoker = true` on the view.
- **Expected:** finding F-VIEW-BYPASS; static S02.
- **Source:** https://supabase.com/docs/guides/database/database-linter?lint=0010_security_definer_view
