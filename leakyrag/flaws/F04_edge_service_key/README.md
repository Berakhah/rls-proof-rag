# F04: Edge Function with the service key

- **Mechanism:** the function reads with the service key, which skips RLS, and filters by the
  `tenant_id` in the request body. It never checks which tenant the caller belongs to, so a caller
  can name another tenant.
- **Observed, not probed:** on the local stack the function gateway also accepted the public anon
  key as the bearer token for a test function (docs/repro.md, "Edge Function"). So a caller who is
  not signed in could probably do the same. That was not probed.
- **Probed:** the probe calls only as signed-in user B. An anonymous caller was not probed.
- **Path:** Edge Function, on a real local Supabase stack (`make leakyrag-stack`).
- **Twin:** forwards the caller's token and calls `match_sections`.
- **Expected:** finding F-EDGE-SERVICE-KEY.
- **Source:** https://supabase.com/docs/guides/functions/auth
