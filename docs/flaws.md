# LeakyRAG: the 10 planted flaws

`variants/leaky` is the same app as `variants/fixed` with these flaws planted on purpose.
Each one is a pattern from real Supabase/pgvector RAG code. The harness must raise the listed
finding for every flaw and raise nothing on the fixed variant; `tests/test_rls_proof.py` enforces both.

| ID | Flaw | Where | Finding | Static check | Fix in `variants/fixed` |
|---|---|---|---|---|---|
| LR-01 | Retrieval RPC is `SECURITY DEFINER` | `match_sections` | F-RPC-BYPASS | S01 | `SECURITY INVOKER` |
| LR-02 | View without `security_invoker` | `section_catalog` | F-VIEW-BYPASS | S02 | `with (security_invoker = true)` |
| LR-03 | Policy ignores `memberships.revoked_at` | `documents_read`, `sections_read` | F-REVOCATION | none (logic) | `m.revoked_at is null` |
| LR-04 | Tenant-only isolation: group and private visibility ignored | same policies | F-DOC-ACL | none (logic) | per-document visibility rule |
| LR-05 | Tenant taken from `user_metadata`, which users can edit | same policies | F-METADATA-TRUST | S05 | read `memberships`, keyed by `auth.uid()` |
| LR-06 | No foreign key / cascade; chunk policy checks only its own `tenant_id` | `document_sections` | F-DELETION | S07 | `on delete cascade`, and chunk visible only if its document is |
| LR-07 | RLS not forced; owner role skips policies | all tables | F-OWNER-BYPASS | S03 | `force row level security`, policies apply to `rag_owner` |
| LR-08 | "Public demo docs" policy `using (true)` for `anon`, plus a grant | `sections_public_demo` | F-ANON | S04, S06 | no anon grant, no anon policy |
| LR-09 | JWT claims set per session on a pooled connection | app request helper (`settings.json`) | F-CLAIMS-BLEED | S08 | `set_config(..., true)`: transaction-scoped |
| LR-10 | Tenant isolation by a client-supplied `p_tenant_id` in a definer function | `match_sections_for_tenant` | F-TENANT-PARAM | S01 | invoker; the parameter can only narrow results |

## How a leak is decided

Each probe calls one path (table, RPC, tenant-parameter RPC, view, owner role, pooled session) as
one caller and collects the returned section ids. An id is a leak if the oracle in
`rlsproof/seed.py` says this caller may not read it. The oracle is plain Python written from the
seed data; it never asks the database. Each scenario counts only the chunks it aims at, so every
leak is attributed to the rule that scenario tests.

A leak through the table path means a policy is wrong. A leak through any other path that the
table path does not show for the same scenario means that path bypasses RLS.
