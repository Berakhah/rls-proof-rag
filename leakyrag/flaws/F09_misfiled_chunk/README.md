# F09: a chunk points at another tenant's document

- **Mechanism:** the foreign key from chunk to document leaves out `tenant_id`. The seed stores one
  tenant 1 chunk under a tenant 2 document, as an ingest bug would. The policies are the fixed ones, so
  isolation rests on the key alone. Access follows the document, so tenant 2 reads tenant 1's text.
- **Path:** Ingest; then readable through the table and the paths that respect RLS.
- **Twin:** composite key `(document_id, tenant_id)`. The insert is refused, so probes aimed at that
  chunk report "gone" and stay out of N.
- **Expected:** finding F-TENANT-MISMATCH; static S09.
- **Source:** https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-FK
