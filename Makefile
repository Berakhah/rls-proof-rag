# Command surface from CLAUDE.md §4. Targets marked "not built yet" exit 2 until their week lands.
PY     ?= uv run python
TARGET ?= fixed
SUPABASE ?= supabase
PROBES ?= 300
PG_IMAGE ?= pgvector/pgvector@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061
PLAN   := docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md

.PHONY: setup lint db test pgtap probe bench recall all e2e leakyrag-selftest leakyrag-stack baselines verify-results

setup:
	uv sync --locked

# Reuse the container if it exists; a bare `docker run` fails on the second call.
# Bound to loopback: the superuser password is the well-known default. Both 127.0.0.1 and ::1,
# because `host=localhost` tries ::1 first on Windows and stalls on every connect if it is not bound.
db:
	docker start rlsp-pg || docker run -d --name rlsp-pg -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:5432:5432 -p "[::1]:5432:5432" $(PG_IMAGE)

lint:
	$(PY) -m ruff check .
	$(PY) -m mypy

test:
	$(PY) -m pytest -q

# Needs the Supabase stack (`supabase db start`) and, for the replay check, `make db` and RAG_DSN.
# Kept out of `make test`, which needs only Postgres.
pgtap: export RLSPROOF_SUPABASE_DSN := $(or $(RLSPROOF_SUPABASE_DSN),host=127.0.0.1 port=54322 user=postgres password=postgres dbname=postgres)
pgtap:
	"$(SUPABASE)" test db
	$(PY) -m pytest -q tests/test_replay_pgtap.py

probe:
	$(PY) -m rlsproof.run --variant $(TARGET) --probes-per-path $(PROBES)

# env.json gets the digest of the image rlsp-pg really runs, not $(PG_IMAGE): an old container may
# hold another one. CI sets the variable itself. With no container it is empty, recorded as null.
# shortcut: assumes RAG_DSN points at rlsp-pg; set RLSPROOF_PG_IMAGE when it points elsewhere.
probe bench recall: export RLSPROOF_PG_IMAGE ?= $(shell docker image inspect -f "{{index .RepoDigests 0}}" $(shell docker inspect -f "{{.Image}}" rlsp-pg))

# Every flaw form must leak exactly as leakyrag/manifest.json says, every twin must be clean.
leakyrag-selftest:
	$(PY) -m leakyrag.selftest

# F04, F05, and every stack form on PostgREST and Supavisor (both pool modes): starts a scratch
# Supabase project, probes it, removes it. STACK_SET=smoke for F01, F02, F06, F07 plus the fixed `search` Edge
# Function on the edge transport (the F04 flaw form runs only in STACK_SET=all); PROBES per path.
leakyrag-stack: export SUPABASE := $(SUPABASE)
leakyrag-stack: export STACK_SET ?= all
leakyrag-stack: export PROBES := $(PROBES)
leakyrag-stack:
	$(PY) -m leakyrag.stack

# The same, plus the randomised leak bound per form; reports go to results/<date>-<sha>/.
bench:
	$(PY) -m leakyrag.selftest --probes-per-path $(PROBES)

# Keeps the leak probes on: recall writes the same fixed.md as probe, and a run with
# --probes-per-path 0 would replace the report that holds the leak bound.
# OUT=<dir> writes a second run elsewhere, for python -m rlsproof.recall_agree (calibrate, compare).
recall:
	$(PY) -m rlsproof.run --variant fixed --probes-per-path $(PROBES) --recall $(if $(OUT),--out $(OUT))

# Three pinned tools over every database-layer flaw and twin, on a scratch Supabase stack.
baselines: export SUPABASE := $(SUPABASE)
baselines:
	$(PY) -m baselines.run

all: lint test bench probe recall e2e

# Real model (downloaded once to .cache/fastembed), ingest, 20 questions judged by row ids.
e2e:
	$(PY) -m app.e2e

# Recompute results tables from raw rows, re-render docs, check results/ links. No database, no LLM.
verify-results:
	$(PY) -m rlsproof.verify check
