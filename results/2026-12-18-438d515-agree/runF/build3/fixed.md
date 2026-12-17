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
| all | 40000 | unfiltered | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 1.72 | 20.91 | — | no |
| tiny | 197 | ef40 | 1.65% (1.15% – 2.20%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.52 | 2.16 | — | no |
| tiny | 197 | ef200 | 8.90% (7.50% – 10.35%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 2.92 | 4.04 | — | no |
| tiny | 197 | iterative | 95.90% (95.00% – 96.80%) | 66.50% (59.70% – 72.68%) | 0.00% (0.00% – 1.88%) | 12.09 | 21.96 | — | yes |
| small | 1191 | ef40 | 11.55% (10.00% – 13.10%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.54 | 2.14 | — | no |
| small | 1191 | ef200 | 59.65% (56.60% – 62.65%) | 6.50% (3.84% – 10.80%) | 93.50% (89.20% – 96.16%) | 2.48 | 3.66 | — | no |
| small | 1191 | iterative | 99.15% (98.45% – 99.70%) | 94.50% (90.42% – 96.90%) | 0.00% (0.00% – 1.88%) | 3.60 | 6.31 | — | yes |
| large | 9966 | ef40 | 87.65% (85.15% – 89.90%) | 52.00% (45.10% – 58.82%) | 46.00% (39.23% – 52.92%) | 1.50 | 2.13 | — | no |
| large | 9966 | ef200 | 99.65% (99.25% – 99.95%) | 97.50% (94.28% – 98.93%) | 0.00% (0.00% – 1.88%) | 2.13 | 2.99 | — | no |
| large | 9966 | iterative | 98.55% (96.95% – 99.70%) | 95.50% (91.67% – 97.61%) | 0.00% (0.00% – 1.88%) | 1.55 | 2.01 | — | yes |
| tiny | 197 | partial_rls | 1.65% (1.15% – 2.20%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.74 | 2.99 | no | no |
| tiny | 197 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 0.90 | 1.35 | yes | no |
| small | 1191 | partial_rls | 11.55% (10.00% – 13.10%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.45 | 2.24 | no | no |
| small | 1191 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 0.92 | 1.52 | yes | no |
| large | 9966 | partial_rls | 87.65% (85.15% – 89.90%) | 52.00% (45.10% – 58.82%) | 46.00% (39.23% – 52.92%) | 1.51 | 2.02 | no | no |
| large | 9966 | partial_literal | 97.50% (95.00% – 99.50%) | 97.50% (94.28% – 98.93%) | 0.00% (0.00% – 1.88%) | 1.02 | 1.60 | yes | no |

Recall gate (setting iterative, lower Wilson bound for full recall at least 90%): FAIL for tiny (exit 2).

Policy cost, EXPLAIN (ANALYZE, BUFFERS) of the first query, setting iterative (full plans in explain/):

| tenant | execution ms | shared hit | shared read | rows removed by filter |
|---|---|---|---|---|
| tiny | 8.50 | 4978 | 994 | 1637 |
| small | 1.85 | 1367 | 167 | 325 |
| large | 0.71 | 712 | 0 | 62 |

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
