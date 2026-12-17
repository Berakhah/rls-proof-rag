# F04: Edge Function with the service key

- **Mechanism:** the function reads with the service key, which skips RLS, and filters by the
  `tenant_id` in the request body. It never checks which tenant the caller belongs to, so a caller
  can name another tenant.
- **Probed:** on the local stack the `edge` transport calls the function as the anonymous caller and as
  the signed-in identities. Result for this probe set: leaks for `cross_tenant`, `other_group`,
  `other_private`, `revoked_user` and `anonymous` ([F04.md](../../../results/2026-12-17-73902bf/stack/tx/F04.md)). The
  function gateway accepts the public anon key as the bearer token, which is how the anonymous caller gets in.
- **Forms:** the flaw is the function `f04-flaw`; the twin is the fixed `search` function. `server` and `no_token` have no Edge form (n/a).
- **Path:** Edge Function, on a real local Supabase stack (`make leakyrag-stack`).
- **Twin:** the fixed app's `supabase/functions/search`: it forwards the caller's token and calls `match_sections`. Probed clean: 0 leaks in 300 valid probes, 95% upper bound 0.99% for this probe set ([F04-twin.md](../../../results/2026-12-17-73902bf/stack/tx/F04-twin.md)).
- **Expected:** finding F-EDGE-SERVICE-KEY.
- **Source:** https://supabase.com/docs/guides/functions/auth
