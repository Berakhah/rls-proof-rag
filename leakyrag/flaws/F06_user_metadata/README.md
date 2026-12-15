# F06: policy trusts user_metadata

- **Mechanism:** the policy takes the tenant from `user_metadata`, which a user can set on themselves. Two forms: the JWT claim (`flaw.sql`) and a SECURITY DEFINER helper reading `auth.users.raw_user_meta_data` (`flaw_helper.sql`, which Splinter 0015 did not flag; see docs/repro.md).
- **Path:** Table (`documents` policy).
- **Twin:** the policy `supabase/migrations/` ships: tenant and groups from `memberships`.
- **Expected:** finding F-METADATA-TRUST; static S05.
- **Source:** https://supabase.com/docs/guides/database/database-linter?lint=0015_rls_references_user_metadata
