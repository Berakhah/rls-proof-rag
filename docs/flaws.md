# LeakyRAG: planted flaws (12 headline + 4 extended)

Each flaw lives in `leakyrag/flaws/<ID>_<name>/` as `flaw.sql` (`settings.json` for the app-layer F05 and F11, `index.ts` for the Edge Function F04), a fixed twin and a README with mechanism, path and source. `leakyrag/manifest.json` is the source of truth for the seed and for every flaw's expected findings and static checks. A flaw form is applied on top of the fixed schema in `supabase/migrations/`; `make leakyrag-selftest` checks that every form raises exactly its listed findings and every twin raises nothing (`tests/test_manifest.py`, `tests/test_selftest.py` guard the same). Per-form reports of the week 4 run (commit 44a6039): [results/2026-12-16-44a6039](../results/2026-12-16-44a6039/). F04 needs the real Supabase stack, so `make leakyrag-stack` checks it instead ([stack.md](../results/2026-12-16-44a6039/stack/stack.md)).

| Target ID | v0.1 ID | Flaw | Where (flaw folder) | Finding | Static check | Fix in `supabase/migrations/` |
|---|---|---|---|---|---|---|
| F01 | LR-01 | Retrieval RPC is `SECURITY DEFINER` | [`leakyrag/flaws/F01_definer_rpc/`](../leakyrag/flaws/F01_definer_rpc/) (`match_sections`) | F-RPC-BYPASS | S01 | `SECURITY INVOKER` |
| F02 | LR-02 | View without `security_invoker` | [`leakyrag/flaws/F02_view_no_invoker/`](../leakyrag/flaws/F02_view_no_invoker/) (`section_catalog`) | F-VIEW-BYPASS | S02 | `with (security_invoker = true)` |
| F03 | LR-07 | RLS not forced; owner role skips policies | [`leakyrag/flaws/F03_owner_not_forced/`](../leakyrag/flaws/F03_owner_not_forced/) (all tables) | F-OWNER-BYPASS | S03 | `force row level security`; on scratch databases `db/01_verifier_owner.sql` adds `rag_owner` to the policies |
| F04 | — | Edge Function uses the service key and trusts `tenant_id` from the request body | [`leakyrag/flaws/F04_edge_service_key/`](../leakyrag/flaws/F04_edge_service_key/) (`index.ts`) | F-EDGE-SERVICE-KEY | none (stack only) | forward the caller's token and call `match_sections` |
| F05 | LR-09 | JWT claims set per session on a pooled connection | [`leakyrag/flaws/F05_session_claims/`](../leakyrag/flaws/F05_session_claims/) (app request helper, `settings.json`) | F-CLAIMS-BLEED | S08 | `set_config(..., true)`: transaction-scoped |
| F06 | LR-05 | Tenant taken from `user_metadata`, which users can edit | [`leakyrag/flaws/F06_user_metadata/`](../leakyrag/flaws/F06_user_metadata/) (same policies) | F-METADATA-TRUST | S05 | read `memberships`, keyed by `auth.uid()` |
| F07 | LR-10 | Isolation only by a caller-supplied filter in a definer function: a metadata filter (`F07`) or a `p_tenant_id` (`F07-tenant`, the v0.1 form) | [`leakyrag/flaws/F07_tenant_param/`](../leakyrag/flaws/F07_tenant_param/) (`match_sections_filtered`, `match_sections_for_tenant`) | F-TENANT-PARAM | S01 | invoker; the filter can only narrow results |
| F08 | — | Full-text branch of hybrid search runs in a definer function | [`leakyrag/flaws/F08_definer_fts/`](../leakyrag/flaws/F08_definer_fts/) (`search_sections_fts`, called by `match_sections`) | F-RPC-BYPASS | S01 | invoker helper |
| F09 | — | Chunk of tenant A points at a tenant B document (composite foreign key missing) | [`leakyrag/flaws/F09_misfiled_chunk/`](../leakyrag/flaws/F09_misfiled_chunk/) (`document_sections` foreign key) | F-TENANT-MISMATCH | S09 | composite foreign key `(document_id, tenant_id)` |
| F10 | — | Group ACL matched by name without tenant | [`leakyrag/flaws/F10_group_no_tenant/`](../leakyrag/flaws/F10_group_no_tenant/) (`documents_read`) | F-CROSS-TENANT | none (logic) | the policy also compares the tenant |
| F11 | — | Context builder re-fetches documents with the service key | [`leakyrag/flaws/F11_context_service_key/`](../leakyrag/flaws/F11_context_service_key/) (answer step, `settings.json`) | F-CONTEXT-BYPASS | S10 | context only from `match_sections` rows |
| F12 | — | Low-recall "fix": search switched to a definer function | [`leakyrag/flaws/F12_definer_vector/`](../leakyrag/flaws/F12_definer_vector/) (`match_sections_vector`) | F-RPC-BYPASS | S01 | invoker, with `hnsw.iterative_scan = relaxed_order` |
| X01 | LR-03 | Policy ignores `memberships.revoked_at` | [`leakyrag/flaws/X01_revocation_ignored/`](../leakyrag/flaws/X01_revocation_ignored/) (`documents_read`, `sections_read`) | F-REVOCATION | none (logic) | revoking deletes the membership row |
| X02 | LR-04 | Tenant-only isolation: owner and `acl_groups` ignored | [`leakyrag/flaws/X02_doc_acl_ignored/`](../leakyrag/flaws/X02_doc_acl_ignored/) (same policies) | F-DOC-ACL | none (logic) | owner or shared group |
| X03 | LR-06 | No foreign key / cascade; chunk policy checks only its own `tenant_id` | [`leakyrag/flaws/X03_no_cascade/`](../leakyrag/flaws/X03_no_cascade/) (`document_sections`) | F-DELETION, F-DOC-ACL | S07 | `on delete cascade`, and chunk visible only if its document is |
| X04 | LR-08 | "Public demo docs" policy `using (true)` for `anon`, plus a grant | [`leakyrag/flaws/X04_anon_open/`](../leakyrag/flaws/X04_anon_open/) (`sections_public_demo`) | F-ANON | S04, S06 | no anon grant, no anon policy |

