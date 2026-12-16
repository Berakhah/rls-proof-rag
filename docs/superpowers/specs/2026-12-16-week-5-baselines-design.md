# Week 5 design: pinned baselines and the kill-point call

Date: 2026-12-16. Roadmap row: week 5 in `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`.

## Goal

Run three existing tools (Splinter, rlsgrid, SupaShield) over every LeakyRAG flaw form and twin.
Count the flaws that none of them catches for the right reason. Use that count for the kill-point
call in `docs/decision-wk5.md`.

## Decisions

| ID | Decision | Why |
|----|----------|-----|
| D1 | A flaw is **missed** when no tool flags it for its mechanism. The count is the union over the three tools, per flaw, over the 16 flaws (F01–F12, X01–X04). Forms and twins are listed next to it | Chosen by the user. A finding for another reason (for example F07 flagged only as "definer function") does not catch the flaw |
| D2 | The mechanism rule is **pre-registered**: `baselines/mapping.json` is committed before the first run | The rule cannot be fitted to the results (CLAUDE.md rule 2) |
| D3 | Every form and twin runs on the scratch Supabase stack, reset to the fixed schema between forms | Chosen by the user. Some Splinter lints cannot fire on the shim. Local only, so rule 7 holds |
| D4 | A tool that crashes or cannot connect gives `error`, never `none`. Any `error` cell blocks the kill-point call | A swallowed error is a missed flaw counted as a miss |
| D5 | Each tool is pinned: Splinter `cc529aa`, rlsgrid `ebce4fa` (PyPI `rlsgrid`, version recorded at run time), SupaShield `ab01656` (npm `supashield`, version recorded at run time) | Rule 6. SHAs come from the tool pages read on 2026-12-16; the plan re-checks them before the run |
| D6 | Out of scope: running baselines in CI, and making any tool catch more | First run is local; the aim is to measure, not to help the baselines |

## Layout

- `baselines/pins.json`: SHAs, install commands, Node and Python versions.
- `baselines/mapping.json`: per flaw, the check IDs of each tool that count as a catch.
- `baselines/run_splinter.py`, `run_rlsgrid.py`, `run_supashield.py`: take a DSN, write `findings.jsonl`
  with `tool, check_id, object, level, raw`.
- `baselines/grid.py`: findings + mapping + manifest -> `grid.csv`.
- `baselines/run.py`: loop over the manifest; uses the `leakyrag/stack.py` scratch stack.
- `make baselines` replaces the "not built yet" stub.
- Output: `results/<date>-<sha>/baselines/{env.json, raw/, grid.csv}`. `env.json` holds every pin.

## Grid cell values

`caught` (a finding matches the mapping), `wrong-reason` (a finding on the flaw's objects, not in the
mapping), `none`, `error`. On a twin, any finding is a false positive and is reported as such.

## Checks

- pytest on canned tool output: the normalizers, the mapping match, the grid, and `error` never
  becoming `none`. No tools needed.
- One live run per tool is the proof. `make baselines` ends with the miss count and the path of
  `grid.csv`.
- Reviewer: `ecc:code-reviewer`. The mapping file gets a second read from `ecc:security-reviewer`.

## Open facts the plan must verify first

- rlsgrid and SupaShield on a local Supabase stack: neither README says it works there.
- SupaShield needs a `policy.yaml`: generate it from the manifest identities.
- Neither README mentions SECURITY DEFINER, `security_invoker`, pgvector or RPC checks.
  Expected: most function flaws go uncaught. That is a prediction; the runs decide.
- Tool-reported SHAs: re-check on the day of the run.
