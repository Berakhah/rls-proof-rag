# F05 on Supavisor: pool-race runs

Local runs on 2026-12-16 on the scratch stack of `leakyrag/stack.py` (Supabase CLI 3.6.0,
`ghcr.io/supabase/supavisor:2.10.4`, standard ports; other versions in [../env.json](../env.json)).
Each iteration is what `make leakyrag-stack` does for F05: the twin (claims scope local), then the flaw
(scope session), 50 rounds each, on two new pooler clients. Each `.jsonl` row is one round with both backend
pids. Each `.out` starts with three overlap tests: A holds a transaction open and B asks for a backend.
"cpu005" means the Supavisor container was limited with `docker update --cpus 0.05` once the pool had started.

| file | default_pool_size | Supavisor CPU | rounds | invalid (pid mismatch) | code |
|---|---|---|---|---|---|
| `1-pool1-full-cpu.{out,jsonl}` | 1 | not limited | 5000 (50 iterations) | 0 | a6f6eb4 + scratch driver |
| `2-pool1-cpu005.{out,jsonl}` | 1 | 0.05 | 377 (stopped by hand during iteration 3) | 1 | a6f6eb4 + scratch driver |
| `3-pool0-cpu005.{out,jsonl}` | 0 (set by `POOL=0`) | 0.05 | 400 (4 iterations) | 0 | a6f6eb4 + scratch driver |
| `4-pool0-cpu005-50.{out,jsonl}` | 0 (the default of `stack.py` from 68dd431) | 0.05 | 5000 (50 iterations) | 0 | working tree equal to 68dd431, `docs/repro/05_f05_pool_race.py` |

The scratch driver was an earlier copy of `docs/repro/05_f05_pool_race.py`, with the same round and
overlap logic. Run 1 printed `pg_stat_activity` rows that only showed Supavisor's own connections, and
those rows were removed from its `.out` (its `.jsonl` keeps them, in the one field `backends` of invalid rows; there are none).
After these runs, the committed script added the `current_user = authenticated` check of `stack.py` and a
check that the overlap thread finished; `make leakyrag-stack` at 68dd431 ([../stack.md](../stack.md)) makes that role check.
Runs 1 and 2 used the `default_pool_size` 1 that `stack.py` set
at a6f6eb4.

No key or token is stored here.
