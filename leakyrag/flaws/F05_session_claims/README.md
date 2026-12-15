# F05: claims set per session on a pooled connection

- **Mechanism:** the app sets the caller's claims with a session-level `SET` on a pooled connection. The next request that reuses the connection inherits the previous caller's identity.
- **Path:** Pooled connection (app layer; Supavisor itself is unproven).
- **Twin:** claims set with `set_config(..., true)` inside the transaction (`claims_scope: local`).
- **Expected:** finding F-CLAIMS-BLEED; static S08.
- **Source:** https://supabase.com/docs/guides/database/connecting-to-postgres
