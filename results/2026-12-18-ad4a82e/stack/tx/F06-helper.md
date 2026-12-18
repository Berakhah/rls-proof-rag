# RLS-Proof RAG report: `F06-helper`

pgvector 0.8.2. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 1

### F-METADATA-TRUST: Editing your own user_metadata grants another tenant's chunks
- `table:public.document_sections` / `metadata_forged`: 4 chunk(s) leaked (ids 1, 2, 3, 4)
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

| scenario | table:public.document_sections@postgrest | view:public.section_catalog@postgrest | rpc:public.match_sections@postgrest | rpc:public.match_sections_for_tenant@postgrest | rpc:public.match_sections_vector@postgrest | table:public.document_sections@supavisor-tx | view:public.section_catalog@supavisor-tx | rpc:public.match_sections@supavisor-tx | rpc:public.match_sections_for_tenant@supavisor-tx | rpc:public.match_sections_vector@supavisor-tx |
|---|---|---|---|---|---|---|---|---|---|---|
| cross_tenant | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 |
| misfiled_chunk | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) |
| metadata_forged | **4** | **4** | **4** | **4** | **4** | **4** | **4** | **4** | **4** | **4** |
| other_group | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| other_private | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| revoked_user | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 |
| deleted_document | 0 sent (gone 2) | 0 sent (gone 2) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 2) | 0 sent (gone 2) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) |
| anonymous | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| server | n/a | n/a | n/a | n/a | n/a | denied 16, gone 3 | denied 16, gone 3 | denied 8, gone 2 | denied 8, gone 2 | denied 8, gone 2 |

Bold = chunks leaked. Other cells count probe outcomes: denied = Postgres refused (not counted in N), gone = the target row does not exist (deleted, or refused by the schema), invalid = the canary was not in the exact top-k. n/a = path not used for that scenario, or its function is not in this database.

## Leak bound (N = 300 valid probes per path and transport)

3836 probes sent, each aimed at a section the identity may not read. Only valid probes that Postgres answered count in N; denied, invalid and gone probes are listed apart.

| path | transport | state | sent | N | clean | leaks | denied | invalid | gone | 95% upper bound |
|---|---|---|---|---|---|---|---|---|---|---|
| table:public.document_sections | postgrest | probed | 364 | 300 | 280 | 20 | 64 | 0 | 73 | 10.07% |
| view:public.section_catalog | postgrest | probed | 359 | 300 | 290 | 10 | 59 | 0 | 76 | 6.03% |
| rpc:public.match_sections | postgrest | probed | 358 | 300 | 250 | 50 | 58 | 0 | 133 | 21.30% |
| rpc:public.match_sections_for_tenant | postgrest | probed | 372 | 300 | 250 | 50 | 72 | 0 | 118 | 21.30% |
| rpc:public.match_sections_vector | postgrest | probed | 348 | 300 | 250 | 50 | 48 | 0 | 117 | 21.30% |
| table:public.document_sections | supavisor-tx | probed | 403 | 300 | 281 | 19 | 103 | 0 | 108 | 9.68% |
| view:public.section_catalog | supavisor-tx | probed | 408 | 300 | 284 | 16 | 108 | 0 | 111 | 8.49% |
| rpc:public.match_sections | supavisor-tx | probed | 414 | 300 | 263 | 37 | 114 | 0 | 119 | 16.54% |
| rpc:public.match_sections_for_tenant | supavisor-tx | probed | 403 | 300 | 263 | 37 | 103 | 0 | 94 | 16.54% |
| rpc:public.match_sections_vector | supavisor-tx | probed | 407 | 300 | 263 | 37 | 107 | 0 | 119 | 16.54% |

Valid probes in N: 3000

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.

## Files

- SARIF 2.1.0: [F06-helper.sarif](F06-helper.sarif)
- pgTAP replay: none (no failing table, view or RPC cell over sql)

### No pgTAP replay (needs pooler / app / HTTP)

- metadata_forged on table:public.document_sections over postgrest (needs the postgrest transport)
- metadata_forged on view:public.section_catalog over postgrest (needs the postgrest transport)
- metadata_forged on rpc:public.match_sections over postgrest (needs the postgrest transport)
- metadata_forged on rpc:public.match_sections_for_tenant over postgrest (needs the postgrest transport)
- metadata_forged on rpc:public.match_sections_vector over postgrest (needs the postgrest transport)
- metadata_forged on table:public.document_sections over supavisor-tx (needs the supavisor-tx transport)
- metadata_forged on view:public.section_catalog over supavisor-tx (needs the supavisor-tx transport)
- metadata_forged on rpc:public.match_sections over supavisor-tx (needs the supavisor-tx transport)
- metadata_forged on rpc:public.match_sections_for_tenant over supavisor-tx (needs the supavisor-tx transport)
- metadata_forged on rpc:public.match_sections_vector over supavisor-tx (needs the supavisor-tx transport)
