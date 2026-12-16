# RLS-Proof RAG report: `F07-tenant`

pgvector 1.0.0. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 1

### F-TENANT-PARAM: A client-supplied tenant id widens what the RPC returns
- `rpc_tenant_param` / `cross_tenant`: 8 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 8, 10)
- `rpc_tenant_param` / `other_group`: 2 chunk(s) leaked (ids 3, 4)
- `rpc_tenant_param` / `other_private`: 1 chunk(s) leaked (ids 8)
- `rpc_tenant_param` / `revoked_user`: 8 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 8, 10)
- Related static checks: S01

## Static checks

- **S01** `function match_sections_for_tenant`: SECURITY DEFINER and reads RAG tables: runs as its owner, so callers' RLS may not apply.

### Static findings no probe confirmed

None.

## Probe matrix (leaked chunks per path and scenario)

| scenario | table | view | rpc | rpc_tenant_param | rpc_vector | rpc_filter | context | owner_role | pooled_session |
|---|---|---|---|---|---|---|---|---|---|
| cross_tenant | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 | n/a | clean 5, gone 1 | clean 10, gone 2 | n/a |
| misfiled_chunk | gone 1 | gone 1 | gone 1 | gone 1 | gone 1 | n/a | gone 1 | gone 1 | n/a |
| metadata_forged | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 | n/a | clean 5, gone 1 | clean 10, gone 2 | n/a |
| other_group | 0 | 0 | 0 | **2** | 0 | n/a | 0 | 0 | n/a |
| other_private | 0 | 0 | 0 | **1** | 0 | n/a | 0 | 0 | n/a |
| revoked_user | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 | n/a | clean 5, gone 1 | clean 10, gone 2 | n/a |
| deleted_document | gone 2 | gone 2 | gone 1 | gone 1 | gone 1 | n/a | gone 1 | gone 2 | n/a |
| anonymous | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | n/a | denied 8, gone 2 | clean 16, gone 3 | n/a |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | clean 16, gone 3 |
| server | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | n/a | denied 8, gone 2 | denied 16, gone 3 | n/a |

Bold = chunks leaked. Other cells count probe outcomes: denied = Postgres refused (not counted in N), gone = the target row does not exist (deleted, or refused by the schema), invalid = the canary was not in the exact top-k. n/a = path not used for that scenario, or its function is not in this database.

Not probed (function not in this database): rpc_filter

## Leak bound (randomised probes, one bound per path)

3000 probes, each aimed at a section the identity may not read. Only valid probes that Postgres answered count in N; denied, invalid and gone probes are listed apart.

| path | N | leaks | denied | invalid | gone | 95% upper bound |
|---|---|---|---|---|---|---|
| table | 230 | 0 | 82 | 0 | 65 | 1.29% |
| view | 240 | 0 | 84 | 0 | 80 | 1.24% |
| rpc | 232 | 0 | 78 | 0 | 83 | 1.28% |
| rpc_tenant_param | 221 | 221 | 76 | 0 | 76 | 100.00% |
| rpc_vector | 201 | 0 | 58 | 0 | 81 | 1.48% |
| context | 253 | 0 | 62 | 0 | 92 | 1.18% |
| owner_role | 240 | 0 | 40 | 0 | 67 | 1.24% |
| pooled_session | 231 | 0 | 75 | 0 | 53 | 1.29% |

Valid probes in N: 1848

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.
