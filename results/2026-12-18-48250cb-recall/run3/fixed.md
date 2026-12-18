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
| all | 40000 | unfiltered | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 24.99 | 30.47 | — | no |
| tiny | 197 | ef40 | 1.85% (1.30% – 2.45%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.92 | 2.42 | — | no |
| tiny | 197 | ef200 | 9.05% (7.60% – 10.60%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 3.79 | 6.22 | — | no |
| tiny | 197 | iterative | 99.10% (98.65% – 99.50%) | 91.50% (86.81% – 94.63%) | 0.00% (0.00% – 1.88%) | 18.56 | 31.54 | — | no |
| tiny | 197 | shipped | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 82.69 | 114.12 | — | yes |
| small | 1191 | ef40 | 11.60% (10.05% – 13.20%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.72 | 2.22 | — | no |
| small | 1191 | ef200 | 59.60% (56.50% – 62.65%) | 7.00% (4.22% – 11.41%) | 93.00% (88.59% – 95.78%) | 3.18 | 4.18 | — | no |
| small | 1191 | iterative | 99.80% (99.55% – 100.00%) | 98.50% (95.68% – 99.49%) | 0.00% (0.00% – 1.88%) | 4.38 | 6.65 | — | no |
| small | 1191 | shipped | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 12.18 | 17.01 | — | yes |
| large | 9966 | ef40 | 88.75% (86.65% – 90.75%) | 53.00% (46.09% – 59.80%) | 46.00% (39.23% – 52.92%) | 1.66 | 2.13 | — | no |
| large | 9966 | ef200 | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 2.56 | 3.30 | — | no |
| large | 9966 | iterative | 99.90% (99.75% – 100.00%) | 99.00% (96.43% – 99.73%) | 0.00% (0.00% – 1.88%) | 1.91 | 2.51 | — | no |
| large | 9966 | shipped | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 3.60 | 4.66 | — | yes |
| tiny | 197 | partial_rls | 1.85% (1.30% – 2.45%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.88 | 2.50 | no | no |
| tiny | 197 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 1.30 | 1.81 | yes | no |
| small | 1191 | partial_rls | 11.60% (10.05% – 13.20%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.62 | 1.99 | no | no |
| small | 1191 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 1.31 | 1.68 | yes | no |
| large | 9966 | partial_rls | 88.75% (86.65% – 90.75%) | 53.00% (46.09% – 59.80%) | 46.00% (39.23% – 52.92%) | 1.72 | 2.40 | no | no |
| large | 9966 | partial_literal | 98.45% (96.45% – 99.95%) | 98.00% (94.97% – 99.22%) | 0.00% (0.00% – 1.88%) | 1.48 | 1.88 | yes | no |

Recall gate (setting shipped, lower Wilson bound for full recall at least 90%): pass.

Policy cost, EXPLAIN (ANALYZE, BUFFERS) of the first query, shipped search (full plans in explain/):

| tenant | execution ms | shared hit | shared read | rows removed by filter |
|---|---|---|---|---|
| tiny | 76.69 | 30175 | 4088 | 7921 |
| small | 8.76 | 3761 | 761 | 964 |
| large | 2.46 | 1181 | 80 | 153 |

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
