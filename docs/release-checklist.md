# Release checklist: v0.2.0

## Done before the release pull request

- [x] Secrets and personal data: gitleaks over the full Git history of both public repos and over the public CI artifacts found none. A separate review of the tracked files found no secrets.
- [x] Full CI run on the release candidate `ad4a82e`, including the recall gate and the complete Supabase stack set: [run 50375165111](https://github.com/Berakhah/rls-proof-rag/actions/runs/50375165111).
- [x] Evidence copied unchanged from that run to [results/2026-12-18-ad4a82e/](../results/2026-12-18-ad4a82e/).
- [x] `make verify-results` reports no drift.
- [x] Version set to 0.2.0 in `pyproject.toml` and `uv.lock`.

## Done at the release

- [x] Merge the release pull request and wait for the full CI run on `main` to pass: [run 50382440009](https://github.com/Berakhah/rls-proof-rag/actions/runs/50382440009) on `932e925`.
- [x] Check that `app/`, `rlsproof/`, `supabase/`, `leakyrag/`, `action.yml` and `uv.lock` are the same at the merge commit as at `ad4a82e`: `git diff --stat ad4a82e HEAD -- app rlsproof supabase leakyrag action.yml uv.lock` prints nothing.
- [x] Turn on private vulnerability reporting (repository Settings, Advanced Security). `SECURITY.md` sends people there.
- [x] Create the annotated tag `v0.2.0` on the merge commit and push it.
- [x] Publish the GitHub release: [v0.2.0](https://github.com/Berakhah/rls-proof-rag/releases/tag/v0.2.0). Link to `docs/release-notes-v0.2.0.md` at the tag, because its relative links do not work on the release page.
- [x] Point the demo repo at the tagged commit and confirm its run passes: [run 50387358013](https://github.com/Berakhah/rls-proof-demo/actions/runs/50387358013).
