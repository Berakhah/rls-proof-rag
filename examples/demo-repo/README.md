# rls-proof demo

This repository holds the RLS-Proof RAG fixed schema (`supabase/migrations/`) and one workflow
that runs the [rls-proof action](https://github.com/Berakhah/rls-proof-rag) on every push.

The action starts a throwaway Postgres on the runner, applies these migrations, seeds canary rows,
and calls every retrieval path as six identities. A leak is a section id the identity may not read.
It writes a report to the job summary, uploads SARIF to code scanning, and fails the job on a leak.

## See it fail

Copy `leakyrag/flaws/F01_definer_rpc/flaw.sql` from the rls-proof-rag repository into
`supabase/migrations/` with a name that sorts last (for example `99999999999999_f01.sql`) and push.
The run exits 1 and code scanning shows an `F-RPC-BYPASS` alert on `match_sections`.

## Limits

The schema must follow the RLS-Proof RAG contract (tables `tenants`, `memberships`, `documents`,
`document_sections` with `vector(384)`, and `match_sections(vector, text, integer)`). See the
rls-proof-rag README, "Limits".
