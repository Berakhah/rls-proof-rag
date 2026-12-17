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

3224 probes sent, each aimed at a section the identity may not read. Only valid probes that Postgres answered count in N; denied, invalid and gone probes are listed apart.

| path | transport | state | sent | N | clean | leaks | denied | invalid | gone | 95% upper bound |
|---|---|---|---|---|---|---|---|---|---|---|
| table:public.document_sections | sql | probed | 418 | 300 | 300 | 0 | 118 | 0 | 92 | 0.99% |
| view:public.section_catalog | sql | probed | 399 | 300 | 300 | 0 | 99 | 0 | 62 | 0.99% |
| rpc:public.match_sections | sql | probed | 389 | 300 | 300 | 0 | 89 | 0 | 118 | 0.99% |
| rpc:public.match_sections_for_tenant | sql | probed | 434 | 300 | 300 | 0 | 134 | 0 | 118 | 0.99% |
| rpc:public.match_sections_vector | sql | probed | 402 | 300 | 300 | 0 | 102 | 0 | 125 | 0.99% |
| context | sql | probed | 405 | 300 | 300 | 0 | 105 | 0 | 128 | 0.99% |
| owner_role | sql | probed | 353 | 300 | 300 | 0 | 53 | 0 | 93 | 0.99% |
| pooled_session | sql | probed | 424 | 300 | 300 | 0 | 124 | 0 | 107 | 0.99% |

Valid probes in N: 2400

With 0 leaks the bound is exact: 1 - 0.05^(1/N). It bounds these probes on this schema; it does not prove the app can't leak.

## Recall under RLS (quality, not a leak)

40,000 rows, 200 queries per tenant, embedder fastembed, pgvector 1.0.0. recall@10 of each setting against an exact scan run as the same user: mean with a bootstrap 95% CI; full recall (the whole true top 10 returned) and short results with Wilson 95% CIs; latency over 5 timed passes after one warm-up. Raw rows: recall.jsonl. Table: recall.csv.

| tenant | rows | setting | mean recall@10 (95% CI) | full recall (95% CI) | short (95% CI) | p50 ms | p95 ms | partial index used | gated |
|---|---|---|---|---|---|---|---|---|---|
| all | 40000 | unfiltered | 96.90% (94.65% – 98.80%) | 92.00% (87.40% – 95.02%) | 0.00% (0.00% – 1.88%) | 1.90 | 16.61 | — | no |
| tiny | 197 | ef40 | 1.75% (1.20% – 2.35%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 2.07 | 3.35 | — | no |
| tiny | 197 | ef200 | 9.35% (7.90% – 10.90%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 3.80 | 6.34 | — | no |
| tiny | 197 | iterative | 96.60% (95.75% – 97.45%) | 73.00% (66.46% – 78.68%) | 0.00% (0.00% – 1.88%) | 16.44 | 41.79 | — | yes |
| small | 1191 | ef40 | 11.40% (9.85% – 12.95%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 2.12 | 13.26 | — | no |
| small | 1191 | ef200 | 59.20% (56.05% – 62.30%) | 7.00% (4.22% – 11.41%) | 93.00% (88.59% – 95.78%) | 3.63 | 7.01 | — | no |
| small | 1191 | iterative | 98.80% (97.85% – 99.50%) | 93.50% (89.20% – 96.16%) | 0.00% (0.00% – 1.88%) | 5.81 | 22.82 | — | yes |
| large | 9966 | ef40 | 86.25% (83.40% – 88.90%) | 48.50% (41.67% – 55.39%) | 47.00% (40.20% – 53.91%) | 2.05 | 15.97 | — | no |
| large | 9966 | ef200 | 98.40% (96.80% – 99.55%) | 94.00% (89.81% – 96.53%) | 0.00% (0.00% – 1.88%) | 2.81 | 17.22 | — | no |
| large | 9966 | iterative | 96.90% (94.70% – 98.75%) | 90.50% (85.64% – 93.83%) | 0.00% (0.00% – 1.88%) | 1.87 | 7.76 | — | yes |
| tiny | 197 | partial_rls | 1.75% (1.20% – 2.35%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 3.03 | 8.10 | no | no |
| tiny | 197 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 1.03 | 3.96 | yes | no |
| small | 1191 | partial_rls | 11.40% (9.85% – 12.95%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.79 | 4.45 | no | no |
| small | 1191 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 0.99 | 3.53 | yes | no |
| large | 9966 | partial_rls | 86.25% (83.40% – 88.90%) | 48.50% (41.67% – 55.39%) | 47.00% (40.20% – 53.91%) | 2.12 | 17.81 | no | no |
| large | 9966 | partial_literal | 96.50% (93.65% – 98.95%) | 96.00% (92.31% – 97.96%) | 0.00% (0.00% – 1.88%) | 1.36 | 3.87 | yes | no |

Recall gate (setting iterative, lower Wilson bound for full recall at least 90%): FAIL for tiny, small, large (exit 2).

Policy cost, EXPLAIN (ANALYZE, BUFFERS) of the first query, setting iterative (full plans in explain/):

| tenant | execution ms | shared hit | shared read | rows removed by filter |
|---|---|---|---|---|
| tiny | 16.51 | 4913 | 1038 | 1638 |
| small | 2.49 | 1349 | 179 | 325 |
| large | 1.79 | 708 | 0 | 62 |

Short results from match_sections_for_tenant (filters by tenant after fusion):

| tenant | short / queries | rate (95% CI) |
|---|---|---|
| tiny | 0 / 200 | 0.00% (0.00% – 1.88%) |
| small | 0 / 200 | 0.00% (0.00% – 1.88%) |
| large | 0 / 200 | 0.00% (0.00% – 1.88%) |
