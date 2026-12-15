# Command surface from CLAUDE.md §4. Targets marked "not built yet" exit 2 until their week lands.
PY     ?= uv run python
TARGET ?= fixed
SUPABASE ?= supabase
PROBES ?= 3000
PG_IMAGE ?= pgvector/pgvector@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061
PLAN   := docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md

.PHONY: setup lint db test pgtap probe bench recall all e2e leakyrag-selftest baselines verify-results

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

# Needs the Supabase stack: run `supabase db start` first. Kept out of `make test`, which needs only Postgres.
pgtap:
	"$(SUPABASE)" test db

probe:
	$(PY) -m rlsproof.run --variant $(TARGET) --leak-probes $(PROBES)

# The leaky variant must be caught: rlsproof exits 1 there, so bench succeeds only on exit 1.
# The check is in Python because `; test $$? -eq 1` inverts when make runs recipes with cmd.exe.
# Exit 1 alone is not enough: a Python crash (DB down, import error) also exits 1. So the
# summary line that main() prints after a full run must be there too.
bench:
	$(PY) -c "import subprocess, sys; p = subprocess.run([sys.executable, '-m', 'rlsproof.run', '--variant', 'leaky', '--leak-probes', '$(PROBES)'], capture_output=True, text=True); print(p.stdout, p.stderr); sys.exit(not (p.returncode == 1 and ' finding(s)' in p.stdout))"

# Keeps the leak probes on: recall writes the same fixed.md as probe, and a run with
# --leak-probes 0 would replace the report that holds the leak bound.
recall:
	$(PY) -m rlsproof.run --variant fixed --leak-probes $(PROBES) --recall

all: lint test bench probe recall e2e

# Real model (downloaded once to .cache/fastembed), ingest, 20 questions judged by row ids.
e2e:
	$(PY) -m app.e2e

leakyrag-selftest baselines verify-results:
	@$(PY) -c "import sys; print('make $@: not built yet; see $(PLAN)'); sys.exit(2)"
