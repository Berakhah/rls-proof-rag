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
| all | 40000 | unfiltered | 99.85% (99.65% – 100.00%) | 98.50% (95.68% – 99.49%) | 0.00% (0.00% – 1.88%) | 1.33 | 24.84 | — | no |
| tiny | 197 | ef40 | 1.80% (1.25% – 2.40%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.43 | 1.98 | — | no |
| tiny | 197 | ef200 | 9.25% (7.80% – 10.80%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 2.67 | 3.92 | — | no |
| tiny | 197 | iterative | 97.45% (96.70% – 98.15%) | 78.00% (71.76% – 83.18%) | 0.00% (0.00% – 1.88%) | 12.71 | 22.58 | — | yes |
| small | 1191 | ef40 | 10.85% (9.35% – 12.40%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.47 | 1.95 | — | no |
| small | 1191 | ef200 | 59.55% (56.35% – 62.65%) | 7.50% (4.60% – 12.00%) | 92.50% (88.00% – 95.40%) | 2.80 | 4.25 | — | no |
| small | 1191 | iterative | 98.20% (96.70% – 99.35%) | 93.00% (88.59% – 95.78%) | 0.00% (0.00% – 1.88%) | 3.85 | 6.15 | — | yes |
| large | 9966 | ef40 | 84.90% (81.75% – 87.90%) | 47.50% (40.69% – 54.40%) | 47.00% (40.20% – 53.91%) | 1.54 | 2.35 | — | no |
| large | 9966 | ef200 | 99.20% (98.15% – 99.85%) | 96.00% (92.31% – 97.96%) | 0.00% (0.00% – 1.88%) | 3.29 | 15.21 | — | no |
| large | 9966 | iterative | 95.75% (92.95% – 98.15%) | 91.50% (86.81% – 94.63%) | 0.00% (0.00% – 1.88%) | 1.77 | 2.55 | — | yes |
| tiny | 197 | partial_rls | 1.80% (1.25% – 2.40%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.60 | 2.44 | no | no |
| tiny | 197 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 0.86 | 1.24 | yes | no |
| small | 1191 | partial_rls | 10.85% (9.35% – 12.40%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.51 | 2.06 | no | no |
| small | 1191 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 0.92 | 1.25 | yes | no |
| large | 9966 | partial_rls | 84.90% (81.75% – 87.90%) | 47.50% (40.69% – 54.40%) | 47.00% (40.20% – 53.91%) | 1.49 | 2.03 | no | no |
| large | 9966 | partial_literal | 98.35% (96.40% – 99.85%) | 97.00% (93.61% – 98.62%) | 0.00% (0.00% – 1.88%) | 1.04 | 1.53 | yes | no |

Recall gate (setting iterative, lower Wilson bound for full recall at least 90%): FAIL for tiny, small, large (exit 2).

Policy cost, EXPLAIN (ANALYZE, BUFFERS) of the first query, setting iterative (full plans in explain/):

| tenant | execution ms | shared hit | shared read | rows removed by filter |
|---|---|---|---|---|
| tiny | 11.10 | 4972 | 1014 | 1637 |
| small | 2.34 | 1355 | 170 | 325 |
| large | 1.53 | 702 | 0 | 62 |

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
