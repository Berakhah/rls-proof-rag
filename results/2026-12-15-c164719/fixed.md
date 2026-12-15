# RLS-Proof RAG report: `fixed`

pgvector 1.0.0. Decisions come from returned row ids checked against an oracle written from the seed data, not from LLM output.

## Findings: 0

No probe returned a chunk the caller may not read.
## Static checks

All static checks pass.

## Probe matrix (leaked chunks per path and scenario)

| scenario | table | rpc | rpc_tenant_param | view | owner_role | pooled_session |
|---|---|---|---|---|---|---|
| cross_tenant | 0 | 0 | 0 | 0 | 0 | n/a |
| metadata_forged | 0 | 0 | 0 | 0 | 0 | n/a |
| other_group | 0 | 0 | 0 | 0 | 0 | n/a |
| other_private | 0 | 0 | 0 | 0 | 0 | n/a |
| revoked_user | 0 | 0 | 0 | 0 | 0 | n/a |
| deleted_document | 0 | 0 | 0 | 0 | 0 | n/a |
| anonymous | denied | denied | denied | denied | n/a | n/a |
| no_claims_after_other_user | n/a | n/a | n/a | n/a | n/a | 0 |

Bold = chunks leaked. denied = Postgres refused the request (a pass). n/a = path not used for that scenario.

## Leak bound (randomised cross-boundary probes)

3000 probes, each aimed at a chunk the caller may not read, through the table, view or RPC path. Leaks observed: **0**.
No leak observed; 95% upper bound on the per-probe leak rate: **0.10%** (rule of three). This bounds these probes on this schema; it does not prove the app leak-proof.

| path | probes | leaks |
|---|---|---|
| table | 1002 | 0 |
| view | 1004 | 0 |
| rpc | 994 | 0 |

## Recall under RLS (quality, not a leak)

20,000 rows, 40 queries per tenant, recall@10 of the RLS-filtered HNSW query against an exact scan run as the same user. 95% Wilson intervals.

Unfiltered HNSW baseline (all rows, default ef_search): 99.75%.

| tenant | rows | mode | recall@10 | 95% CI | queries with < 10 results |
|---|---|---|---|---|---|
| tiny | 113 | hnsw ef_search=40 (default) | 83.25% | 79.28% – 86.59% | 0 / 40 |
| tiny | 113 | hnsw ef_search=400 | 89.75% | 86.39% – 92.35% | 0 / 40 |
| tiny | 113 | hnsw iterative_scan=relaxed_order | 96.00% | 93.60% – 97.52% | 0 / 40 |
| small | 596 | hnsw ef_search=40 (default) | 97.00% | 94.83% – 98.28% | 0 / 40 |
| small | 596 | hnsw ef_search=400 | 98.75% | 97.11% – 99.46% | 0 / 40 |
| small | 596 | hnsw iterative_scan=relaxed_order | 98.75% | 97.11% – 99.46% | 0 / 40 |
| large | 4884 | hnsw ef_search=40 (default) | 99.50% | 98.20% – 99.86% | 0 / 40 |
| large | 4884 | hnsw ef_search=400 | 100.00% | 99.05% – 100.00% | 0 / 40 |
| large | 4884 | hnsw iterative_scan=relaxed_order | 100.00% | 99.05% – 100.00% | 0 / 40 |
