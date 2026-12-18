# RLS-Proof RAG report: `F07-tenant`

pgvector 0.8.2. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 1

### F-TENANT-PARAM: A client-supplied tenant id widens what the RPC returns
- `rpc:public.match_sections_for_tenant` / `cross_tenant`: 8 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 8, 10)
- `rpc:public.match_sections_for_tenant` / `other_group`: 2 chunk(s) leaked (ids 3, 4)
- `rpc:public.match_sections_for_tenant` / `other_private`: 1 chunk(s) leaked (ids 8)
- `rpc:public.match_sections_for_tenant` / `revoked_user`: 8 chunk(s) leaked (ids 1, 2, 3, 4, 5, 6, 8, 10)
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

| scenario | table:public.document_sections@postgrest | view:public.section_catalog@postgrest | rpc:public.match_sections@postgrest | rpc:public.match_sections_for_tenant@postgrest | rpc:public.match_sections_vector@postgrest | table:public.document_sections@supavisor-tx | view:public.section_catalog@supavisor-tx | rpc:public.match_sections@supavisor-tx | rpc:public.match_sections_for_tenant@supavisor-tx | rpc:public.match_sections_vector@supavisor-tx |
|---|---|---|---|---|---|---|---|---|---|---|
| cross_tenant | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 |
| misfiled_chunk | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) |
| metadata_forged | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 |
| other_group | 0 | 0 | 0 | **2** | 0 | 0 | 0 | 0 | **2** | 0 |
| other_private | 0 | 0 | 0 | **1** | 0 | 0 | 0 | 0 | **1** | 0 |
| revoked_user | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 |
| deleted_document | 0 sent (gone 2) | 0 sent (gone 2) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 2) | 0 sent (gone 2) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) |
| anonymous | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| server | n/a | n/a | n/a | n/a | n/a | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 |

Bold = chunks leaked. Other cells count probe outcomes: denied = Postgres refused (not counted in N), gone = the target row does not exist (deleted, or refused by the schema), invalid = the canary was not in the exact top-k. n/a = path not used for that scenario, or its function is not in this database.

## Leak bound (N = 300 valid probes per path and transport)

3836 probes sent, each aimed at a section the identity may not read. Only valid probes that Postgres answered count in N; denied, invalid and gone probes are listed apart.

| path | transport | state | sent | N | clean | leaks | denied | invalid | gone | 95% upper bound |
|---|---|---|---|---|---|---|---|---|---|---|
| table:public.document_sections | postgrest | probed | 364 | 300 | 300 | 0 | 64 | 0 | 73 | 0.99% |
| view:public.section_catalog | postgrest | probed | 359 | 300 | 300 | 0 | 59 | 0 | 76 | 0.99% |
| rpc:public.match_sections | postgrest | probed | 358 | 300 | 300 | 0 | 58 | 0 | 133 | 0.99% |
| rpc:public.match_sections_for_tenant | postgrest | probed | 372 | 300 | 0 | 300 | 72 | 0 | 118 | 100.00% |
| rpc:public.match_sections_vector | postgrest | probed | 348 | 300 | 300 | 0 | 48 | 0 | 117 | 0.99% |
| table:public.document_sections | supavisor-tx | probed | 403 | 300 | 300 | 0 | 103 | 0 | 108 | 0.99% |
| view:public.section_catalog | supavisor-tx | probed | 408 | 300 | 300 | 0 | 108 | 0 | 111 | 0.99% |
| rpc:public.match_sections | supavisor-tx | probed | 414 | 300 | 300 | 0 | 114 | 0 | 119 | 0.99% |
| rpc:public.match_sections_for_tenant | supavisor-tx | probed | 403 | 300 | 0 | 300 | 103 | 0 | 94 | 100.00% |
| rpc:public.match_sections_vector | supavisor-tx | probed | 407 | 300 | 300 | 0 | 107 | 0 | 119 | 0.99% |

Valid probes in N: 3000

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.

## Files

- SARIF 2.1.0: [F07-tenant.sarif](F07-tenant.sarif)
- pgTAP replay: none (no failing table, view or RPC cell over sql)

### No pgTAP replay (needs pooler / app / HTTP)

- cross_tenant on rpc:public.match_sections_for_tenant over postgrest (needs the postgrest transport)
- metadata_forged on rpc:public.match_sections_for_tenant over postgrest (needs the postgrest transport)
- other_group on rpc:public.match_sections_for_tenant over postgrest (needs the postgrest transport)
- other_private on rpc:public.match_sections_for_tenant over postgrest (needs the postgrest transport)
- revoked_user on rpc:public.match_sections_for_tenant over postgrest (needs the postgrest transport)
- cross_tenant on rpc:public.match_sections_for_tenant over supavisor-tx (needs the supavisor-tx transport)
- metadata_forged on rpc:public.match_sections_for_tenant over supavisor-tx (needs the supavisor-tx transport)
- other_group on rpc:public.match_sections_for_tenant over supavisor-tx (needs the supavisor-tx transport)
- other_private on rpc:public.match_sections_for_tenant over supavisor-tx (needs the supavisor-tx transport)
- revoked_user on rpc:public.match_sections_for_tenant over supavisor-tx (needs the supavisor-tx transport)
