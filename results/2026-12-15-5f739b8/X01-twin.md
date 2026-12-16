# RLS-Proof RAG report: `X01-twin`

pgvector 1.0.0. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 0

No probe returned a chunk the caller may not read.
## Static checks

All static checks pass.

### Static findings no probe confirmed

None.

## Probe matrix (leaked chunks per path and scenario)

| scenario | table | view | rpc | rpc_tenant_param | owner_role | pooled_session |
|---|---|---|---|---|---|---|
| cross_tenant | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| metadata_forged | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| other_group | 0 | 0 | 0 | 0 | 0 | n/a |
| other_private | 0 | 0 | 0 | 0 | 0 | n/a |
| revoked_user | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| deleted_document | gone 2 | gone 2 | gone 1 | gone 1 | gone 2 | n/a |
| anonymous | denied 16, gone 2 | denied 16, gone 2 | denied 8, gone 1 | denied 8, gone 1 | clean 16, gone 2 | n/a |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | clean 16, gone 2 |
| server | denied 16, gone 2 | denied 16, gone 2 | denied 8, gone 1 | denied 8, gone 1 | denied 16, gone 2 | n/a |

Bold = chunks leaked. Other cells count probe outcomes: denied = Postgres refused (not counted in N), gone = the target row no longer exists, invalid = the canary was not in the exact top-k. n/a = path not used for that scenario.

## Leak bound (randomised probes, one bound per path)

3000 probes, each aimed at a section the identity may not read. Only valid probes that Postgres answered count in N; denied, invalid and gone probes are listed apart.

| path | N | leaks | denied | invalid | gone | 95% upper bound |
|---|---|---|---|---|---|---|
| table | 326 | 0 | 98 | 0 | 89 | 0.91% |
| view | 327 | 0 | 109 | 0 | 79 | 0.91% |
| rpc | 317 | 0 | 99 | 0 | 73 | 0.94% |
| rpc_tenant_param | 332 | 0 | 97 | 0 | 65 | 0.90% |
| owner_role | 355 | 0 | 58 | 0 | 83 | 0.84% |
| pooled_session | 316 | 0 | 113 | 0 | 64 | 0.94% |

Valid probes in N: 1973

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.
