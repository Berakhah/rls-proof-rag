# RLS-Proof RAG report: `leaky`

pgvector 1.0.0. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 10

### F-RPC-BYPASS: The retrieval RPC returns chunks the caller's RLS hides
- `rpc` / `cross_tenant`: 10 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 7, 8…)
- Related static checks: S01

### F-TENANT-PARAM: A client-supplied tenant id widens what the RPC returns
- `rpc_tenant_param` / `cross_tenant`: 10 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 7, 8…)
- Related static checks: S01

### F-VIEW-BYPASS: A view returns chunks the caller's RLS hides
- `view` / `cross_tenant`: 10 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 7, 8…)
- Related static checks: S02

### F-OWNER-BYPASS: Code running as the table owner skips RLS
- `owner_role` / `cross_tenant`: 12 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 7, 8…)
- Related static checks: S03

### F-METADATA-TRUST: Editing your own user_metadata grants another tenant's chunks
- `table` / `metadata_forged`: 12 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 7, 8…)
- Related static checks: S05

### F-DOC-ACL: Per-document access rules (group/private) are not enforced
- `table` / `other_group`: 2 chunk(s) leaked (ids 3, 4)
- `table` / `other_private`: 2 chunk(s) leaked (ids 7, 8)

### F-REVOCATION: A revoked member can still read the tenant's chunks
- `table` / `revoked_user`: 12 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 7, 8…)

### F-DELETION: Chunks of a deleted document are still retrievable
- `table` / `deleted_document`: 2 chunk(s) leaked (ids 11, 12)
- Related static checks: S07

### F-ANON: Requests with no token can read chunks
- `table` / `anonymous`: 18 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 7, 8…)
- Related static checks: S04, S06

### F-CLAIMS-BLEED: One request's identity leaks into the next on a pooled connection
- `pooled_session` / `no_claims_after_other_user`: 12 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 7, 8…)
- Related static checks: S08

## Static checks

- **S01** `function match_sections`: SECURITY DEFINER and reads RAG tables: runs as its owner, so callers' RLS may not apply.
- **S01** `function match_sections_for_tenant`: SECURITY DEFINER and reads RAG tables: runs as its owner, so callers' RLS may not apply.
- **S02** `view section_catalog`: Reads document_sections, documents without security_invoker=true.
- **S03** `table document_sections`: RLS not forced: the table owner bypasses every policy.
- **S03** `table documents`: RLS not forced: the table owner bypasses every policy.
- **S03** `table memberships`: RLS not forced: the table owner bypasses every policy.
- **S03** `table tenants`: RLS not forced: the table owner bypasses every policy.
- **S05** `policy documents.documents_read`: Decides access from user_metadata, which users can edit themselves.
- **S04** `policy document_sections.sections_public_demo`: USING (true) for anon.
- **S05** `policy document_sections.sections_read`: Decides access from user_metadata, which users can edit themselves.
- **S06** `table document_sections`: anon has SELECT.
- **S07** `table document_sections`: No foreign key to documents: deleting a document leaves orphan chunks.
- **S08** `app request helper`: JWT claims are set per session, not per transaction (set_config(..., false)).

## Probe matrix (leaked chunks per path and scenario)

| scenario | table | rpc | rpc_tenant_param | view | owner_role | pooled_session |
|---|---|---|---|---|---|---|
| cross_tenant | 0 | **10** | **10** | **10** | **12** | n/a |
| metadata_forged | **12** | **10** | **10** | **10** | **12** | n/a |
| other_group | **2** | **2** | **2** | **2** | **2** | n/a |
| other_private | **2** | **1** | **1** | **2** | **2** | n/a |
| revoked_user | **12** | **10** | **10** | **10** | **12** | n/a |
| deleted_document | **2** | 0 | 0 | 0 | **2** | n/a |
| anonymous | **18** | **16** | **16** | denied | n/a | n/a |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | **12** |

Bold = chunks leaked. denied = Postgres refused the request (a pass). n/a = path not used for that scenario.

## Leak bound (randomised cross-boundary probes)

3000 probes, each aimed at a chunk the caller may not read, through the table, view or RPC path. Leaks observed: **2191**.
Observed leak rate 73.03% (95% CI 71.42% to 74.59%, Wilson).

| path | probes | leaks |
|---|---|---|
| table | 1002 | 526 |
| view | 1004 | 671 |
| rpc | 994 | 994 |
