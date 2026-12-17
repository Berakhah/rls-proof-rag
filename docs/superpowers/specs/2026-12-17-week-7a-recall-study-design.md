# Week 7a design: recall study under RLS

Date: 2026-12-17. Roadmap row: week 7 in `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`.
Week 7 is split in two. This spec (7a) covers the recall study, the statistics it needs and the
exit-2 recall gate. Week 7b (Edge Function and answer-context probes) gets its own spec after 7a lands.
Audit items closed: B1 (identical runs differ), C6 (`ef_search=200`, not 400), the C1 cost
measurement, Wilson over full-recall queries, and the short-result count for
`match_sections_for_tenant`.

## Goal

Measure, for small, medium and large tenants, how much recall the RLS-filtered HNSW search
loses against an exact scan run as the same user, under four index settings (the fourth, a partial index, queried two ways: five cells per tenant). Report latency,
the per-row cost of the `memberships` policy, and gate CI on the setting the fixed app ships.
Two runs of `make recall` must agree within a stated tolerance.

## Decisions

| ID | Decision | Why |
|----|----------|-----|
| D1 | Split week 7: 7a recall study first, 7b Edge Function + answer-context probes after | Chosen by the user. The two share no code and have separate exits; 7a is the roadmap exit gate |
| D2 | (Superseded by D9.) Two runs agree when every cell's mean recall@10 differs by no more than that cell's tolerance (half-width of its bootstrap 95% CI in run A) and the gate verdict is the same. The index is rebuilt each run | Chosen by the user. The HNSW build draws levels from Postgres's own random state, which `setseed()` likely does not control; a tolerance measures real run-to-run spread |
| D3 | Real model: a seeded generated text corpus embedded with the pinned fastembed `bge-small-en-v1.5`, vectors cached to a file whose sha256 goes in `env.json` | Chosen by the user. CLAUDE.md §8: v0.1 synthetic-vector numbers do not meet the cells |
| D4 | The fourth setting is a partial HNSW index per bench tenant, in the bench database only, queried with RLS alone and with RLS plus a literal tenant predicate; EXPLAIN records whether it was used | Chosen by the user. Leaves the fixed migrations alone; answers the roadmap question whether the partial index can use the tenant |
| D5 | The recall gate covers only the shipped setting (`hnsw.iterative_scan = relaxed_order`), all three tenants | Chosen by the user. The default `ef_search=40` cell is expected to fail for the tiny tenant; that is a finding, not a CI failure |
| D6 | Exit precedence: crash 4 > leak 1 > invalid 3 > recall 2 > clean 0. Argparse usage errors move from 2 to 4 | Keeps today's order (leak above invalid) and gives exit 2 one meaning (week 3 known limit) |
| D7 | 40,000 rows (tiny tenant about 200 rows), at least 200 queries per tenant | With fewer than about 100 tenant rows recall@10 says little; 200 queries is the CLAUDE.md §8 floor |
| D8 | ef40, ef200 and the partial cells set hnsw.iterative_scan = off; the server default is recorded in meta | Found in the exit run: pgvector 1.0.0 defaults to iterative_scan = strict_order, so 'ef_search only' cells must turn it off explicitly |
| D9 | Agreement tolerance per cell = max(4 × SD of mean recall@10 over K = 10 calibration runs, one chunk hit); replaces D2's bootstrap half-width | Set after seeing the c6c68e6 runs: two rebuilds differed by up to about 2 points (large/iterative 0.987 vs 0.968; [recall.csv](../../../results/2026-12-17-c6c68e6/recall.csv), [rerun/recall.csv](../../../results/2026-12-17-c6c68e6/rerun/recall.csv)), more than the bootstrap half-width, which measures query sampling, not the HNSW build. Chosen by the user. K history: attempt 1 used K=5 and failed (small/iterative 0.963 vs 0.980 against tolerance 0.0147; that run sat about 5 SD below the 5-build mean; files: [recall.csv](../../../results/2026-12-17-69b2468-attempt1/recall.csv), [rerun/recall.csv](../../../results/2026-12-17-69b2468-attempt1/rerun/recall.csv), [calibration/tolerance.csv](../../../results/2026-12-17-69b2468-attempt1/calibration/tolerance.csv)); attempt 2 used K=10 and every cell agreed, but the pair failed this rule's gate-match clause (see D10 and Outcome). |
| D10 | Gate reported as pass count over the K calibration builds plus the 2 fresh builds; unstable when builds disagree; D9's gate-match clause superseded | Set after seeing the attempt 2 pair, which failed D9 only because the gate verdict differed, so the attempt 2 "agree" is post hoc. In attempt 2 the gate flipped for large (large passed in 4 of 12 builds, small in 1 of 12, tiny in 0 of 12; files: [calibration/gate.csv](../../../results/2026-12-17-69b2468/calibration/gate.csv), [run A](../../../results/2026-12-17-69b2468/recall.csv), [run B](../../../results/2026-12-17-69b2468/rerun/recall.csv)). An HNSW build is random, so one verdict is not a property of the setting. Chosen by the user. compare's "calibration builds passing" count covers only the 10 calibration builds (large 3/10, small 1/10, tiny 0/10 in gate.csv); the 12-build totals above add the 2 fresh builds, runs A and B. |

