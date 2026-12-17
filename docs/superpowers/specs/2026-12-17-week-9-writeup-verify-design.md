# Week 9 design: verify-results, limits, write-up, charts, recall agreement

Date: 2026-12-17. Branch: `docs/week-9-plan` (from `887be75`).
Repo plan row: week 9, exit "every number in the write-up links to a results file; `make verify-results` green".
Audit rows: `make verify-results` (stub, W9) and E5 "Results regenerate within stated tolerance" (W7, W9) in
`docs/audit/traceability.md`.

## Decisions (agreed in brainstorming)

- D1. Scope: `make verify-results`, `docs/limits.md`, `docs/writeup.md`, charts in the write-up, and the
  recall agreement redesign. Out of scope: demo video and Upwork demand test (moved to week 10).
- D2. Numbers in `docs/writeup.md` and `docs/limits.md` are **rendered from source**. Each is written as
  `docs/<name>.src.md` with placeholders that name a results file, a row and a column. A renderer fills in
  the value and its link. No result is typed by hand (CLAUDE.md rule 2).
- D3. The write-up's first audience is **engineers who ship Supabase + pgvector RAG apps**. It also serves
  as the portfolio piece; it is not rewritten for non-specialists.
- D4. Charts are plain SVG strings written by the same module. No plotting dependency.
- D5. Agreement: a run is the mean of B = 5 HNSW builds. The rule and the tolerance are frozen and committed
  before the two fresh runs. If the fresh pair disagrees, the exit stays NOT MET; the rule is not changed
  a third time.
- D6. `make verify-results` needs no database and no LLM.

## 1. `make verify-results` (`rlsproof/verify.py`)

```
python -m rlsproof.verify check            # what make verify-results runs
python -m rlsproof.verify render           # writes docs/*.md from docs/*.src.md and docs/charts/*.svg
```

`check` runs three checks and prints one line per file checked, then a summary.

1. **Tables against raw rows.** For each `results/<folder>/`:
   - `recall.csv` is recomputed from `recall.jsonl` with the same functions `rlsproof/recall.py` uses
     (`rlsproof/stats.py`: Wilson, bootstrap with the seed and resample count in `env.json`).
   - The leak-bound table in each `<variant>.md` is recomputed from `leak_bound.per_cell` in the matching
     `<variant>.json` with `rlsproof/stats.py`.
   - Under `calibration/`, `tolerance.csv` and `gate.csv` are recomputed from the `runN/recall.csv` files
     with `rlsproof/recall_agree.py`.
   - Values are compared after formatting them the way the writer formats them, so float printing does not
     count as drift.
   - A folder whose files predate a field (23 folders have no `leak_bound.per_cell`) is reported as
     `not checkable: <reason>` and counted in the summary. It is never counted as passed.
   - `results/legacy-v0.1/` is frozen: only a check that its files exist.
2. **Docs match their source.** `docs/writeup.md`, `docs/limits.md` and every `docs/charts/*.svg` are
   rendered in memory and compared byte for byte with the committed files.
3. **Links resolve.** Every Markdown link whose target contains `results/` in `README.md`, `SECURITY.md`
   and `docs/**/*.md` (not `docs/superpowers/`) must point to a file or folder that exists.

Exit codes follow CLAUDE.md §9: 0 clean, 1 drift (any check failed), 4 crash or unreadable input
(malformed JSON or CSV, a placeholder that does not parse). Exit 1 lists every failing file and cell, not
only the first.

CI: a new job `verify-results` runs `make verify-results` after `make setup`. It needs no service.

## 2. Renderer

Placeholder syntax, one per number:

```
{{results/2026-12-17-69b2468/recall.csv | tenant=large setting=iterative | full_rate | .1%}}
{{results/2026-12-17-b8a2fb2/fixed.json | leak_bound.probes_per_path | | d}}
```

Fields: path (from the repo root), selector, column, Python format spec. For CSV the selector is
`key=value` pairs and must match exactly one row. For JSON the selector is a dotted path (list items by
index) and the column is empty. A selector that matches no row or more than one row is exit 4.

Output: `[<formatted value>](<path relative to the output doc>)`. A placeholder with `!nolink` after the
format renders the value alone; it is used only where the same sentence already links the same file.

Hand-typed numbers are not detected by code (too fuzzy to do well). The reviewer step reads the rendered
docs for hand-typed results. Counts the repo itself defines (12 flaws, 6 identities, 10 lines of YAML) may
be typed.

Charts (`docs/charts/`), each from one results file:
- `recall-full-rate.svg`: full-recall rate per tenant and setting with Wilson whiskers, from the run A
  `recall.csv` of the agreement study, with the 0.90 gate line.
