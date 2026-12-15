# RLS-Proof RAG report: `F06-helper`

pgvector 1.0.0. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 1

### F-METADATA-TRUST: Editing your own user_metadata grants another tenant's chunks
- `table` / `metadata_forged`: 4 chunk(s) leaked (ids 1, 2, 3, 4)
- Related static checks: S05

## Static checks

All static checks pass.

### Static findings no probe confirmed

None.

## Probe matrix (leaked chunks per path and scenario)

| scenario | table | view | rpc | rpc_tenant_param | owner_role | pooled_session |
|---|---|---|---|---|---|---|
| cross_tenant | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| metadata_forged | **4** | **4** | **4** | **4** | **4** | n/a |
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
| table | 310 | 0 | 143 | 0 | 66 | 0.96% |
| view | 277 | 0 | 154 | 0 | 65 | 1.08% |
| rpc | 306 | 0 | 146 | 0 | 62 | 0.97% |
| rpc_tenant_param | 283 | 0 | 154 | 0 | 58 | 1.05% |
| owner_role | 319 | 0 | 70 | 0 | 78 | 0.93% |
| pooled_session | 296 | 0 | 141 | 0 | 72 | 1.01% |

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.
