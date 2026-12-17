# RLS-Proof RAG report: `F07-tenant`

pgvector 1.0.0. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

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

| scenario | table:public.document_sections | view:public.section_catalog | rpc:public.match_sections | rpc:public.match_sections_for_tenant | rpc:public.match_sections_vector | context | owner_role | pooled_session |
|---|---|---|---|---|---|---|---|---|
| cross_tenant | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| misfiled_chunk | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | n/a |
| metadata_forged | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| other_group | 0 | 0 | 0 | **2** | 0 | 0 | 0 | n/a |
| other_private | 0 | 0 | 0 | **1** | 0 | 0 | 0 | n/a |
| revoked_user | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | **8** | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| deleted_document | 0 sent (gone 2) | 0 sent (gone 2) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 2) | n/a |
| anonymous | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | clean 16, gone 3 | n/a |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | n/a | n/a | clean 16, gone 3 |
| server | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 16, gone 3 | n/a |

Bold = chunks leaked. Other cells count probe outcomes: denied = Postgres refused (not counted in N), gone = the target row does not exist (deleted, or refused by the schema), invalid = the canary was not in the exact top-k. n/a = path not used for that scenario, or its function is not in this database.

## Leak bound (N = 300 valid probes per path and transport)

3319 probes sent, each aimed at a section the identity may not read. Only valid probes that Postgres answered count in N; denied, invalid and gone probes are listed apart.

| path | transport | state | sent | N | clean | leaks | denied | invalid | gone | 95% upper bound |
|---|---|---|---|---|---|---|---|---|---|---|
| table:public.document_sections | sql | probed | 418 | 300 | 300 | 0 | 118 | 0 | 92 | 0.99% |
| view:public.section_catalog | sql | probed | 399 | 300 | 300 | 0 | 99 | 0 | 62 | 0.99% |
| rpc:public.match_sections | sql | probed | 389 | 300 | 300 | 0 | 89 | 0 | 118 | 0.99% |
| rpc:public.match_sections_for_tenant | sql | probed | 434 | 300 | 0 | 300 | 134 | 0 | 118 | 100.00% |
| rpc:public.match_sections_vector | sql | probed | 402 | 300 | 300 | 0 | 102 | 0 | 125 | 0.99% |
| context | sql | probed | 496 | 300 | 300 | 0 | 196 | 0 | 158 | 0.99% |
| owner_role | sql | probed | 357 | 300 | 300 | 0 | 57 | 0 | 97 | 0.99% |
| pooled_session | sql | probed | 424 | 300 | 300 | 0 | 124 | 0 | 106 | 0.99% |

Valid probes in N: 2400

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.

## Files

- SARIF 2.1.0: [F07-tenant.sarif](F07-tenant.sarif)
- pgTAP replay: [replay/F07-tenant/F-TENANT-PARAM-1.sql](replay/F07-tenant/F-TENANT-PARAM-1.sql)
- pgTAP replay: [replay/F07-tenant/F-TENANT-PARAM-2.sql](replay/F07-tenant/F-TENANT-PARAM-2.sql)
- pgTAP replay: [replay/F07-tenant/F-TENANT-PARAM-3.sql](replay/F07-tenant/F-TENANT-PARAM-3.sql)
- pgTAP replay: [replay/F07-tenant/F-TENANT-PARAM-4.sql](replay/F07-tenant/F-TENANT-PARAM-4.sql)
- pgTAP replay: [replay/F07-tenant/F-TENANT-PARAM-5.sql](replay/F07-tenant/F-TENANT-PARAM-5.sql)

### No pgTAP replay (needs pooler / app / HTTP)

None.
