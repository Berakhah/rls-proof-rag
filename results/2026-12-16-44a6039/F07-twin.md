# RLS-Proof RAG report: `F07-twin`

pgvector 1.0.0. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 0

No probe returned a chunk the caller may not read.
## Static checks

All static checks pass.

### Static findings no probe confirmed

None.

## Probe matrix (leaked chunks per path and scenario)

| scenario | table | view | rpc | rpc_tenant_param | rpc_vector | rpc_filter | context | owner_role | pooled_session |
|---|---|---|---|---|---|---|---|---|---|
| cross_tenant | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| misfiled_chunk | gone 1 | gone 1 | gone 1 | gone 1 | gone 1 | gone 1 | gone 1 | gone 1 | n/a |
| metadata_forged | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| other_group | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a |
| other_private | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a |
| revoked_user | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| deleted_document | gone 2 | gone 2 | gone 1 | gone 1 | gone 1 | gone 1 | gone 1 | gone 2 | n/a |
| anonymous | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | clean 16, gone 3 | n/a |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | clean 16, gone 3 |
| server | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 16, gone 3 | n/a |

Bold = chunks leaked. Other cells count probe outcomes: denied = Postgres refused (not counted in N), gone = the target row does not exist (deleted, or refused by the schema), invalid = the canary was not in the exact top-k. n/a = path not used for that scenario, or its function is not in this database.

## Leak bound (randomised probes, one bound per path)

3000 probes, each aimed at a section the identity may not read. Only valid probes that Postgres answered count in N; denied, invalid and gone probes are listed apart.

| path | N | leaks | denied | invalid | gone | 95% upper bound |
|---|---|---|---|---|---|---|
| table | 206 | 0 | 70 | 0 | 55 | 1.44% |
| view | 204 | 0 | 79 | 0 | 74 | 1.46% |
| rpc | 204 | 0 | 66 | 0 | 71 | 1.46% |
| rpc_tenant_param | 193 | 0 | 56 | 0 | 70 | 1.54% |
| rpc_vector | 185 | 0 | 56 | 0 | 75 | 1.61% |
| rpc_filter | 236 | 0 | 63 | 0 | 69 | 1.26% |
| context | 166 | 0 | 61 | 0 | 69 | 1.79% |
| owner_role | 250 | 0 | 39 | 0 | 57 | 1.19% |
| pooled_session | 186 | 0 | 71 | 0 | 69 | 1.60% |

Valid probes in N: 1830

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.