## Data

`rlsproof/recall_corpus.py` builds the corpus from a seed:

- 64 topics, each with a fixed word list. A row is a short paragraph drawn from one topic's
  words (plus a few shared filler words), so rows on a topic embed close together.
- Queries are drawn the same way from the same topics, never copying a stored row.
- `build_corpus(seed, n_rows, n_queries) -> Corpus` is a pure function: same seed, same texts.
  `corpus_hash(corpus)` is a sha256 over the texts.
- Vectors come from `app.embed.embed` and are cached at
  `.cache/recall/vectors-<embedder>-<seed>-<n_rows>-<n_queries>-<corpus_hash[:12]>.npy`
  (`<embedder>` is `RAG_EMBEDDER`, default `fastembed`). A cache file
  whose name does not match the corpus hash is never read. The vectors file's sha256 goes in
  `env.json`. CI caches `.cache/recall` next to the model cache.
- pytest uses `RAG_EMBEDDER=hashing` and a small size; only `make recall` uses the real model
  and the full size.

Tenants, as today: tiny 0.5%, small 3%, large 25%, plus a filler tenant, loaded through
`create_database` into the fixed schema with RLS forced. Each bench tenant has one user
whose membership has the group `everyone`, and one document shared with `everyone`.

## Cells

Every query runs as the tenant's own user (`as_caller`), through `match_sections_vector`
(SECURITY INVOKER, so RLS applies). Settings are applied with `set local` inside the transaction.