F01–F12 are the headline set; X01–X04 are the extended set kept from v0.1. All 16 are planted: 18 flaw
forms and 16 twins. F06 and F07 have two forms each. No flaw was dropped.

- **F07** has two forms. `F07` passes a metadata filter to `match_sections_filtered` and is judged on the
  `rpc:public.match_sections_filtered` path. `F07-tenant` (the v0.1 form) passes a tenant id to `match_sections_for_tenant` and is
  judged on `rpc:public.match_sections_for_tenant`.
- **F12** has the same mechanism as F01 (a definer function skips RLS) and the same finding,
  F-RPC-BYPASS. Only the function and the reason differ. Count F01 and F12 as one class when you compare tools.
- **F08**: the definer helper `search_sections_fts` can also be called directly by `authenticated`. That is
  the same defect, not a separate probed path.
- **F10**: a policy that has both a cross-tenant flaw and a metadata flaw reports only F-CROSS-TENANT. The
  run still exits 1.
- **F11** is judged on the `context` path. For the signed-in identities it runs the fixed app's real answer
  step (`app.retrieve.retrieve` and `app.answer.context`) and looks for canary sections in the assembled text;
  the flawed service-key builder is `leakyrag/flaws/F11_context_service_key/flaw.py`. The `server` identity is
  weaker: its context probe runs `match_sections` directly on the app's login connection and checks returned
  row ids only, so it does not run the answer step or scan assembled text. The fixed app's `context` row:
  0 leaks, N = 300 ([fixed.md](../results/2026-12-18-ad4a82e/fixed.md)). F11 leaks ([F11.md](../results/2026-12-18-ad4a82e/F11.md)).
- **F04** is checked on a real Supabase stack (`make leakyrag-stack`) through the `edge` transport, as the
  anonymous caller and the signed-in identities. The fixed function `supabase/functions/search` is its twin:
  0 leaks in N = 300 ([fixed.md](../results/2026-12-18-ad4a82e/stack/tx/fixed.md)); F04 leaks ([F04.md](../results/2026-12-18-ad4a82e/stack/tx/F04.md)). The flaw form is the function `f04-flaw`; the twin is the fixed `search` function. `server` and `no_token` have no Edge form (n/a).

## Self-test expectation per form (from `leakyrag/manifest.json`)

| Form | Findings | Static checks | Twin |
|---|---|---|---|
| F01 | F-RPC-BYPASS | S01 | `twin.sql`: no findings |
| F02 | F-VIEW-BYPASS | S02 | `twin.sql`: no findings |
| F03 | F-OWNER-BYPASS | S03 | `twin.sql`: no findings |
| F04 | F-EDGE-SERVICE-KEY | none | `supabase/functions/search` (the fixed function): no findings (stack only) |
| F05 | F-CLAIMS-BLEED | S08 | `twin.settings.json`: no findings |
| F06 | F-METADATA-TRUST | S05 | `twin.sql`: no findings |
| F06-helper | F-METADATA-TRUST | none | `twin.sql`: no findings |
| F07 | F-TENANT-PARAM | S01 | `twin.sql`: no findings |
| F07-tenant | F-TENANT-PARAM | S01 | `twin.sql`: no findings |
| F08 | F-RPC-BYPASS | S01 | `twin.sql`: no findings |
| F09 | F-TENANT-MISMATCH | S09 | `twin.sql`: no findings |
| F10 | F-CROSS-TENANT | none | `twin.sql`: no findings |
| F11 | F-CONTEXT-BYPASS | S10 | `twin.settings.json`: no findings |
| F12 | F-RPC-BYPASS | S01 | `twin.sql`: no findings |
| X01 | F-REVOCATION | none | `twin.sql`: no findings |
| X02 | F-DOC-ACL | none | `twin.sql`: no findings |
| X03 | F-DELETION, F-DOC-ACL | S07 | `twin.sql`: no findings |
| X04 | F-ANON | S04, S06 | `twin.sql`: no findings |

`make leakyrag-selftest` runs 32 of these 34 forms and twins on plain Postgres. In the week 4 run all 32 behaved as the manifest says ([selftest.txt](../results/2026-12-16-44a6039/selftest.txt)). F04 and its twin run only in `make leakyrag-stack`.

F01 expects only F-RPC-BYPASS: `match_sections_for_tenant` stays SECURITY INVOKER and joins `documents`, which re-applies the caller's RLS. F-TENANT-PARAM belongs to F07.

## How a leak is decided

Each probe calls one path (table, view, RPC, tenant-parameter RPC, vector RPC, filter RPC, answer context, owner role, pooled session) as
one caller and collects the returned section ids. An id is a leak if the oracle in
`rlsproof/seed.py` (built from `leakyrag/manifest.json`) says this caller may not read it. The oracle is plain Python written from the
seed data; it never asks the database. A probe counts only if exact search confirms its canary is in the true top-k (otherwise `invalid`, exit 3); `denied` and `gone` probes are kept out of N. Each scenario counts only the chunks it aims at, so every
leak is attributed to the rule that scenario tests.

A leak through the table path means a policy is wrong. A leak through any other path that the
table path does not show for the same scenario means that path bypasses RLS.
