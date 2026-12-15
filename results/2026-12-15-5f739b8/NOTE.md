# Note

`env.json` has `postgres_image: null`. The run used the local `pgvector/pgvector:pg17` container (`make db`), whose image digest is pinned in the Makefile and in `.github/workflows/ci.yml` (`RLSPROOF_PG_IMAGE`). The recording of the image in `env.json` is in PR #5, which was not merged when this folder was produced. Postgres 17.12, pgvector 1.0.0 are recorded in `env.json`.
