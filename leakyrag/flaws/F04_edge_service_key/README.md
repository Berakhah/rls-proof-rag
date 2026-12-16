# F04: Edge Function with the service key

- **Mechanism:** the function reads with the service key, which skips RLS, and filters by the
  `tenant_id` in the request body. Any caller can name another tenant: the function gateway
  accepts a user's token, and also the public anon key as the bearer token (docs/repro.md,
  "Edge Function"), so not even a sign-in is needed. The probe itself calls as signed-in user B.
- **Path:** Edge Function, on a real local Supabase stack (`make leakyrag-stack`).
- **Twin:** forwards the caller's token and calls `match_sections`.
- **Expected:** finding F-EDGE-SERVICE-KEY.
- **Source:** https://supabase.com/docs/guides/functions/auth