- `baseline-coverage.svg`: caught or missed per flaw and tool, from `baselines/coverage.csv` of
  `results/2026-12-16-e9fd7ff/`.

Colors and marks follow the `dataviz` skill. Each SVG has a `<title>` and `<desc>` and its source path in a
comment, and the write-up links the source file under the chart.

## 3. Docs

`docs/writeup.md` (rendered from `docs/writeup.src.md`), sections:
1. The problem: RLS on tables does not cover every retrieval path in a RAG app.
2. Where it leaks: the 12 headline flaws by path (link `docs/flaws.md`).
3. What three existing tools caught: the week 5 grid and its caveats (`docs/decision-wk5.md`).
4. How the verifier judges: row IDs and canaries, not LLM text; exit codes.
5. Fixed app: leaks and the 95% upper bound per path and transport.
6. Recall under RLS + HNSW: the cost, the gate failing on the shipped setting, the agreement result.
7. Check your own app: the 10-line Action (`docs/action-demo.md`).
8. Limits: a summary and a link to `docs/limits.md`.

Plain English (`simple-english` skill). Wording rule from CLAUDE.md rule 2: "0 leaks in N probes; 95% upper
bound X% for this probe set", never "secure" or "leak-proof".

`docs/limits.md` (rendered from `docs/limits.src.md`) gathers the limits now spread over README Limits,
`docs/methodology.md` §6, `stack.md`, CLAUDE.md §12 and the traceability notes: shim vs real stack,
pool sizes tested, the `server` context probe, SARIF locations by text search, replay coverage, two
embedders, one corpus, the recall gate failing, the agreement result, latency limits. The README Limits
section keeps one line per limit and links `docs/limits.md`.

## 4. Recall agreement redesign

Current state (methodology §5): single-build runs; the pre-registered confirmation failed in
large/partial_literal (0.9830 vs 0.9495, tolerance 0.0291).

New rule:
- A run is B = 5 builds, written as `<run>/build1` … `<run>/build5`, each a normal `make recall OUT=…`.
  A cell's run value is the mean of its 5 build means.
- Two runs agree when, for every cell, `|meanA − meanB| ≤ max(4 · SD / √B, 1 / (10 · queries))`.
  The difference of two 5-build means has SD `SD · √(2/B)`; `4 · SD / √B` is about 2.8 σ of it, the same
  false-alarm level as the old rule.
- SD per cell is the sample SD over **every existing single build** with the same `corpus_sha256`,
  `vectors_sha256` and an unchanged `rlsproof/recall.py` (unchanged since 69b2468, checked with
  `git log 69b2468..HEAD -- rlsproof/recall.py rlsproof/recall_corpus.py rlsproof/stats.py`): the 10
  calibration builds, runs A and B at 69b2468, the attempt-1 builds, runC and runD. Including runD counts the
  heavy tail instead of hiding it. The plan lists each build with its hashes before pooling; a build that
  does not match is left out and named.
- The pooled `tolerance.csv` (with B and the build list), this rule and B are committed in
  `docs/methodology.md` §5 **before** the fresh runs start. That commit is the pre-registration.
- Then two fresh 5-build runs (10 builds) and `recall_agree compare --builds 5`. The result, met or not met,
  is written to methodology §5, CLAUDE.md §12 and the write-up.
- The gate stays a pass count per tenant over all builds; it is not part of agreement.

Code: `recall_agree` gains `--builds B` for `calibrate` (pool single builds; writes B into the tolerance
file) and `compare` (each run argument is a folder of `buildN/` folders; the build count must equal B, else
exit 4). Existing exits are kept: 0 agree, 1 disagree, 4 unreadable input.

## 5. Testing

TDD with pytest, on known inputs:
- `verify`: a temp results folder whose `recall.csv` matches its `recall.jsonl` passes; one changed cell
  fails with the cell named; a folder without `per_cell` is "not checkable", not passed; a placeholder
  matching 0 or 2 rows exits 4; a hand-edited rendered doc fails; a broken `results/` link fails.
- `recall_agree --builds`: means over builds; the √B tolerance; wrong build count exits 4.
- `make verify-results` on the real repo is green at the end of the week.

Reviewers: `ecc:python-reviewer` and `ecc:silent-failure-hunter` (`verify.py`, `recall_agree.py`);
`ecc:doc-updater` for the docs, with a check that every number in the rendered docs comes from a placeholder.

## 6. Exit

`make verify-results`, `make lint`, `make test`, `make probe TARGET=fixed` green; the pre-registered 5-build
agreement pair run and reported (met or not met); every result number in `docs/writeup.md` and
`docs/limits.md` rendered from `results/`; CI green including the new `verify-results` job.
