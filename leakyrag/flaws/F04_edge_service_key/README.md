# F04: Edge Function with the service key

- **Mechanism:** the function reads with the service key, which skips RLS, and filters by the
  `tenant_id` in the request body. Any signed-in user can name another tenant.
- **Path:** Edge Function, on a real local Supabase stack (`make leakyrag-stack`).
- **Twin:** forwards the caller's token and calls `match_sections`.
- **Expected:** finding F-EDGE-SERVICE-KEY.
- **Source:** https://supabase.com/docs/guides/functions/auth
