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
| all | 40000 | unfiltered | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 1.39 | 21.89 | — | no |
| tiny | 197 | ef40 | 1.80% (1.25% – 2.40%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.61 | 2.67 | — | no |
| tiny | 197 | ef200 | 9.30% (7.85% – 10.80%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 2.68 | 4.53 | — | no |
| tiny | 197 | iterative | 95.80% (94.85% – 96.70%) | 67.00% (60.22% – 73.14%) | 0.00% (0.00% – 1.88%) | 12.88 | 23.13 | — | yes |
| small | 1191 | ef40 | 10.80% (9.25% – 12.40%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.65 | 2.56 | — | no |
| small | 1191 | ef200 | 59.05% (55.90% – 62.20%) | 6.00% (3.47% – 10.19%) | 92.50% (88.00% – 95.40%) | 3.33 | 5.77 | — | no |
| small | 1191 | iterative | 96.95% (95.05% – 98.50%) | 89.50% (84.48% – 93.03%) | 0.00% (0.00% – 1.88%) | 4.16 | 7.38 | — | yes |
| large | 9966 | ef40 | 84.30% (81.00% – 87.45%) | 46.50% (39.72% – 53.41%) | 46.50% (39.72% – 53.41%) | 1.55 | 2.24 | — | no |
| large | 9966 | ef200 | 98.60% (97.10% – 99.65%) | 94.50% (90.42% – 96.90%) | 0.00% (0.00% – 1.88%) | 2.15 | 3.39 | — | no |
| large | 9966 | iterative | 94.40% (91.25% – 97.15%) | 88.50% (83.34% – 92.21%) | 0.00% (0.00% – 1.88%) | 1.64 | 2.46 | — | yes |
| tiny | 197 | partial_rls | 1.80% (1.25% – 2.40%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.75 | 3.13 | no | no |
| tiny | 197 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 0.86 | 1.51 | yes | no |
| small | 1191 | partial_rls | 10.80% (9.25% – 12.40%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.51 | 2.10 | no | no |
| small | 1191 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 0.93 | 1.29 | yes | no |
| large | 9966 | partial_rls | 84.30% (81.00% – 87.45%) | 46.50% (39.72% – 53.41%) | 46.50% (39.72% – 53.41%) | 1.52 | 2.07 | no | no |
| large | 9966 | partial_literal | 98.45% (96.50% – 99.95%) | 98.00% (94.97% – 99.22%) | 0.00% (0.00% – 1.88%) | 1.08 | 1.74 | yes | no |

Recall gate (setting iterative, lower Wilson bound for full recall at least 90%): FAIL for tiny, small, large (exit 2).

Policy cost, EXPLAIN (ANALYZE, BUFFERS) of the first query, setting iterative (full plans in explain/):

| tenant | execution ms | shared hit | shared read | rows removed by filter |
|---|---|---|---|---|
| tiny | 10.24 | 4963 | 1015 | 1634 |
| small | 2.56 | 1401 | 168 | 324 |
| large | 0.87 | 738 | 0 | 62 |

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
