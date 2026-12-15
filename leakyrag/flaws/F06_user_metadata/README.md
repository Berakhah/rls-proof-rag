# F06: policy trusts user_metadata

- **Mechanism:** the policy takes the tenant from `user_metadata`, which a user can set on themselves. Two forms: the JWT claim (`flaw.sql`) and a SECURITY DEFINER helper reading `auth.users.raw_user_meta_data` (`flaw_helper.sql`, which Splinter 0015 did not flag; see docs/repro.md).
- **Also relies on:** group names matched across tenants (B's colliding group), which overlaps F10 (week 4).
- **Static gap:** Splinter 0028/0029 do flag `f06_tenant()` (docs/repro.md), while rlsproof's S01 does not, so the empty static set for the helper form is an rlsproof gap, not a Splinter miss.
- **Path:** Table (`documents` policy).
- **Twin:** the policy `supabase/migrations/` ships: tenant and groups from `memberships`.
- **Expected:** finding F-METADATA-TRUST; static S05.
- **Source:** https://supabase.com/docs/guides/database/database-linter?lint=0015_rls_references_user_metadata
