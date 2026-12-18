# RLS-Proof RAG v0.2.0

RLS-Proof RAG checks whether a Supabase + pgvector RAG app returns a chunk to someone who may not read it. It judges by the rows the database returns, not by what a chatbot says.

This is the first tagged release. "v0.1" in this repo means the untagged prototype; its results are frozen in [results/legacy-v0.1/](../results/legacy-v0.1/).

## What you get

- **A GitHub Action** that applies your migrations to a throwaway Postgres on the runner and probes every retrieval path it finds as six identities. It never connects to your Supabase project.
- **LeakyRAG**, a benchmark of 16 planted permission flaws (F01–F12, X01–X04), each with a fixed twin. See [flaws.md](flaws.md).
- **A fixed multi-tenant RAG app and schema** to compare yours with.
- **A write-up** of where these apps leak and how to check yours: [writeup.md](writeup.md).

## Use it

Add this step after `actions/checkout`. The README has the full 10-line workflow.

```yaml
      - uses: Berakhah/rls-proof-rag@v0.2.0
```

A tag can be moved. To fix the exact code, pin the commit that the release page shows for this tag.

Your schema must follow a small contract, listed in [limits.md](limits.md) under "The Action". If it does not, the Action exits 4 and names what is missing.

## Results for this release

The fixed schema with all four migrations, at the release candidate commit `ad4a82e`. Every path in a row had the same counts; the link opens the report.

| Paths | Transport | Number of paths | Leaks per path | Valid probes per path | 95% upper bound per path |
|---|---|---|---|---|---|
| table, view, 3 search functions, answer context, table-owner role, pooled session | direct SQL | 8 | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].leak | | d}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].upper_95 | | .2% !nolink}} |
| table, view, 3 search functions | PostgREST | 5 | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@postgrest].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@postgrest].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@postgrest].upper_95 | | .2% !nolink}} |
| table, view, 3 search functions | Supavisor, transaction mode | 5 | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@supavisor-tx].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@supavisor-tx].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@supavisor-tx].upper_95 | | .2% !nolink}} |
| table, view, 3 search functions | Supavisor, session mode | 5 | {{results/2026-12-18-ad4a82e/stack/session/fixed.json | leak_bound.per_cell[rpc:public.match_sections@supavisor-session].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/session/fixed.json | leak_bound.per_cell[rpc:public.match_sections@supavisor-session].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/session/fixed.json | leak_bound.per_cell[rpc:public.match_sections@supavisor-session].upper_95 | | .2% !nolink}} |
| `search` function | Edge Function | 1 | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[edge:search@edge].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[edge:search@edge].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[edge:search@edge].upper_95 | | .2% !nolink}} |

This bounds the leak rate for this probe set. It is not proof that an app cannot leak.

**Search quality.** The rule was written down before the runs: for every tenant size, the lower 95% bound on the share of queries with full recall must be at least 0.90. It passed in {{results/2026-12-18-48250cb-recall/gate.csv | tenant=tiny | passes | d}} of {{results/2026-12-18-48250cb-recall/gate.csv | tenant=tiny | builds | d !nolink}} fresh index builds for the smallest tenant (0.5% of rows), {{results/2026-12-18-48250cb-recall/gate.csv | tenant=small | passes | d}} of {{results/2026-12-18-48250cb-recall/gate.csv | tenant=small | builds | d !nolink}} for the 3% tenant and {{results/2026-12-18-48250cb-recall/gate.csv | tenant=large | passes | d}} of {{results/2026-12-18-48250cb-recall/gate.csv | tenant=large | builds | d !nolink}} for the 25% tenant. Those builds ran before the result limit was added. One more build in this release's run, with the limit in place, passed too: the lower bound was {{results/2026-12-18-ad4a82e/recall.csv | tenant=tiny setting=shipped | full_lo | .3f}}, {{results/2026-12-18-ad4a82e/recall.csv | tenant=small setting=shipped | full_lo | .3f !nolink}} and {{results/2026-12-18-ad4a82e/recall.csv | tenant=large setting=shipped | full_lo | .3f !nolink}}.

## If you already use the schema

Two migrations are new since the first demo:

- **`20261218000000_recall.sql`** rebuilds the vector index and changes the search function so small tenants get their true top results. Searches for small tenants are slower ([limits](limits.md)). It blocks reads and writes on `document_sections` until it finishes. On a large live table, build the new index with `create index concurrently` first and swap it in.
- **`20261218100000_result_cap.sql`** caps one search at 200 results, or 50 for `match_sections_for_tenant`. A larger or null `match_count` returns the maximum and raises no error. It limits results per call, not how often a caller may call.

## Know before you rely on it

- Most checks run on plain Postgres with a small Supabase stand-in. PostgREST, Supavisor and the Edge Function were tested on a local Supabase stack, not on a hosted project. That stack ran pgvector {{results/2026-12-18-ad4a82e/stack/env.json | pgvector | | s}}; the direct SQL probes and the recall runs used {{results/2026-12-18-ad4a82e/env.json | pgvector | | s}}.
- The tool comparison with Splinter, SupaShield and rlsgrid ran on 16 December, before the two new migrations. It was not repeated.
- Tenants below 0.5% of the table were not tested for recall.
- A pull request author can game the check, because the probe identities are public. Keep human review of migration changes.

The full list is in [limits.md](limits.md). To report a security problem, see [SECURITY.md](../SECURITY.md).
