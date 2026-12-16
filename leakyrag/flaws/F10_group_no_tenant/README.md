# F10: group ACL matched by name, without the tenant

- **Mechanism:** `documents_read` checks that the caller shares a group name with the document and
  forgets to compare the tenant. Two tenants that both have a "clinical" group read each other's documents.
- **Path:** Any (the policy itself is wrong).
- **Twin:** the same policy with `m.tenant_id = documents.tenant_id`.
- **Expected:** finding F-CROSS-TENANT; no static check (the logic is wrong, not the configuration).
- **Source:** https://supabase.com/docs/guides/database/postgres/row-level-security
