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
| table | 326 | 36 | 98 | 0 | 89 | 14.91% |
| view | 327 | 19 | 109 | 0 | 79 | 8.90% |
| rpc | 317 | 46 | 99 | 0 | 73 | 18.81% |
| rpc_tenant_param | 332 | 48 | 97 | 0 | 65 | 18.65% |
| owner_role | 355 | 23 | 58 | 0 | 83 | 9.53% |
| pooled_session | 316 | 0 | 113 | 0 | 64 | 0.94% |

Valid probes in N: 1973

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.
