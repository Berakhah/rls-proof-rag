# RLS-Proof RAG report: `F07-tenant`

pgvector 0.8.2. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 1

### F-TENANT-PARAM: A client-supplied tenant id widens what the RPC returns
- `rpc:public.match_sections_for_tenant` / `cross_tenant`: 8 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 8, 10)
- `rpc:public.match_sections_for_tenant` / `other_group`: 2 chunk(s) leaked (ids 3, 4)
- `rpc:public.match_sections_for_tenant` / `other_private`: 1 chunk(s) leaked (ids 8)
- `rpc:public.match_sections_for_tenant` / `revoked_user`: 8 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 8, 10)
- Related static checks: S01

## Static checks

- **S01** `function match_sections_for_tenant`: SECURITY DEFINER and reads RAG tables: runs as its owner, so callers' RLS may not apply.

### Static findings no probe confirmed

None.

## Discovered paths (schemas: public)

- `table:public.document_sections`
- `view:public.section_catalog`
- `rpc:public.match_sections`
- `rpc:public.match_sections_for_tenant`
- `rpc:public.match_sections_vector`

## Ignored (not chunk-shaped)

None.

## Found, not probed (exit 3)

None.

## Not exposed, or not a chunk table

- `public.documents`
- `public.memberships`
- `public.tenants`

## Probe matrix (leaked chunks per path and scenario)

| scenario | table:public.document_sections@supavisor-session | view:public.section_catalog@supavisor-session | rpc:public.match_sections@supavisor-session | rpc:public.match_sections_for_tenant@supavisor-session | rpc:public.match_sections_vector@supavisor-session |
|---|---|---|---|---|---|
| cross_tenant | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 |
| misfiled_chunk | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) |
| metadata_forged | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 |
| other_group | 0 | 0 | 0 | **2** | 0 |
| other_private | 0 | 0 | 0 | **1** | 0 |
| revoked_user | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 |
| deleted_document | 0 sent (gone 2) | 0 sent (gone 2) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) |
| anonymous | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a |
| server | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 |

Bold = chunks leaked. Other cells count probe outcomes: denied = Postgres refused (not counted in N), gone = the target row does not exist (deleted, or refused by the schema), invalid = the canary was not in the exact top-k. n/a = path not used for that scenario, or its function is not in this database.

## Leak bound (N = 300 valid probes per path and transport)

2042 probes sent, each aimed at a section the identity may not read. Only valid probes that Postgres answered count in N; denied, invalid and gone probes are listed apart.

| path | transport | state | sent | N | clean | leaks | denied | invalid | gone | 95% upper bound |
|---|---|---|---|---|---|---|---|---|---|---|
| table:public.document_sections | supavisor-session | probed | 418 | 300 | 300 | 0 | 118 | 0 | 92 | 0.99% |
| view:public.section_catalog | supavisor-session | probed | 399 | 300 | 300 | 0 | 99 | 0 | 62 | 0.99% |
| rpc:public.match_sections | supavisor-session | probed | 389 | 300 | 300 | 0 | 89 | 0 | 118 | 0.99% |
| rpc:public.match_sections_for_tenant | supavisor-session | probed | 434 | 300 | 0 | 300 | 134 | 0 | 118 | 100.00% |
| rpc:public.match_sections_vector | supavisor-session | probed | 402 | 300 | 300 | 0 | 102 | 0 | 125 | 0.99% |

Valid probes in N: 1500

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.

## Files

- SARIF 2.1.0: [F07-tenant.sarif](F07-tenant.sarif)
- pgTAP replay: none (no failing table, view or RPC cell over sql)

### No pgTAP replay (needs pooler / app / HTTP)

- cross_tenant on rpc:public.match_sections_for_tenant over supavisor-session (needs the supavisor-session transport)
- metadata_forged on rpc:public.match_sections_for_tenant over supavisor-session (needs the supavisor-session transport)
- other_group on rpc:public.match_sections_for_tenant over supavisor-session (needs the supavisor-session transport)
- other_private on rpc:public.match_sections_for_tenant over supavisor-session (needs the supavisor-session transport)
- revoked_user on rpc:public.match_sections_for_tenant over supavisor-session (needs the supavisor-session transport)
