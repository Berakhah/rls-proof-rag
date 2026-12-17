# Security policy

## Reporting a problem

Open a private advisory: GitHub → this repository → Security → "Report a vulnerability".
Please don't open a public issue for a leak in the fixed app (`app/`, `supabase/`) or in the verifier.

## Planted flaws are intentional

`leakyrag/flaws/` holds deliberately broken SQL and Python: they are the benchmark. Each has a fixed
twin. They are never applied by the app, by `supabase/migrations/` or by the GitHub Action. A flaw
found anywhere else is a bug: please report it.

## What the GitHub Action touches

The action starts its own Postgres container on the runner, bound to 127.0.0.1, and applies your
migrations to it. It never connects to your Supabase project or any other database. It sends
nothing off the runner except the report artifact and, when `upload-sarif` is on, the SARIF file
to your repository's code scanning.

Your migrations run as the Postgres superuser inside that container. On GitHub-hosted runners the
container is discarded after the job. On self-hosted runners, use ephemeral runners, block container
access to cloud metadata, and do not run the action on pull requests from forks.

The action is a regression check. It is not a gate against a malicious contributor. The probes use
fixed identities whose ids are public, and they cover only the paths discovery finds, so a hostile
migration can pass. Require human review of migration changes (for example with CODEOWNERS).

It needs `contents: read` and `security-events: write` and nothing else. It uses no secrets.
