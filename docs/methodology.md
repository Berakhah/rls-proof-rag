# Recall methodology

This page explains how `make recall` measures recall under row-level security (RLS). It states rules and settings only. Measured numbers live in `results/<date>-<sha>/`.

## 1. What is measured

Question: when a tenant's user searches through the fixed app, how many of the true top 10 rows does an HNSW index scan return?

For each query and each tenant:

1. Run the search as that tenant's own user, so RLS applies. The `shipped` cell calls `match_sections_vector` (SECURITY INVOKER); the other cells run the plain query. This is the HNSW result.
2. Run the same search as the same user with an exact sequential scan (index and bitmap scans off). RLS shapes this result too. This is the truth.
3. Recall@10 is the share of the truth rows found in the HNSW result. A query has full recall when every truth row is found.

Each tenant is measured in six cells (five before 2026-12-18). A setting is applied with `set local` inside the transaction.

| Cell | What is set |
|---|---|
| `ef40` | `hnsw.ef_search = 40` (pgvector's default) and `hnsw.iterative_scan = off` |
| `ef200` | `hnsw.ef_search = 200` and `hnsw.iterative_scan = off` |
| `iterative` | `hnsw.iterative_scan = relaxed_order`, with nothing else. It was the gated cell before 2026-12-18. |
| `shipped` | Nothing. `match_sections_vector` runs as it ships: `relaxed_order`, 4x candidates and a full sort by distance. It is the gated cell. |
| `partial_rls` | A partial HNSW index exists for the tenant. The plain query runs with RLS alone, and `hnsw.iterative_scan = off`. |
| `partial_literal` | Same index. The query reads `document_sections` directly with `tenant_id = <tenant>` added, still as the tenant's user, with `hnsw.iterative_scan = off`. |

The partial indexes are built after the cells above them run, so they cannot change those plans. For both partial cells, one `EXPLAIN` per tenant records whether the partial index appears in the plan (`index_used`).

An unfiltered reference cell (tenant `all`) runs HNSW on all rows as the superuser with server defaults (the server's default `hnsw.iterative_scan` is recorded in the run's meta as `pgvector_default_iterative_scan`), against the exact scan. It shows what the index does without a filter. `iterative` sets `relaxed_order`. pgvector 1.0 defaults to `strict_order`, which no cell measures on its own. The partial indexes are built serially (`max_parallel_maintenance_workers = 0`, transaction-local), because a parallel build needs more than the container's 64 MB `/dev/shm`.

Two more measurements are saved. `EXPLAIN (ANALYZE, BUFFERS)` of one shipped query per tenant goes to `explain/<tenant>.txt`; it shows the cost of the `memberships` policy per row. The short-result rate counts queries where `match_sections_for_tenant` returned fewer rows than the exact top 10, because it filters by tenant after fusion.

## 2. Data

- The corpus is generated from a seed: 16 domains, each with 4 aspects. A row is a short paragraph from one domain and aspect. Queries are drawn the same way and never copy a stored row.
- 40,000 rows and 200 queries per tenant.
- Tenant shares are 0.5% (tiny), 3% (small) and 25% (large), plus a filler tenant that holds the rest. Each bench tenant has one user in the group `everyone` and one document shared with that group.
- Vectors come from the pinned fastembed model `BAAI/bge-small-en-v1.5` (384 dimensions). They are cached under `.cache/recall/`. A cache file whose name does not match the corpus hash is never read. The sha256 of the corpus and of the vectors file are written to `env.json`.
- Tests use the hashing embedder and a small size. Only `make recall` uses the real model and the full size.

## 3. Statistics

All statistics come from `rlsproof/stats.py`. Every number in the report is recomputed from the raw rows in `recall.jsonl`: one row per query per cell.

- Mean recall@10: percentile bootstrap 95% confidence interval over queries, 10,000 resamples, seed 2026.
- Full-recall rate: Wilson 95% interval over queries (queries with full recall out of all queries).
- Short-result rate: Wilson 95% interval over queries.
- Latency: one untimed warm-up pass over all queries in the cell, then 5 timed passes. Only the `select` is timed, not the transaction or `set_config`. p50 and p95 are taken over all timings in the cell.

Latency is the client's wall time for the statement against a local container. It is not a production figure.

## 4. Gate

The gate covers the `shipped` cell only, for all three tenants. If any tenant's lower Wilson bound for full recall is below 0.90, `rlsproof.run` exits 2.

The other cells are findings, not gate inputs. The default `ef40` cell can fail for the tiny tenant without failing CI.

**Change on 2026-12-18.** Until then the gated cell was `iterative`, and it failed. The fix (`supabase/migrations/20261218000000_recall.sql`) rebuilds the index with `ef_construction = 200`, gives `match_sections_vector` the 4x candidates that `match_sections` already used, and makes both functions fully re-sort by distance. The gated cell is now `shipped`: `match_sections_vector` called as it is (since redefined in `supabase/migrations/20261218100000_result_cap.sql`, which only adds a cap of 200 results). The fix and the gated cell were chosen after seeing 3 exploratory builds and 1 trial build, so those 4 builds are not evidence.

**Confirmation rule, written before any confirming build.** Make 10 fresh `make recall` builds at one commit with a clean tree. The gate is fixed only if all three tenants pass in all 10 builds. All 10 are committed and reported whatever the result, and no build is replaced. A build that crashes before it writes `recall.csv` is run again and the crash is reported. The builds run five at a time on separate containers, so their latencies are not comparable with earlier runs. Latency comes from one more build that runs alone; its recall is reported but does not count towards the rule.

**Result: met.** The rule was committed in 48250cb and pushed before the first build; all builds ran at that commit with a clean tree, and none crashed. Every tenant passed in 10 of 10 builds ([gate.csv](../results/2026-12-18-48250cb-recall/gate.csv)). The build that ran alone passed too ([recall.csv](../results/2026-12-18-48250cb-recall/solo/recall.csv)). CI now fails when the gate fails.

When several conditions hold, the highest in this order wins: crash 4 > leak 1 > invalid probes 3 > recall 2 > clean 0. Usage errors exit 4.

## 5. Agreement between runs

Two runs of `make recall` should agree on the recall numbers. They agree when:

- both runs have the same set of tenant and setting cells;
- for every cell, the mean recall@10 differs by no more than that cell's calibrated tolerance.

The gate is not part of this test. It is reported as a pass count (see below).

The only intended source of difference is the HNSW build. Both runs use the same queries and the same cached vectors. The index is rebuilt each run, and HNSW picks node levels from Postgres's own random state, which this study does not control. The bootstrap CI in `recall.csv` measures query sampling, not this, so it is not the tolerance.

**Calibration.** Run `make recall` K = 10 times (each run builds the index again). For each cell, take the sample standard deviation (SD) of the K mean recall@10 values. The tolerance is `max(4 × SD, 1 / (10 × queries))`.

- Why 4 × SD: the difference of two fresh runs has SD of about 1.41 × SD, so 4 × SD is about 2.8 sigma of that difference. Under a normal model this falsely reports a disagreement about 0.5% of the time per cell. Using the range of five runs instead would do so about 10% of the time.
- Why the floor: a cell whose runs are identical has SD 0. One chunk hit moves the mean by `1 / (10 × queries)`, so a smaller tolerance would fail on a single hit.
- Why K = 10: a first attempt with K = 5 failed. In small/iterative the two runs gave 0.963 and 0.980 against a tolerance of 0.0147, and that run sat about 5 SD below the five-build mean ([recall.csv](../results/2026-12-17-69b2468-attempt1/recall.csv), [rerun/recall.csv](../results/2026-12-17-69b2468-attempt1/rerun/recall.csv), [calibration/tolerance.csv](../results/2026-12-17-69b2468-attempt1/calibration/tolerance.csv)). Five builds estimate the SD too roughly. A second attempt with K = 10 agreed in every cell, but see the history below: that pass is post hoc.

The calibration runs are separate from the two runs that are compared.

**Tolerance range.** "Agree" is not tight. In the K = 10 [tolerance.csv](../results/2026-12-17-69b2468/calibration/tolerance.csv) the smallest tolerance is the floor, 0.0005 (cells whose 10 builds were identical, such as small/partial_literal). The smallest above the floor is 0.0024 (tiny/ef40). The largest is 0.0509 (large/ef40 and large/partial_rls), about 5 points of recall.

**History.** The week 7a single-build agreement (items 1 to 4) was not met. The week 9 pre-registered 5-build agreement (items 5 and 6) is met. The rule changed three times after seeing data; the week 9 rule is the fourth rule overall and the first one tested on data collected after its pre-registration. It followed the runC/runD failure but was committed before any runE or runF build existed.

1. The first rule (spec D2) used the bootstrap half-width. Two rebuilds at c6c68e6 differed by up to about 2 points (large/iterative 0.987 vs 0.968; [recall.csv](../results/2026-12-17-c6c68e6/recall.csv), [rerun/recall.csv](../results/2026-12-17-c6c68e6/rerun/recall.csv)). After seeing this, the rule became D9: 4 × SD over calibration builds, and the gate verdict must match.
2. Attempt 1 (K = 5) failed in small/iterative, as above.
3. Attempt 2 (K = 10): every cell's recall agreed, but the gate verdict for large differed (run A fail, run B pass), so the pair failed D9. After seeing this, D10 removed the gate-match clause. So the attempt 2 "agree" is post hoc.
4. A pre-registered confirmation then froze the rule as D9 + D10, with the attempt 2 tolerances, and made two new runs ([runC](../results/2026-12-17-893a4ea-confirm/runC/recall.csv), [runD](../results/2026-12-17-893a4ea-confirm/runD/recall.csv)). `compare` exited 1: large/partial_literal gave 0.9830 vs 0.9495, a difference of 0.0335 against a tolerance of 0.0291 ([tolerance.csv](../results/2026-12-17-69b2468/calibration/tolerance.csv)). The other 15 of the 16 cells agreed.

5. Week 9 redesign, pre-registered in commit 33c50d4; the wording was settled in 1148d67, which was pushed before any runE or runF build was made. All runE and runF builds ran at 1148d67 (`git_sha` in each build's `env.json`). A run is now the mean of B = 5 builds, with a tolerance pooled over 23 single builds (rule below). No fresh build existed when the rule was written.

6. Week 9 result: MET. runE and runF are each 5 fresh `make recall` builds ([runE](../results/2026-12-18-438d515-agree/runE), [runF](../results/2026-12-18-438d515-agree/runF)), all at 1148d67 with a clean tree and the same corpus and vectors as the pool. `compare --builds 5` against the pre-registered [tolerance.csv](../results/2026-12-18-438d515-agree/tolerance.csv) printed `agree` ([compare.txt](../results/2026-12-18-438d515-agree/compare.txt)) and exited 0 (the exit code is stated here; compare.txt holds stdout only). Each of the 10 builds exited 2 because the recall gate fails on the shipped setting; that is expected, not a build failure. Gate pass counts over the 5 builds of each run, reported and not part of agreement: large 1 of 5 in both runs, small 1 of 5 in both, tiny 0 of 5 in both ([compare.txt](../results/2026-12-18-438d515-agree/compare.txt)). The recall gate still fails on the shipped setting, so `make recall` still exits 2.

The week 7a exit, "two `make recall` runs agree within the stated tolerance", was not met with single builds: one HNSW build's recall varies more than the calibration builds predict. It is met under the week 9 rule, where each run is a mean over 5 builds. This is one pair of runs, not a proof that the means are stable.

**Gate as a pass count.** An HNSW build is random, so the gate verdict can change from one build to the next. In the second attempt the large tenant passed the 0.90 floor in 4 of 12 builds (the 10 calibration builds plus the 2 fresh ones), the small tenant in 1 of 12, and the tiny tenant in 0 of 12 ([calibration/gate.csv](../results/2026-12-17-69b2468/calibration/gate.csv), [run A](../results/2026-12-17-69b2468/recall.csv), [run B](../results/2026-12-17-69b2468/rerun/recall.csv)). So `calibrate` also writes `gate.csv` next to the tolerance file, with the columns `tenant,builds,passes`. `compare` prints, for each tenant, the gate result of run A and run B and the pass count. A tenant is marked `unstable` when A and B differ, or when some but not all of the calibration builds pass. The pass count `compare` prints ("calibration builds passing") covers only the 10 calibration builds: large 3/10, small 1/10, tiny 0/10 in `gate.csv`. The totals of 4, 1 and 0 of 12 above add the 2 fresh builds, runs A and B. A gate difference alone does not make `compare` exit 1.

**Week 9 rule, pre-registered (B = 5).** This rule was written and committed before any fresh build for it was made. The week 7a exit is judged by it, and by nothing written after.

- A run is the mean of B = 5 builds. Each cell's value is the mean of its 5 build means of recall@10.
- The tolerance for a cell is `max(4 x SD / sqrt(5), 1 / (10 x queries))`. SD is the sample SD of the single-build mean recall@10 over the pooled builds below.
- Why sqrt(B): the difference of two single builds has SD `SD x sqrt(2)`. The difference of two 5-build means has SD `SD x sqrt(2/B)`. So dividing the single-build tolerance (4 x SD) by sqrt(5) keeps the same margin, about 2.8 sigma of that difference, with the floor unchanged.
- Pool: 23 single builds, listed in [builds.txt](../results/2026-12-18-438d515-agree/builds.txt). They are the 10 calibration builds at 69b2468 ([run1 to run10](../results/2026-12-17-69b2468/calibration)), runs A and B at 69b2468 ([A](../results/2026-12-17-69b2468/recall.csv), [B](../results/2026-12-17-69b2468/rerun/recall.csv)), the 5 calibration builds of attempt 1 ([run1 to run5](../results/2026-12-17-69b2468-attempt1/calibration)), the two attempt 1 runs ([1](../results/2026-12-17-69b2468-attempt1/recall.csv), [2](../results/2026-12-17-69b2468-attempt1/rerun/recall.csv)), the confirmation runs C and D ([C](../results/2026-12-17-893a4ea-confirm/runC/recall.csv), [D](../results/2026-12-17-893a4ea-confirm/runD/recall.csv)) and the two c6c68e6 runs ([1](../results/2026-12-17-c6c68e6/recall.csv), [2](../results/2026-12-17-c6c68e6/rerun/recall.csv)). All 23 have the same corpus (sha256 prefix 6ac4267e), the same vectors (4c435bcc), pgvector 1.0.0, the same Postgres image and 200 queries per tenant. No commit changed `rlsproof/recall.py`, `rlsproof/recall_corpus.py` or `rlsproof/stats.py` since c6c68e6. No build is left out.
- Why the pool includes runD: its large/partial_literal value ([0.9495](../results/2026-12-17-893a4ea-confirm/runD/recall.csv)) is part of the heavy tail of one HNSW build. Dropping it would shrink the tolerance by hiding the tail. It is counted.
- Tolerances: [tolerance.csv](../results/2026-12-18-438d515-agree/tolerance.csv), 16 cells, `runs` = 23, `builds` = 5. They range from the floor 0.0005 (small/partial_literal and tiny/partial_literal, SD 0) to 0.0218 (large/iterative). For example large/partial_literal is 0.0199 and small/iterative 0.0134.
- Gate pass counts over the same pool ([gate.csv](../results/2026-12-18-438d515-agree/gate.csv)): large 4 of 23, small 2 of 23, tiny 0 of 23. They are reported, not part of agreement.
- The two fresh runs are `runE` and `runF`, each 5 builds (`build1` to `build5`), in `results/2026-12-18-438d515-agree/runE` and `results/2026-12-18-438d515-agree/runF`. Their only difference is the HNSW build.
- Commitment: "If runE and runF disagree, the week 7a exit stays NOT MET. The rule is not changed again."

To check the Week 9 rule:

```
# reproduce the pre-registered tolerance (scratch path, never the committed files)
uv run python -m rlsproof.recall_agree calibrate --builds 5 --out /tmp/tol-check.csv <the 23 folders in builds.txt>
# make recall exits 2 when the recall gate fails (expected on the shipped setting): run the builds with ';' not '&&'
make recall OUT=results/2026-12-18-438d515-agree/runE/build1   # build1 to build5, then runF the same way
uv run python -m rlsproof.recall_agree compare --builds 5 --tolerance results/2026-12-18-438d515-agree/tolerance.csv \
    results/2026-12-18-438d515-agree/runE results/2026-12-18-438d515-agree/runF
```

To check the earlier K = 10 rule (single builds):

```
make recall OUT=results/<date>-<sha>/calibration/run1   # run1 to run10
uv run python -m rlsproof.recall_agree calibrate --out results/<date>-<sha>/calibration/tolerance.csv \
    results/<date>-<sha>/calibration/run1 ... results/<date>-<sha>/calibration/run10
make recall
make recall OUT=results/<date>-<sha>/rerun
uv run python -m rlsproof.recall_agree compare --tolerance results/<date>-<sha>/calibration/tolerance.csv \
    results/<date>-<sha> results/<date>-<sha>/rerun
```

`calibrate` needs at least 3 runs with the same cells and query counts. `compare` needs `gate.csv` next to the tolerance file. It exits 0 when the cells agree, 1 when they disagree (the cells are listed), and 4 on unreadable input (NaN values, duplicate cells, malformed rows, a cell in a run but not in the tolerance file or the other way round, a query count that differs from the tolerance file, a missing or malformed `gate.csv`, a `gate.csv` whose tenants differ from the runs' gated tenants, or whose `builds` differ from the `runs` column of the tolerance file). `calibrate` also exits 4 for runs with no cells or the same run directory given twice.

**CI.** In CI, the step "Full bench, and gate with recall" accepts exit 2 from the recall run and prints a warning. The gate fails on the shipped setting in most builds (see above), which is known. Any other non-zero exit (leak 1, invalid probes 3, crash 4) still fails the step. The step calls `rlsproof.run` directly, not `make recall`, because GNU make turns every recipe failure into exit 2.

**Latency limits.** Latency is client wall time. It is not comparable across cells.

- Cell order and cache state differ between cells. For example, `partial_rls` runs the same plan as `ef40` (the partial index is not used) but is slower in run A of [recall.csv](../results/2026-12-17-69b2468/recall.csv): large p50 2.39 ms vs 1.29 ms, small 2.45 ms vs 1.68 ms, tiny 2.51 ms vs 1.44 ms.
- psycopg prepares a statement on the server after 5 executions of the same query text. So planning time is not in the timings.
- The warm-up pass does not fully warm the cache. The `EXPLAIN (ANALYZE, BUFFERS)` plans still show reads from outside shared buffers; for example [explain/tiny.txt](../results/2026-12-17-69b2468/explain/tiny.txt) shows `shared hit=4945 read=887`.
- Latency is not an input to the gate or to agreement.

## 6. Limits

- One corpus and one embedding model. Results may differ for other data.
- Latency is client wall time on a local container.
- The partial-index cells show whether the planner used the index. They do not show that partial indexes are a fix.
- Recall of the hybrid `match_sections` is not measured. Reciprocal rank fusion has no exact-scan ground truth.
