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
| all | 40000 | unfiltered | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 1.68 | 23.74 | — | no |
| tiny | 197 | ef40 | 1.75% (1.20% – 2.35%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.30 | 1.99 | — | no |
| tiny | 197 | ef200 | 8.90% (7.50% – 10.45%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 2.17 | 2.92 | — | no |
| tiny | 197 | iterative | 95.55% (94.65% – 96.45%) | 64.50% (57.65% – 70.80%) | 0.00% (0.00% – 1.88%) | 10.80 | 18.95 | — | yes |
| small | 1191 | ef40 | 11.45% (9.90% – 13.00%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.20 | 1.49 | — | no |
| small | 1191 | ef200 | 58.90% (55.75% – 62.00%) | 6.50% (3.84% – 10.80%) | 93.00% (88.59% – 95.78%) | 2.08 | 2.74 | — | no |
| small | 1191 | iterative | 97.25% (95.40% – 98.75%) | 88.50% (83.34% – 92.21%) | 0.00% (0.00% – 1.88%) | 2.92 | 4.24 | — | yes |
| large | 9966 | ef40 | 86.20% (83.35% – 88.90%) | 48.50% (41.67% – 55.39%) | 46.00% (39.23% – 52.92%) | 1.21 | 1.59 | — | no |
| large | 9966 | ef200 | 97.95% (96.10% – 99.40%) | 93.50% (89.20% – 96.16%) | 0.00% (0.00% – 1.88%) | 1.90 | 2.96 | — | no |
| large | 9966 | iterative | 96.80% (94.45% – 98.75%) | 91.00% (86.22% – 94.23%) | 0.00% (0.00% – 1.88%) | 1.38 | 1.71 | — | yes |
| tiny | 197 | partial_rls | 1.75% (1.20% – 2.35%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.28 | 1.75 | no | no |
| tiny | 197 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 0.72 | 0.93 | yes | no |
| small | 1191 | partial_rls | 11.45% (9.90% – 13.00%) | 0.00% (0.00% – 1.88%) | 100.00% (98.12% – 100.00%) | 1.26 | 1.59 | no | no |
| small | 1191 | partial_literal | 100.00% (100.00% – 100.00%) | 100.00% (98.12% – 100.00%) | 0.00% (0.00% – 1.88%) | 0.77 | 1.09 | yes | no |
| large | 9966 | partial_rls | 86.20% (83.35% – 88.90%) | 48.50% (41.67% – 55.39%) | 46.00% (39.23% – 52.92%) | 1.25 | 1.60 | no | no |
| large | 9966 | partial_literal | 98.85% (97.30% – 99.95%) | 97.50% (94.28% – 98.93%) | 0.00% (0.00% – 1.88%) | 0.87 | 1.13 | yes | no |

Recall gate (setting iterative, lower Wilson bound for full recall at least 90%): FAIL for tiny, small, large (exit 2).

Policy cost, EXPLAIN (ANALYZE, BUFFERS) of the first query, setting iterative (full plans in explain/):

| tenant | execution ms | shared hit | shared read | rows removed by filter |
|---|---|---|---|---|
| tiny | 8.92 | 4905 | 1010 | 1635 |
| small | 1.82 | 1400 | 185 | 333 |
| large | 0.65 | 698 | 0 | 62 |

Short results from match_sections_for_tenant (filters by tenant after fusion):

| tenant | short / queries | rate (95% CI) |
|---|---|---|
| tiny | 0 / 200 | 0.00% (0.00% – 1.88%) |
| small | 0 / 200 | 0.00% (0.00% – 1.88%) |
| large | 0 / 200 | 0.00% (0.00% – 1.88%) |
