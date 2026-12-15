# LeakyRAG: planted flaws (12 headline + 4 extended)

`variants/leaky` is the same app as the fixed schema in `supabase/migrations/` with these flaws planted on purpose.
Each one is a pattern from real Supabase/pgvector RAG code. The harness must raise the listed
finding for every flaw and raise nothing on the fixed variant; `tests/test_rls_proof.py` enforces both.

| Target ID | v0.1 ID | Flaw | Where | Finding | Static check | Fix in `supabase/migrations/` |
|---|---|---|---|---|---|---|
| F01 | LR-01 | Retrieval RPC is `SECURITY DEFINER` | `match_sections` | F-RPC-BYPASS | S01 | `SECURITY INVOKER` |
| F02 | LR-02 | View without `security_invoker` | `section_catalog` | F-VIEW-BYPASS | S02 | `with (security_invoker = true)` |
| F03 | LR-07 | RLS not forced; owner role skips policies | all tables | F-OWNER-BYPASS | S03 | `force row level security`; on scratch databases `db/01_verifier_owner.sql` adds `rag_owner` to the policies |
| F04 | — | Edge Function uses the service key and trusts `tenant_id` from the request body | to build (week 4) | — | — | — |
| F05 | LR-09 | JWT claims set per session on a pooled connection | app request helper (`settings.json`) | F-CLAIMS-BLEED | S08 | `set_config(..., true)`: transaction-scoped |
| F06 | LR-05 | Tenant taken from `user_metadata`, which users can edit | same policies | F-METADATA-TRUST | S05 | read `memberships`, keyed by `auth.uid()` |
| F07 (partial) | LR-10 | Tenant isolation by a client-supplied `p_tenant_id` in a definer function | `match_sections_for_tenant` | F-TENANT-PARAM | S01 | invoker; the parameter can only narrow results |
| F08 | — | Full-text branch of hybrid search runs in a definer function | to build (week 4) | — | — | — |
| F09 | — | Chunk of tenant A points at a tenant B document (composite foreign key missing) | to build (week 4) | — | — | — |
| F10 | — | Group ACL matched by name without tenant | to build (week 4) | — | — | — |
| F11 | — | Context builder re-fetches documents with the service key | to build (week 4) | — | — | — |
| F12 | — | Low-recall "fix": search switched to a definer function | to build (week 4) | — | — | — |
| X01 | LR-03 | Policy ignores `memberships.revoked_at` | `documents_read`, `sections_read` | F-REVOCATION | none (logic) | revoking deletes the membership row |
| X02 | LR-04 | Tenant-only isolation: owner and `acl_groups` ignored | same policies | F-DOC-ACL | none (logic) | owner or shared group |
| X03 | LR-06 | No foreign key / cascade; chunk policy checks only its own `tenant_id` | `document_sections` | F-DELETION | S07 | `on delete cascade`, and chunk visible only if its document is |
| X04 | LR-08 | "Public demo docs" policy `using (true)` for `anon`, plus a grant | `sections_public_demo` | F-ANON | S04, S06 | no anon grant, no anon policy |

F01–F12 are the headline set; X01–X04 are the extended set kept from v0.1. v0.1 plants 10 of the 16.
F07 is partial: v0.1 plants it as a definer function with a tenant parameter, not yet as the
caller-filter-only flaw. Rows marked "to build" have no code yet.

## How a leak is decided

Each probe calls one path (table, RPC, tenant-parameter RPC, view, owner role, pooled session) as
one caller and collects the returned section ids. An id is a leak if the oracle in
`rlsproof/seed.py` says this caller may not read it. The oracle is plain Python written from the
seed data; it never asks the database. Each scenario counts only the chunks it aims at, so every
leak is attributed to the rule that scenario tests.

A leak through the table path means a policy is wrong. A leak through any other path that the
table path does not show for the same scenario means that path bypasses RLS.
