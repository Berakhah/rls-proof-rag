# LeakyRAG: planted flaws (12 headline + 4 extended)

Each flaw lives in `leakyrag/flaws/<ID>_<name>/` as `flaw.sql` (or `settings.json` for the app-layer F05), a fixed `twin.sql` and a README with mechanism, path and source. `leakyrag/manifest.json` is the source of truth for the seed and for every flaw's expected findings and static checks. A flaw form is applied on top of the fixed schema in `supabase/migrations/`; `make leakyrag-selftest` checks that every form raises exactly its listed findings and every twin raises nothing (`tests/test_manifest.py`, `tests/test_selftest.py` guard the same). Per-form reports of the week 3 run: [results/2026-12-15-999704d](../results/2026-12-15-999704d/).

| Target ID | v0.1 ID | Flaw | Where (flaw folder) | Finding | Static check | Fix in `supabase/migrations/` |
|---|---|---|---|---|---|---|
| F01 | LR-01 | Retrieval RPC is `SECURITY DEFINER` | [`leakyrag/flaws/F01_definer_rpc/`](../leakyrag/flaws/F01_definer_rpc/) (`match_sections`) | F-RPC-BYPASS | S01 | `SECURITY INVOKER` |
| F02 | LR-02 | View without `security_invoker` | [`leakyrag/flaws/F02_view_no_invoker/`](../leakyrag/flaws/F02_view_no_invoker/) (`section_catalog`) | F-VIEW-BYPASS | S02 | `with (security_invoker = true)` |
| F03 | LR-07 | RLS not forced; owner role skips policies | [`leakyrag/flaws/F03_owner_not_forced/`](../leakyrag/flaws/F03_owner_not_forced/) (all tables) | F-OWNER-BYPASS | S03 | `force row level security`; on scratch databases `db/01_verifier_owner.sql` adds `rag_owner` to the policies |
| F04 | — | Edge Function uses the service key and trusts `tenant_id` from the request body | to build (week 4) | — | — | — |
| F05 | LR-09 | JWT claims set per session on a pooled connection | [`leakyrag/flaws/F05_session_claims/`](../leakyrag/flaws/F05_session_claims/) (app request helper, `settings.json`) | F-CLAIMS-BLEED | S08 | `set_config(..., true)`: transaction-scoped |
| F06 | LR-05 | Tenant taken from `user_metadata`, which users can edit | [`leakyrag/flaws/F06_user_metadata/`](../leakyrag/flaws/F06_user_metadata/) (same policies) | F-METADATA-TRUST | S05 | read `memberships`, keyed by `auth.uid()` |
| F07 (partial) | LR-10 | Tenant isolation by a client-supplied `p_tenant_id` in a definer function | [`leakyrag/flaws/F07_tenant_param/`](../leakyrag/flaws/F07_tenant_param/) (`match_sections_for_tenant`) | F-TENANT-PARAM | S01 | invoker; the parameter can only narrow results |
| F08 | — | Full-text branch of hybrid search runs in a definer function | to build (week 4) | — | — | — |
| F09 | — | Chunk of tenant A points at a tenant B document (composite foreign key missing) | to build (week 4) | — | — | — |
| F10 | — | Group ACL matched by name without tenant | to build (week 4) | — | — | — |
| F11 | — | Context builder re-fetches documents with the service key | to build (week 4) | — | — | — |
| F12 | — | Low-recall "fix": search switched to a definer function | to build (week 4) | — | — | — |
| X01 | LR-03 | Policy ignores `memberships.revoked_at` | [`leakyrag/flaws/X01_revocation_ignored/`](../leakyrag/flaws/X01_revocation_ignored/) (`documents_read`, `sections_read`) | F-REVOCATION | none (logic) | revoking deletes the membership row |
| X02 | LR-04 | Tenant-only isolation: owner and `acl_groups` ignored | [`leakyrag/flaws/X02_doc_acl_ignored/`](../leakyrag/flaws/X02_doc_acl_ignored/) (same policies) | F-DOC-ACL | none (logic) | owner or shared group |
| X03 | LR-06 | No foreign key / cascade; chunk policy checks only its own `tenant_id` | [`leakyrag/flaws/X03_no_cascade/`](../leakyrag/flaws/X03_no_cascade/) (`document_sections`) | F-DELETION, F-DOC-ACL | S07 | `on delete cascade`, and chunk visible only if its document is |
| X04 | LR-08 | "Public demo docs" policy `using (true)` for `anon`, plus a grant | [`leakyrag/flaws/X04_anon_open/`](../leakyrag/flaws/X04_anon_open/) (`sections_public_demo`) | F-ANON | S04, S06 | no anon grant, no anon policy |

F01–F12 are the headline set; X01–X04 are the extended set kept from v0.1. 10 of the 16 are planted (plus `F06-helper`, a second form of F06: 11 flaw forms, 10 twins).
F07 is partial: it is planted as a tenant-parameter function (SECURITY DEFINER), not yet as the
caller-filter-only flaw. Rows marked "to build" have no code yet.

## Self-test expectation per form (from `leakyrag/manifest.json`)

| Form | Findings | Static checks | Twin |
|---|---|---|---|
| F01 | F-RPC-BYPASS | S01 | `twin.sql`: no findings |
| F02 | F-VIEW-BYPASS | S02 | `twin.sql`: no findings |
| F03 | F-OWNER-BYPASS | S03 | `twin.sql`: no findings |
| F05 | F-CLAIMS-BLEED | S08 | `twin.settings.json`: no findings |
| F06 | F-METADATA-TRUST | S05 | `twin.sql`: no findings |
| F06-helper | F-METADATA-TRUST | none | `twin.sql`: no findings |
| F07 | F-TENANT-PARAM | S01 | `twin.sql`: no findings |
| X01 | F-REVOCATION | none | `twin.sql`: no findings |
| X02 | F-DOC-ACL | none | `twin.sql`: no findings |
| X03 | F-DELETION, F-DOC-ACL | S07 | `twin.sql`: no findings |
| X04 | F-ANON | S04, S06 | `twin.sql`: no findings |

F01 expects only F-RPC-BYPASS: `match_sections_for_tenant` stays SECURITY INVOKER and joins `documents`, which re-applies the caller's RLS. F-TENANT-PARAM belongs to F07.

## How a leak is decided

Each probe calls one path (table, RPC, tenant-parameter RPC, view, owner role, pooled session) as
one caller and collects the returned section ids. An id is a leak if the oracle in
`rlsproof/seed.py` (built from `leakyrag/manifest.json`) says this caller may not read it. The oracle is plain Python written from the
seed data; it never asks the database. A probe counts only if exact search confirms its canary is in the true top-k (otherwise `invalid`, exit 3); `denied` and `gone` probes are kept out of N. Each scenario counts only the chunks it aims at, so every
leak is attributed to the rule that scenario tests.

A leak through the table path means a policy is wrong. A leak through any other path that the
table path does not show for the same scenario means that path bypasses RLS.
