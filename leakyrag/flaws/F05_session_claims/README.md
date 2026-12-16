# F05: claims set per session on a pooled connection

- **Mechanism:** the app sets the caller's claims with a session-level `SET` on a pooled connection. The next request that reuses the connection inherits the previous caller's identity.
- **Path:** Pooled connection (app layer; also seen through Supavisor in transaction mode with one server connection (`default_pool_size` 0: Supavisor's pool is one warm connection plus `default_pool_size` overflow); larger pools were not tested; see `docs/repro.md`).
- **Twin:** claims set with `set_config(..., true)` inside the transaction (`claims_scope: local`).
- **Expected:** finding F-CLAIMS-BLEED; static S08.
- **Source:** https://supabase.com/docs/guides/database/connecting-to-postgres
