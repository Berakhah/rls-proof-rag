# Week 5 design: pinned baselines and the kill-point call

Date: 2026-12-16. Roadmap row: week 5 in `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`.

## Goal

Run three existing tools (Splinter, rlsgrid, SupaShield) over every database-layer LeakyRAG flaw
form and twin. Count the flaws that none of them catches for the right reason. Use that count for
the kill-point call in `docs/decision-wk5.md`.

## Decisions

| ID | Decision | Why |
|----|----------|-----|
| D1 | A flaw is **missed** when no tool flags it for its mechanism. The count is the union over the three tools, per flaw, over the 13 database-layer flaws (F01–F03, F06–F10, F12, X01–X04). The threshold (miss ≤ 2) applies to this count only. F04, F05 and F11 are listed separately as outside these tools' reach. Forms and twins are listed next to it | Chosen by the user. F04, F05 and F11 live in Edge Function or app code, so a database scanner sees no change; counting them would put the miss count at 3 or more before any run. A finding for another reason (for example a performance lint on a flaw's table) does not catch the flaw |
| D2 | The mechanism rule and the tool configs are **pre-registered**: `baselines/mapping.json`, `baselines/rlsgrid.toml` and `baselines/policy.yaml` are committed before the first run | Neither the rule nor the expected ALLOW/DENY values can be fitted to the results (CLAUDE.md rule 2) |
| D3 | The unmodified fixed schema runs first (the baseline run), then every database-layer form and twin, on the scratch Supabase stack, reset to the fixed schema between runs | Chosen by the user. Some Splinter lints cannot fire on the shim. Local only, so rule 7 holds |
| D4 | A tool that crashes or cannot connect gives `error`, never `none`. Any `error` cell blocks the kill-point call | A swallowed error is a missed flaw counted as a miss |
| D5 | Each tool is pinned. Splinter: commit `cc529aa`. rlsgrid (`matte97p/rlsgrid`): PyPI `0.5.7`, wheel sha256 `ccf5992c34bbf65377fde09f74b2396234d9cd521d40f86307f739ae38f9083d`. SupaShield: npm `0.3.0`, commit `ab01656` | Rule 6. Checked against GitHub, PyPI and npm on 2026-12-16 |
| D6 | Out of scope: running baselines in CI, and making any tool catch more | First run is local; the aim is to measure, not to help the baselines |
| D7 | Commands run: `splinter.sql`; `rlsgrid check`; `supashield audit`, `lint` and `test`. A catch from any of them counts for that tool | The command set is fixed before the results are seen |
| D8 | Each scan sees the fixed schema + verifier owner overlay + the form + the manifest seed; the baseline run is the same without the form | F09 and X03 exist only with rows; F03 and F01 need the overlay |
| D9 | A behavioural catch is a reported forbidden `SELECT` on a flaw object. Write breaches are `wrong-reason` | Every flaw here is a read flaw |
| D10 | A tool that skips every probe is `inapplicable`: not a catch, not an `error`, reported with counts | A vacuous clean run is not evidence |
| D11 | F06 and F07 are caught only if every form is caught | A missed form still leaks. Chosen by the user |
| D12 | If any SupaShield `test` probe returns ERROR, its `test` part is not tested: its findings are dropped and its counts are reported; `audit` and `lint` still count | On the fixed schema anon INSERT probes return ERROR on all four tables and 60 of 80 probes are skipped, so `test` gives no evidence either way. Chosen by the user on 2026-12-16 |
| D13 | Splinter 0029 on `public.f06_tenant` (F06 helper form) is not a catch for F06 | The flaw is trusting user-editable metadata; the definer setting only hides it. Unlike F07, removing the definer alone does not close the leak. Chosen by the user on 2026-12-16 |
| D14 | The summary keeps the kill-point count as defined (a flaw with any untested form counts as missed) and splits each missed flaw into "tested and missed" or "not tested" | rlsgrid and SupaShield `test` probed nothing on the fixed schema, so some misses are untested, not undetected. Reporting only. Chosen by the user on 2026-12-16 |

## Layout

- `baselines/pins.json`: versions, hashes, SHAs, install commands, Node and Python versions.
- `baselines/mapping.json`: per flaw, the database objects of the flaw and the check IDs of each tool
  that count as a catch.
- `baselines/rlsgrid.toml`, `baselines/policy.yaml`: tool configs, written against the fixed schema
  and the manifest identities, then left unchanged for every run.
- `baselines/run_splinter.py`, `run_rlsgrid.py`, `run_supashield.py`: take a DSN, write `findings.jsonl`
  with `tool, check_id, object, level, raw`.
- `baselines/grid.py`: findings + mapping + manifest -> `grid.csv`.
- `baselines/run.py`: baseline run, then a loop over the manifest; uses the `leakyrag/stack.py`
  scratch stack.
- `make baselines` replaces the "not built yet" stub.
- Output: `results/<date>-<sha>/baselines/{env.json, raw/, grid.csv}`. `env.json` holds every pin.

## Definer functions in the mapping

Splinter lint 0029 flags any `SECURITY DEFINER` function that `authenticated` can execute. It counts
as a catch for F01, F07, F08 and F12, where the definer setting is the mechanism. For F07 the definer
setting is what makes the caller's filter the only isolation; the twin closes the leak by switching
both functions to `SECURITY INVOKER` and nothing else. Chosen by the user on 2026-12-16.

## Grid cell values

- `caught`: a mapped finding that appears with the flaw and is absent from both the baseline run and
  the twin.
- `wrong-reason`: a finding on the flaw's objects, absent from the baseline run, that is not a catch.
  This includes a mapped finding that also fires on the twin.
- `none`: no such finding.
- `error`: see D4.
- `out-of-reach`: F04, F05 and F11. Not run.

On a twin, any finding absent from the baseline run is a false positive and is reported as such.

## Checks

- pytest on canned tool output: the normalizers, the mapping match, the baseline and twin
  subtraction, the grid, and `error` never becoming `none`. No tools needed.
- One live run per tool is the proof. `make baselines` ends with the miss count and the path of
  `grid.csv`.
- Reviewer: `ecc:code-reviewer`. The mapping and config files get a second read from
  `ecc:security-reviewer`.

## Open facts the plan must verify first

- rlsgrid and SupaShield on a local Supabase stack: neither README says it works there.
- What `rlsgrid.toml` and `policy.yaml` can express for tenant and group isolation.
- rlsgrid and SupaShield READMEs do not mention SECURITY DEFINER, `security_invoker`, pgvector or
  RPC checks. Splinter has lints for definer views and functions (0010, 0028, 0029). Expected, not
  measured: rlsgrid and SupaShield miss most function flaws. The runs decide.
