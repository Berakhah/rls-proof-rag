# F03: aPI role owns the tables, RLS not forced

- **Mechanism:** RLS is enabled but not forced on the four tenant tables, so the table owner (`rag_owner`) skips every policy. Code that connects as the owner reads every tenant.
- **Path:** Direct SQL as the owner role.
- **Twin:** `FORCE ROW LEVEL SECURITY` on all four tables.
- **Expected:** finding F-OWNER-BYPASS; static S03.
- **Source:** https://www.postgresql.org/docs/current/ddl-rowsecurity.html
