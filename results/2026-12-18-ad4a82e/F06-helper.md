# RLS-Proof RAG report: `F06-helper`

pgvector 1.0.0. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 1

### F-METADATA-TRUST: Editing your own user_metadata grants another tenant's chunks
- `table:public.document_sections` / `metadata_forged`: 4 chunk(s) leaked (ids 1, 2, 3, 4)
- Related static checks: S05

## Static checks

All static checks pass.

### Static findings no probe confirmed

None.

## Discovered paths (schemas: public)

- `table:public.document_sections`
- `view:public.section_catalog`
- `rpc:public.match_sections`
- `rpc:public.match_sections_for_tenant`
- `rpc:public.match_sections_vector`

## Ignored (not chunk-shaped)

- `public.f06_tenant`

## Found, not probed (exit 3)

None.

## Not exposed, or not a chunk table

- `public.documents`
- `public.memberships`
- `public.tenants`

## Probe matrix (leaked chunks per path and scenario)

| scenario | table:public.document_sections | view:public.section_catalog | rpc:public.match_sections | rpc:public.match_sections_for_tenant | rpc:public.match_sections_vector | context | owner_role | pooled_session |
|---|---|---|---|---|---|---|---|---|
| cross_tenant | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| misfiled_chunk | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | n/a |
| metadata_forged | **4** | **4** | **4** | **4** | **4** | **4** | **4** | n/a |
| other_group | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a |
| other_private | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a |
| revoked_user | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| deleted_document | 0 sent (gone 2) | 0 sent (gone 2) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 2) | n/a |
| anonymous | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | clean 16, gone 3 | n/a |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | n/a | n/a | clean 16, gone 3 |
| server | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 16, gone 3 | n/a |

Bold = chunks leaked. Other cells count probe outcomes: denied = Postgres refused (not counted in N), gone = the target row does not exist (deleted, or refused by the schema), invalid = the canary was not in the exact top-k. n/a = path not used for that scenario, or its function is not in this database.

## Leak bound (N = 300 valid probes per path and transport)

3319 probes sent, each aimed at a section the identity may not read. Only valid probes that Postgres answered count in N; denied, invalid and gone probes are listed apart.

| path | transport | state | sent | N | clean | leaks | denied | invalid | gone | 95% upper bound |
|---|---|---|---|---|---|---|---|---|---|---|
| table:public.document_sections | sql | probed | 418 | 300 | 282 | 18 | 118 | 0 | 92 | 9.28% |
| view:public.section_catalog | sql | probed | 399 | 300 | 293 | 7 | 99 | 0 | 62 | 4.74% |
| rpc:public.match_sections | sql | probed | 389 | 300 | 263 | 37 | 89 | 0 | 118 | 16.54% |
| rpc:public.match_sections_for_tenant | sql | probed | 434 | 300 | 263 | 37 | 134 | 0 | 118 | 16.54% |
| rpc:public.match_sections_vector | sql | probed | 402 | 300 | 263 | 37 | 102 | 0 | 125 | 16.54% |
| context | sql | probed | 496 | 300 | 263 | 37 | 196 | 0 | 158 | 16.54% |
| owner_role | sql | probed | 357 | 300 | 285 | 15 | 57 | 0 | 97 | 8.08% |
| pooled_session | sql | probed | 424 | 300 | 288 | 12 | 124 | 0 | 106 | 6.86% |

Valid probes in N: 2400

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.

## Files

- SARIF 2.1.0: [F06-helper.sarif](F06-helper.sarif)
- pgTAP replay: [replay/F06-helper/F-METADATA-TRUST-1.sql](replay/F06-helper/F-METADATA-TRUST-1.sql)
- pgTAP replay: [replay/F06-helper/F-VIEW-BYPASS-1.sql](replay/F06-helper/F-VIEW-BYPASS-1.sql)
- pgTAP replay: [replay/F06-helper/F-RPC-BYPASS-1.sql](replay/F06-helper/F-RPC-BYPASS-1.sql)
- pgTAP replay: [replay/F06-helper/F-TENANT-PARAM-1.sql](replay/F06-helper/F-TENANT-PARAM-1.sql)
- pgTAP replay: [replay/F06-helper/F-RPC-BYPASS-2.sql](replay/F06-helper/F-RPC-BYPASS-2.sql)

### No pgTAP replay (needs pooler / app / HTTP)

- metadata_forged on context over sql (needs the app's answer step)
- metadata_forged on owner_role over sql (needs the verifier's owner role)
