# Action demo run

- Demo repo: https://github.com/Berakhah/rls-proof-demo (created from `examples/demo-repo/`, commit `c670d1f`; the recall and result limit migrations were added in `2ba6a41`, the pin was last moved in `5e34fac`)
- Workflow: `.github/workflows/rls-proof.yml`, 10 lines (`tests/test_layout.py` checks ≤ 10)
- Action pinned at: `Berakhah/rls-proof-rag@932e9252fc5da0788a570c21f1c5efc798a51aa8` (release v0.2.0)
- Green run (push, 2026-12-18): https://github.com/Berakhah/rls-proof-demo/actions/runs/50387358013
- Result: exit 0; SARIF uploaded to code scanning. 0 leaks in N = 300 valid probes on each of 8 paths
  (3 RPCs, the table, the view, `context`, `owner_role`, `pooled_session`); 95% upper bound 0.99% per
  path for this probe set. 0 invalid probes, 0 static findings.
- Evidence: the run's `rls-proof` artifact, copied unchanged to
  [results/2026-12-18-932e925-demo/](../results/2026-12-18-932e925-demo/)
  ([migrations.md](../results/2026-12-18-932e925-demo/migrations.md) has the per-path table).

Limits: `env.json` in that run records `git_sha: "nogit"`, because the Action runs from a checkout
without `.git`. The workflow pin above is the record of which Action commit ran.

Earlier runs, with the same leak counts and bounds (the last two had only the first two migrations):

- Before the release: pin `40c05dd` (the merge of PR #18),
  [run 50363858988](https://github.com/Berakhah/rls-proof-demo/actions/runs/50363858988),
  evidence in [results/2026-12-18-40c05dd-demo/](../results/2026-12-18-40c05dd-demo/).
- Week 8 exit: pin `3906895` (the merge of PR #11),
  [run 50129764821](https://github.com/Berakhah/rls-proof-demo/actions/runs/50129764821),
  evidence in [results/2026-12-17-3906895-demo/](../results/2026-12-17-3906895-demo/).
- Before that merge: pin `1278219` on `feat/week-8-action-sarif`,
  [run 50088956703](https://github.com/Berakhah/rls-proof-demo/actions/runs/50088956703),
  evidence in [results/2026-12-17-1278219-demo/](../results/2026-12-17-1278219-demo/).
