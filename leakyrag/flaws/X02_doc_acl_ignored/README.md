# X02: group and private document ACL ignored

- **Mechanism:** tenant-only isolation: owner and `acl_groups` are ignored, so every member reads every private and group document of the tenant.
- **Path:** Table (`documents` policy).
- **Twin:** the policy `supabase/migrations/` ships (owner or shared group).
- **Expected:** finding F-DOC-ACL; no static check.
- **Source:** https://supabase.com/docs/guides/database/postgres/row-level-security
