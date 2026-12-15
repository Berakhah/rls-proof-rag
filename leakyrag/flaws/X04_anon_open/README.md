# X04: anon `using (true)` policy and grant

- **Mechanism:** a "public demo docs" policy left open to `anon` with `using (true)`, plus the grant that makes it reachable.
- **Path:** Table (`document_sections`).
- **Twin:** drop the policy and revoke `anon`.
- **Expected:** finding F-ANON; static S04, S06.
- **Source:** https://supabase.com/docs/guides/database/postgres/row-level-security
