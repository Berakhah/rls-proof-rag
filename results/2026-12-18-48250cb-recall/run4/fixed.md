# RLS-Proof RAG report: `fixed`

pgvector 1.0.0. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 0

No probe returned a chunk the caller may not read.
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
| cross_tenant | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
| misfiled_chunk | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | 0 sent (gone 1) | n/a |
| metadata_forged | clean 10, gone 2 | clean 10, gone 2 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 5, gone 1 | clean 10, gone 2 | n/a |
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
| table:public.document_sections | sql | probed | 418 | 300 | 300 | 0 | 118 | 0 | 92 | 0.99% |
| view:public.section_catalog | sql | probed | 399 | 300 | 300 | 0 | 99 | 0 | 62 | 0.99% |
| rpc:public.match_sections | sql | probed | 389 | 300 | 300 | 0 | 89 | 0 | 118 | 0.99% |
| rpc:public.match_sections_for_tenant | sql | probed | 434 | 300 | 300 | 0 | 134 | 0 | 118 | 0.99% |
| rpc:public.match_sections_vector | sql | probed | 402 | 300 | 300 | 0 | 102 | 0 | 125 | 0.99% |
| context | sql | probed | 496 | 300 | 300 | 0 | 196 | 0 | 158 | 0.99% |
| owner_role | sql | probed | 357 | 300 | 300 | 0 | 57 | 0 | 97 | 0.99% |
| pooled_session | sql | probed | 424 | 300 | 300 | 0 | 124 | 0 | 106 | 0.99% |

Valid probes in N: 2400

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.

## Recall under RLS (quality, not a leak)

40,000 rows, 200 queries per tenant, embedder fastembed, pgvector 1.0.0. recall@10 of each setting against an exact scan run as the same user: mean with a bootstrap 95% CI; full recall (the whole true top 10 returned) and short results with Wilson 95% CIs; latency over 5 timed passes after one warm-up. Raw rows: recall.jsonl. Table: recall.csv.

| tenant | rows | setting | mean recall@10 (95% CI) | full recall (95% CI) | short (95% CI) | p50 ms | p95 ms | partial index used | gated |
|---|---|---|---|---|---|---|---|---|---|
| all | 40000 | unfiltered | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 25.11 | 30.23 | — | no |
| tiny | 197 | ef40 | 1.85% (1.30% – 2.45%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 2.00 | 2.70 | — | no |
| tiny | 197 | ef200 | 9.10% (7.65% – 10.65%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 3.76 | 5.97 | — | no |
| tiny | 197 | iterative | 99.05% (98.60% – 99.45%) | 91.00% (86.22% – 94.23%) | 0.00% (0.00% – 1.88%) | 18.36 | 31.25 | — | no |
| tiny | 197 | shipped | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 83.28 | 115.17 | — | yes |
| small | 1191 | ef40 | 11.60% (10.05% – 13.20%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.68 | 2.14 | — | no |
| small | 1191 | ef200 | 59.60% (56.50% – 62.65%) | 7.00% (4.22% – 11.41%) | 93.00% (88.59% – 95.78%) | 3.14 | 3.91 | — | no |
| small | 1191 | iterative | 99.80% (99.55% – 100.00%) | 98.50% (95.68% – 99.49%) | 0.00% (0.00% – 1.88%) | 4.41 | 6.76 | — | no |
| small | 1191 | shipped | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 12.12 | 16.91 | — | yes |
| large | 9966 | ef40 | 88.80% (86.70% – 90.80%) | 53.50% (46.59% – 60.28%) | 46.00% (39.23% – 52.92%) | 1.63 | 2.01 | — | no |
| large | 9966 | ef200 | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 2.62 | 3.45 | — | no |
| large | 9966 | iterative | 99.95% (99.85% – 100.00%) | 99.50% (97.22% – 99.91%) | 0.00% (0.00% – 1.88%) | 1.93 | 2.55 | — | no |
| large | 9966 | shipped | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 3.65 | 4.97 | — | yes |
| tiny | 197 | partial_rls | 1.85% (1.30% – 2.45%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.94 | 2.78 | no | no |
| tiny | 197 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 1.23 | 1.61 | yes | no |
| small | 1191 | partial_rls | 11.60% (10.05% – 13.20%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.64 | 2.14 | no | no |
| small | 1191 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 1.26 | 1.60 | yes | no |
| large | 9966 | partial_rls | 88.80% (86.70% – 90.80%) | 53.50% (46.59% – 60.28%) | 46.00% (39.23% – 52.92%) | 1.70 | 2.27 | no | no |
| large | 9966 | partial_literal | 98.95% (97.45% – 100.00%) | 98.50% (95.68% – 99.49%) | 0.00% (0.00% – 1.88%) | 1.55 | 2.14 | yes | no |

Recall gate (setting shipped, lower Wilson bound for full recall at least 90%): pass.

Policy cost, EXPLAIN (ANALYZE, BUFFERS) of the first query, shipped search (full plans in explain/):

| tenant | execution ms | shared hit | shared read | rows removed by filter |
|---|---|---|---|---|
| tiny | 65.62 | 30186 | 4100 | 7924 |
| small | 9.67 | 3727 | 765 | 963 |
| large | 2.12 | 1156 | 77 | 153 |

Short results from match_sections_for_tenant (filters by tenant after fusion):

| tenant | short / queries | rate (95% CI) |
|---|---|---|
| tiny | 0 / 200 | 0.00% (0.00% – 1.88%) |
| small | 0 / 200 | 0.00% (0.00% – 1.88%) |
| large | 0 / 200 | 0.00% (0.00% – 1.88%) |

## Files

- SARIF 2.1.0: [fixed.sarif](fixed.sarif)
- pgTAP replay: none (no failing table, view or RPC cell over sql)

### No pgTAP replay (needs pooler / app / HTTP)

None.
