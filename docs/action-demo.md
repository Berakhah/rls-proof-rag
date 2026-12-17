# Action demo run (week 8 exit)

- Demo repo: https://github.com/Berakhah/rls-proof-demo (created from `examples/demo-repo/`, commit `c670d1f`; repinned in `a2eecd0`)
- Workflow: `.github/workflows/rls-proof.yml`, 10 lines (`tests/test_layout.py` checks ≤ 10)
- Action pinned at: `Berakhah/rls-proof-rag@39068950b4edcb44ddaa015cfde5bb9c5b57346c` (the merge of PR #11 into `main`)
- Green run (push, 2026-12-17): https://github.com/Berakhah/rls-proof-demo/actions/runs/50129764821
- Result: exit 0; SARIF uploaded to code scanning. 0 leaks in N = 300 valid probes on each of 8 paths
  (3 RPCs, the table, the view, `context`, `owner_role`, `pooled_session`); 95% upper bound 0.99% per
  path for this probe set. 0 invalid probes, 0 static findings.
- Evidence: the run's `rls-proof` artifact, copied unchanged to
  [results/2026-12-17-3906895-demo/](../results/2026-12-17-3906895-demo/)
  ([migrations.md](../results/2026-12-17-3906895-demo/migrations.md) has the per-path table).

Limits: `env.json` in that run records `git_sha: "nogit"`, because the Action runs from a checkout
without `.git`. The workflow pin above is the record of which Action commit ran.

Earlier run, before the merge: pin `1278219` on `feat/week-8-action-sarif`,
[run 50088956703](https://github.com/Berakhah/rls-proof-demo/actions/runs/50088956703),
evidence in [results/2026-12-17-1278219-demo/](../results/2026-12-17-1278219-demo/). Same counts.