| Setting key | What is set |
|---|---|
| `ef40` | `hnsw.ef_search = 40` (pgvector's default ef_search), `hnsw.iterative_scan = off` |
| `ef200` | `hnsw.ef_search = 200`, `hnsw.iterative_scan = off` |
| `iterative` | `hnsw.iterative_scan = relaxed_order` (the setting `match_sections` ships; the gated cell) |
| `partial_rls` | partial HNSW index per bench tenant exists; query as above |
| `partial_literal` | same index; query `document_sections` directly with `tenant_id = <t>` added, ordered by distance, limit 10, still as the tenant's user |

The partial indexes are created after the three non-partial settings and the unfiltered reference have run, so they cannot
change those cells' plans. For both partial cells, `EXPLAIN` of one query per tenant records
`index_used` (the partial index name appears in the plan).

Ground truth per query: exact top-10 from a sequential scan (`enable_indexscan`,
`enable_bitmapscan` off), run as the same user, so RLS shapes the truth too.

Unfiltered baseline, kept from today: HNSW on all rows as the superuser, default `ef_search`,
against the exact scan, with the bootstrap CI.

Also measured:

- `EXPLAIN (ANALYZE, BUFFERS)` of one `iterative` query per tenant size, saved in full to
  `explain/<tenant>.txt`; the report shows execution time, shared buffers hit and read, and rows
  removed by filter, to show the per-row cost of the `memberships` policy (decision C1).
- `match_sections_for_tenant` short results: for each tenant and query, whether it returned
  fewer rows than the tenant's exact top-10 (it filters by tenant after fusion). Wilson over queries.

## Measurement and statistics

One raw row per query per cell, written to `recall.jsonl`:
`{tenant, setting, query_id, got: [ids], truth: [ids], hits, full, short, latency_ms: [5 floats]}`.
`full` is `set(truth) <= set(got)`; `short` is `len(got) < len(truth)`.
Every number in the report is recomputed from these rows.

All statistics live in `rlsproof/stats.py`:

- `bootstrap_mean_ci(values, resamples=10_000, seed) -> tuple[float, float]`: percentile 95% CI of
  the mean, resampling queries. Seed from `SEEDS["bootstrap"]`.
- Full-recall rate: `wilson(full_queries, queries)`. This replaces Wilson over chunk hits.
- Short-result rate: `wilson(short_queries, queries)`.

Latency: one untimed warm-up pass over all queries in a cell, then 5 timed passes. Only the
`select` is timed (`time.perf_counter`), not the transaction or `set_config`. p50 and p95 over
the 5 × queries timings per cell. `docs/methodology.md` says this is client wall time on a
local container, not a production figure.

## Gate, outputs, agreement

**Gate.** `recall_gate(cells) -> list[str]` returns the tenants whose `iterative` cell has a lower
Wilson bound for full recall below 0.90. Non-empty means exit 2, unless a higher exit applies
(D6). `exit_code` gains the recall branch; `main` maps argparse errors to exit 4.

**Outputs**, in the `results/<date>-<sha>/` folder of the run:

- `recall.jsonl`: raw rows.
- `recall.csv`: one row per tenant × setting: tenant, rows, setting, queries, mean recall@10,
  bootstrap CI low/high, full-recall rate, Wilson low/high, short rate, Wilson low/high,
  p50 ms, p95 ms, index_used (partial cells only), gated (yes for `iterative`).
- `explain/<tenant>.txt`: full EXPLAIN (ANALYZE, BUFFERS) plans.
- `fixed.md`: the recall section is rebuilt from `recall.csv`, plus the EXPLAIN summary,
  the short-result rates and the gate verdict.
- `env.json`: gains `recall: {corpus_seed, corpus_sha256, vectors_sha256, embedder, rows,
  queries_per_tenant, timed_passes, bootstrap_seed, bootstrap_resamples,
  pgvector_default_iterative_scan}`. `SEEDS` gains `bootstrap`. `SCHEMA_VERSION` goes to 4.

**Agreement.** `python -m rlsproof.recall_agree calibrate --out <tolerance.csv> <run> <run> <run> [...]`
reads `recall.csv` from K >= 3 calibration runs (the exit uses 10). For each tenant × setting cell,
tolerance = max(4 × sample SD of mean recall@10 over the runs, 1 / (10 × queries)); the floor is one
chunk hit. It also writes `gate.csv` (`tenant,builds,passes`) next to the tolerance file.
`compare --tolerance <tolerance.csv> <runA> <runB>` fails a cell when |mean A − mean B| > its
tolerance, and fails the pair when the cell sets differ. It does not fail on the gate: it prints each
tenant's gate result for A and B, marked `unstable` when A and B differ or when `gate.csv` shows
some but not all builds passing (D10). Exit 0 agree, 1 disagree (cells listed), 4 on unreadable input
(a cell in a run but not in the tolerance file, or the reverse, a query count that differs from the
tolerance file, a missing or malformed `gate.csv`, `gate.csv` tenants that differ from the runs'
gated tenants, and `builds` that differ from the tolerance file's `runs` included).
`docs/methodology.md` states the rule and why the only source of difference is the HNSW build
(same queries, same cached vectors).

## Testing

TDD; no test needs an LLM.

- `tests/test_stats.py`: `bootstrap_mean_ci` on known inputs (constant list gives a zero-width CI
  at that value; same seed gives the same CI; the CI contains the sample mean); Wilson edges 0/n, n/n.
- `tests/test_recall.py`: corpus is deterministic (same seed, same hash; another seed, another
  hash); queries never equal a row text; cell math from hand-built rows (`full`, `short`, means);
  `recall_gate` on hand-built cells (lower bound below 0.90 fails, above passes; only `iterative`
  counts); `recall.csv` rebuilt from rows matches.
- `tests/test_recall_agree.py`: agree; one cell outside tolerance; a gate difference alone exits 0; gate.csv counts and unstable marking;
  missing or bad gate.csv (tenant sets differ, builds differ from tolerance runs, passes > builds, non-integer,
  duplicate tenant, missing column, zero builds); a cell problem with gate output exits 1; missing cell; calibration on known inputs (SD, floor, fewer than 3 runs, differing cells);
  tolerance CSV round trip.
- `tests/test_run_exit.py`: precedence 4 > 1 > 3 > 2 > 0; an argparse error exits 4.
- One DB test (small size, hashing embedder): the partial cells record `index_used`, and no
  returned id belongs to another tenant.

## Files

New: `rlsproof/recall_corpus.py`, `rlsproof/recall_agree.py`, `docs/methodology.md`,
`tests/test_recall.py`, `tests/test_recall_agree.py`.
Changed: `rlsproof/recall.py` (mostly rewritten), `rlsproof/stats.py`, `tests/test_stats.py`, `rlsproof/run.py`
(gate, precedence, argparse exit, report section, outputs), `rlsproof/results.py` (`SEEDS`,
`SCHEMA_VERSION`, env keys), `tests/test_run_exit.py`, `tests/test_results.py`, `Makefile`,
`.github/workflows/ci.yml` (cache `.cache/recall`), `.gitignore` if `.cache/recall` is not
covered, CLAUDE.md §4, §5 and §12.

## Exit

1. `make bench` produces committed results.
2. Ten calibration runs (`make recall OUT=results/<date>-<sha>/calibration/runN`), then `make recall` and
   `make recall OUT=results/<date>-<sha>/rerun`; all results folders committed.
3. `recall_agree calibrate` writes `calibration/tolerance.csv`, and
   `recall_agree compare --tolerance <tolerance.csv> <run1> <run2>` exits 0.
4. `make test` and `make lint` pass.

Reviewers (CLAUDE.md §11, recall row): `ecc:python-reviewer`, `ecc:performance-optimizer`, plus
`ecc:silent-failure-hunter` on the gate and exit-code paths.

## Outcome

The study ran and its results are committed. Exit item 3 is **not met**.

- Attempt 1, K = 5 calibration builds ([folder](../../../results/2026-12-17-69b2468-attempt1/)): the pair failed
  agreement in small/iterative (0.963 vs 0.980 against a tolerance of 0.0147;
  [recall.csv](../../../results/2026-12-17-69b2468-attempt1/recall.csv),
  [rerun/recall.csv](../../../results/2026-12-17-69b2468-attempt1/rerun/recall.csv),
  [tolerance.csv](../../../results/2026-12-17-69b2468-attempt1/calibration/tolerance.csv)).
- Attempt 2, K = 10 calibration builds ([tolerance.csv](../../../results/2026-12-17-69b2468/calibration/tolerance.csv),
  [gate.csv](../../../results/2026-12-17-69b2468/calibration/gate.csv), [run A](../../../results/2026-12-17-69b2468/recall.csv),
  [run B](../../../results/2026-12-17-69b2468/rerun/recall.csv)): every cell's recall agreed. The pair still failed
  D9, the rule in force then, because the gate verdict for large differed (A fail, B pass).
  D10 was written after seeing this pair and removed the gate-match clause. So the attempt 2
  "agree" is post hoc.
- Pre-registered confirmation: the rule was frozen as D9 + D10, with the attempt 2 tolerances, before
  two new runs ([runC](../../../results/2026-12-17-893a4ea-confirm/runC/recall.csv),
  [runD](../../../results/2026-12-17-893a4ea-confirm/runD/recall.csv)). `compare` exited 1: large/partial_literal
  gave 0.9830 vs 0.9495, a difference of 0.0335 against a tolerance of 0.0291. The other 15 of the
  16 cells agreed.
- The rule changed twice after seeing data: D2 to D9 after the
  [c6c68e6 runs](../../../results/2026-12-17-c6c68e6/), then D9 to D10 after attempt 2.
- The recall gate fails on the shipped setting: in the 10 calibration builds, large passed 3 times,
  small once and tiny never ([gate.csv](../../../results/2026-12-17-69b2468/calibration/gate.csv)).

Conclusion: one HNSW build's recall varies more than the calibration builds predict. A later
week will redesign agreement so it compares means over several builds per run.

## Out of scope

Edge Function and answer-context probes (7b). Partitioning by tenant. Recall of the hybrid
`match_sections` (fusion has no exact-scan ground truth). Any change to the fixed migrations.
