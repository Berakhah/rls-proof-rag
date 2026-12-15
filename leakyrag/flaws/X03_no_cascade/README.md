# X03: no cascade; chunk policy checks only its own tenant

- **Mechanism:** chunks have no foreign key to their document, and their policy checks only their own `tenant_id`. Deleting a document leaves its chunks readable, and the document's ACL never applies (so F-DOC-ACL fires too).
- **Path:** Table (`document_sections`) and deletion.
- **Twin:** composite foreign key with `on delete cascade`, and a chunk policy that requires the document to be visible.
- **Expected:** finding F-DELETION, F-DOC-ACL; static S07.
- **Source:** https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-FK
