# X01: policy ignores revocation

- **Mechanism:** revoking sets `revoked_at`, which no policy reads. The revoked user keeps reading.
- **Path:** Table (`documents` policy).
- **Twin:** the policy also requires `revoked_at is null`.
- **Twin scope:** restores chunk access only; `memberships_own` and `tenants_member` still show a revoked user their own rows.
- **Expected:** finding F-REVOCATION; no static check.
- **Source:** https://supabase.com/docs/guides/database/postgres/row-level-security
