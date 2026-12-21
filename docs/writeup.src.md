# Where Supabase + pgvector RAG apps leak across tenants, and how to check yours

You turned on row level security (RLS). Your tables have policies. Then a search got slow, and someone added one line:

```sql
alter function public.match_sections(extensions.vector, text, int) security definer;
```

Now the search function runs as its owner. On Supabase that owner skips RLS. Every signed-in user can retrieve every tenant's chunks, and the chatbot will quote them. Your table policies did not change, and they still pass their tests.

This page is for engineers who ship RAG apps on Supabase and pgvector. It shows where such apps leak, what three existing tools caught, how this repo checks for leaks from database state, and what the check costs in search recall. Every result number links to the file in `results/` that holds it.

## 1. The problem: RLS on tables does not cover every retrieval path

A RAG app reads chunks in more ways than one. It reads them through the table, through views, through search functions (RPCs), through Edge Functions, through a connection pool, and through the step that builds the LLM context. RLS protects a row only on the paths where the caller's own role reads it. Each path can lose that in its own way:

- a function marked `SECURITY DEFINER` runs as its owner, not as the caller;
- a view without `security_invoker = true` reads as the view owner;
- a policy can trust data the user can edit, such as `user_metadata`;
- a pooled connection can keep the last user's claims;
- the answer step can fetch documents again with the service key.

Most of these do not show up when you test the table alone. And a test that reads the chatbot's answer only sees what the model chose to repeat. So this project judges by rows, not by text.

## 2. Where it leaks: 12 flaws, one per path

LeakyRAG is the same app with 12 planted flaws, F01 to F12 (plus 4 extended ones kept from an earlier version). Each flaw has a fixed twin. The full list, with the mechanism and the fix for each, is in [docs/flaws.md](flaws.md).

The table shows one leaking path per flaw from the latest run of each. "Leaked" counts valid probes that returned a chunk the identity may not read. A valid probe is one where exact search confirms its canary chunk is in the true top results.

| Flaw | What is wrong | Path shown | Leaked of valid probes |
|---|---|---|---|
| F01 | search RPC is `SECURITY DEFINER` | `match_sections`, SQL | {{results/2026-12-18-ad4a82e/F01.json | leak_bound.per_cell[rpc:public.match_sections@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F01.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d !nolink}} |
| F02 | view without `security_invoker` | `section_catalog` view, SQL | {{results/2026-12-18-ad4a82e/F02.json | leak_bound.per_cell[view:public.section_catalog@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F02.json | leak_bound.per_cell[view:public.section_catalog@sql].n | | d !nolink}} |
| F03 | API role owns the tables, RLS not forced | `owner_role`, SQL | {{results/2026-12-18-ad4a82e/F03.json | leak_bound.per_cell[owner_role@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F03.json | leak_bound.per_cell[owner_role@sql].n | | d !nolink}} |
| F04 | Edge Function uses the service key, trusts `tenant_id` from the body | Edge Function | {{results/2026-12-18-ad4a82e/stack/tx/F04.json | leak_bound.per_cell[edge:search@edge].leak | | d}} of {{results/2026-12-18-ad4a82e/stack/tx/F04.json | leak_bound.per_cell[edge:search@edge].n | | d !nolink}} |
| F05 | session-level `SET` of claims on a pooled connection | `pooled_session`, SQL | {{results/2026-12-18-ad4a82e/F05.json | leak_bound.per_cell[pooled_session@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F05.json | leak_bound.per_cell[pooled_session@sql].n | | d !nolink}} |
| F06 | policy reads `user_metadata` | `match_sections`, SQL | {{results/2026-12-18-ad4a82e/F06.json | leak_bound.per_cell[rpc:public.match_sections@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F06.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d !nolink}} |
| F07 | isolation only by a caller-supplied filter | `match_sections_filtered`, SQL | {{results/2026-12-18-ad4a82e/F07.json | leak_bound.per_cell[rpc:public.match_sections_filtered@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F07.json | leak_bound.per_cell[rpc:public.match_sections_filtered@sql].n | | d !nolink}} |
| F08 | full-text branch of hybrid search is a definer function | `match_sections`, SQL | {{results/2026-12-18-ad4a82e/F08.json | leak_bound.per_cell[rpc:public.match_sections@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F08.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d !nolink}} |
| F09 | chunk of tenant A points at a tenant B document | `match_sections`, SQL | {{results/2026-12-18-ad4a82e/F09.json | leak_bound.per_cell[rpc:public.match_sections@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F09.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d !nolink}} |
| F10 | group ACL matched by name, not by tenant | `match_sections`, SQL | {{results/2026-12-18-ad4a82e/F10.json | leak_bound.per_cell[rpc:public.match_sections@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F10.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d !nolink}} |
| F11 | context builder fetches documents again with the service key | `context` (answer step), SQL | {{results/2026-12-18-ad4a82e/F11.json | leak_bound.per_cell[context@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F11.json | leak_bound.per_cell[context@sql].n | | d !nolink}} |
| F12 | low-recall "fix": vector search made a definer function | `match_sections_vector`, SQL | {{results/2026-12-18-ad4a82e/F12.json | leak_bound.per_cell[rpc:public.match_sections_vector@sql].leak | | d}} of {{results/2026-12-18-ad4a82e/F12.json | leak_bound.per_cell[rpc:public.match_sections_vector@sql].n | | d !nolink}} |

Read the counts in two groups:

- **Definer, ownership and service-key flaws leak on every probe.** F01, F02, F03, F07, F08, F11 and F12 skip RLS for the whole path. So every probe on that path leaks.
- **Policy and data flaws leak on some probes.** F06 and F10 leak only for the identities and documents the bad policy touches. F09 has the fixed policies; its cause is one misfiled row: a tenant A chunk stored under a tenant B document, because the foreign key leaves out `tenant_id`. Access follows the document, so every path that respects RLS shows that chunk to tenant B. All three leak on several paths at once, because the cause sits under every RLS path. The per-flaw reports list each path, for example [F10.md](../results/2026-12-18-ad4a82e/F10.md).

F05 is a timing flaw. It leaks only when the pool hands a used connection to a caller who sends no claims. Its count depends on the pool, so it is not a rate you can carry to your app. F04 runs only on a real Supabase stack ([F04.md](../results/2026-12-18-ad4a82e/stack/tx/F04.md)). Its fixed twin is this repo's own Edge Function.

F12 is worth a second look. It is the flaw people add when they fix low recall (section 6). It has the same cause as F01.

## 3. What three existing tools caught

Before building more of the verifier, we ran three pinned tools over the 13 database-layer flaws: Splinter (the Supabase database linter), SupaShield and rlsgrid. We set the rule before the run: if the tools together missed 2 or fewer, stop building the verifier. They missed more than that ([summary.txt](../results/2026-12-16-e9fd7ff/baselines/summary.txt)), so the build went on. The full record is [docs/decision-wk5.md](decision-wk5.md).

![Baseline coverage per flaw form and tool](charts/baseline-coverage.svg)

Source: [grid.csv](../results/2026-12-16-e9fd7ff/baselines/grid.csv), one cell per flaw form and tool.

Read this result with care. It is not "these tools are bad":

- **Misses are counted across all three tools.** A flaw counts as missed only when no tool flags it for its mechanism. A flaw with two forms (F06, F07) counts as caught only when both forms are caught.
- **Most misses are "not tested", not "cannot detect".** A check for that behavior did not run on this schema. For example, SupaShield's behavior probes ran on {{results/2026-12-16-e9fd7ff/baselines/coverage.csv | run=fixed tool=supashield | probed | d}} items and skipped {{results/2026-12-16-e9fd7ff/baselines/coverage.csv | run=fixed tool=supashield | skipped | d !nolink}} on the fixed schema.
- **rlsgrid was "inapplicable" on this schema.** It skipped every probe ({{results/2026-12-16-e9fd7ff/baselines/coverage.csv | run=fixed tool=rlsgrid | skipped | d}} skipped). That is not a miss.
- **Splinter catches the definer cases.** Its cell for F01 is "{{results/2026-12-16-e9fd7ff/baselines/grid.csv | form=F01 tool=splinter | cell | s}}". Its cell for F10, the group-name flaw, is "{{results/2026-12-16-e9fd7ff/baselines/grid.csv | form=F10 tool=splinter | cell | s}}". A linter reads the catalog. It cannot see that a policy compares the wrong column.

The lesson for your app: run a linter like Splinter. It is cheap and it finds the definer cases. But do not take a clean lint as proof that tenants are isolated.

## 4. How the verifier judges: rows, not text

`rlsproof` probes every retrieval path as each of 6 identities: `A`, `A2` (same tenant, other group), `B` (other tenant, with a group name that matches one of A's), `anon`, `revoked` (membership deleted) and `server` (the app role).

The seed puts canary chunks in each tenant's documents. A canary is a chunk with a unique token. The seed manifest, `leakyrag/manifest.json`, says which identity may read which chunk. The manifest is the ground truth. The policies under test are never the ground truth.

A probe asks one path for a canary as one identity. It records the chunk IDs that come back. If an identity gets a chunk the manifest does not allow, that is a leak. The LLM is never asked. For the `context` path, the verifier also scans the assembled LLM context for canary tokens.

A probe counts only if it is valid. Exact search (a sequential scan, no index) must confirm the canary is in the true top results. Otherwise an HNSW miss could look like "no leak". Invalid probes are reported, never dropped.

Exit codes, so CI can act on the result:

| Exit | Meaning |
|---|---|
| 0 | clean |
| 1 | a leak |
| 2 | the recall gate failed |
| 3 | invalid probes |
| 4 | crash or usage error |

If several apply, the order is 4, then 1, then 3, then 2. The run also writes SARIF for code scanning, and a pgTAP test that replays each table, view or RPC leak over SQL.

## 5. The fixed app: what "0 leaks" means here

The fixed schema in `supabase/migrations/` forces RLS on every tenant table. Its search functions run as the caller. Its views use `security_invoker`. Its policies read tenant and groups from `memberships` by `auth.uid()`, never from a JWT claim or `user_metadata`.

On `match_sections` over direct SQL, the result is {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].leak | | d}} leaks in {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d !nolink}} probes; 95% upper bound {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].upper_95 | | .2% !nolink}} for this probe set.

The bound is `1 - 0.05^(1/N)`. Each path and transport has its own N and its own bound:

| Path | Transport | Leaks | Valid probes (N) | 95% upper bound |
|---|---|---|---|---|
| table `document_sections` | SQL | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[table:public.document_sections@sql].leak | | d}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[table:public.document_sections@sql].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[table:public.document_sections@sql].upper_95 | | .2% !nolink}} |
| view `section_catalog` | SQL | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[view:public.section_catalog@sql].leak | | d}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[view:public.section_catalog@sql].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[view:public.section_catalog@sql].upper_95 | | .2% !nolink}} |
| `match_sections` | SQL | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].leak | | d}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections@sql].upper_95 | | .2% !nolink}} |
| `match_sections_for_tenant` | SQL | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections_for_tenant@sql].leak | | d}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections_for_tenant@sql].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections_for_tenant@sql].upper_95 | | .2% !nolink}} |
| `match_sections_vector` | SQL | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections_vector@sql].leak | | d}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections_vector@sql].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[rpc:public.match_sections_vector@sql].upper_95 | | .2% !nolink}} |
| `context` (answer step) | SQL | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[context@sql].leak | | d}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[context@sql].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[context@sql].upper_95 | | .2% !nolink}} |
| `owner_role` | SQL | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[owner_role@sql].leak | | d}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[owner_role@sql].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[owner_role@sql].upper_95 | | .2% !nolink}} |
| `pooled_session` | SQL | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[pooled_session@sql].leak | | d}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[pooled_session@sql].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/fixed.json | leak_bound.per_cell[pooled_session@sql].upper_95 | | .2% !nolink}} |
| table `document_sections` | PostgREST | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[table:public.document_sections@postgrest].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[table:public.document_sections@postgrest].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[table:public.document_sections@postgrest].upper_95 | | .2% !nolink}} |
| view `section_catalog` | PostgREST | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[view:public.section_catalog@postgrest].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[view:public.section_catalog@postgrest].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[view:public.section_catalog@postgrest].upper_95 | | .2% !nolink}} |
| `match_sections` | PostgREST | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@postgrest].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@postgrest].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@postgrest].upper_95 | | .2% !nolink}} |
| `match_sections_for_tenant` | PostgREST | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_for_tenant@postgrest].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_for_tenant@postgrest].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_for_tenant@postgrest].upper_95 | | .2% !nolink}} |
| `match_sections_vector` | PostgREST | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_vector@postgrest].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_vector@postgrest].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_vector@postgrest].upper_95 | | .2% !nolink}} |
| table `document_sections` | Supavisor, transaction mode | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[table:public.document_sections@supavisor-tx].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[table:public.document_sections@supavisor-tx].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[table:public.document_sections@supavisor-tx].upper_95 | | .2% !nolink}} |
| view `section_catalog` | Supavisor, transaction mode | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[view:public.section_catalog@supavisor-tx].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[view:public.section_catalog@supavisor-tx].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[view:public.section_catalog@supavisor-tx].upper_95 | | .2% !nolink}} |
| `match_sections` | Supavisor, transaction mode | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@supavisor-tx].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@supavisor-tx].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections@supavisor-tx].upper_95 | | .2% !nolink}} |
| `match_sections_for_tenant` | Supavisor, transaction mode | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_for_tenant@supavisor-tx].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_for_tenant@supavisor-tx].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_for_tenant@supavisor-tx].upper_95 | | .2% !nolink}} |
| `match_sections_vector` | Supavisor, transaction mode | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_vector@supavisor-tx].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_vector@supavisor-tx].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[rpc:public.match_sections_vector@supavisor-tx].upper_95 | | .2% !nolink}} |
| Edge Function `search` | Edge | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[edge:search@edge].leak | | d}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[edge:search@edge].n | | d !nolink}} | {{results/2026-12-18-ad4a82e/stack/tx/fixed.json | leak_bound.per_cell[edge:search@edge].upper_95 | | .2% !nolink}} |

SQL rows: [fixed.md](../results/2026-12-18-ad4a82e/fixed.md). PostgREST, Supavisor and Edge rows: [stack/tx/fixed.md](../results/2026-12-18-ad4a82e/stack/tx/fixed.md).

What these numbers do not say: they do not say the app cannot leak. They bound the leak rate for these identities, queries and paths. A path the probes do not reach is not covered. Probes that the database refused ("denied") or whose row was deleted ("gone") are reported next to N but are not in it.

## 6. Recall: the cost of RLS on an HNSW index

RLS has a cost you will feel before you see any leak. pgvector filters rows after the HNSW index scan, and an RLS policy is a filter. With `hnsw.ef_search = 40` and iterative scans off (pgvector's default before 1.0), the index returns about 40 candidates. Then RLS removes the ones the caller may not read. A small tenant can end up with almost nothing.

The study uses 3 tenants of different sizes, the real embedding model and an exact scan as ground truth. It measures vector search only. `match_sections` is hybrid (vector plus full text), and hybrid recall is not measured. pgvector 1.0 turns iterative scans on by default (`strict_order`); no cell measures that setting alone. For the tiny tenant with `ef_search = 40` and iterative scans off, mean recall@10 was {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=tiny setting=ef40 | mean_recall | .1%}}. That is the moment someone makes the search function `SECURITY DEFINER` to "fix" it, which is F12.

![Full recall per tenant and setting](charts/recall-full-rate.svg)

Source: [recall.csv](../results/2026-12-18-48250cb-recall/solo/recall.csv), {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=tiny setting=iterative | queries | d !nolink}} queries per cell.

The first step that keeps RLS is iterative index scans (`hnsw.iterative_scan = relaxed_order`), set on the search function itself. The scan keeps going until it has enough rows that pass the filter. That helps a lot, but it was not enough. The repo's recall gate asks that the lower Wilson bound of full recall be at least 0.90 for every tenant. With iterative scans alone, the tiny tenant passed in {{results/2026-12-17-69b2468/calibration/gate.csv | tenant=tiny | passes | d}} of {{results/2026-12-17-69b2468/calibration/gate.csv | tenant=tiny | builds | d !nolink}} index builds and the large tenant in {{results/2026-12-17-69b2468/calibration/gate.csv | tenant=large | passes | d}} of {{results/2026-12-17-69b2468/calibration/gate.csv | tenant=large | builds | d !nolink}}.

There were two causes. Raising `hnsw.ef_search` alone did not fix them in our exploratory builds (those are not in `results/`):

- **The scan stops too early.** It ends when it has 10 rows the caller may read. Better rows can come later, because `relaxed_order` returns rows slightly out of order. The fix is to fetch 4 times as many candidates, sort them by distance and keep the best 10.
- **The index graph was not good enough.** We rebuilt it with `ef_construction = 200` (the default is 64).

There is a trap in the sort. Postgres believes that the index returns rows in order, so `order by distance` may sort only part of the list. `order by distance + 0` forces a full sort.

We wrote down the pass rule, then made 10 fresh builds. Every tenant passed in all of them: tiny {{results/2026-12-18-48250cb-recall/gate.csv | tenant=tiny | passes | d}}, small {{results/2026-12-18-48250cb-recall/gate.csv | tenant=small | passes | d}} and large {{results/2026-12-18-48250cb-recall/gate.csv | tenant=large | passes | d}} of {{results/2026-12-18-48250cb-recall/gate.csv | tenant=tiny | builds | d !nolink}}. In one more build that ran alone, the share of queries with full recall@10 was:

| Tenant | Iterative scans alone | Shipped search | p50, iterative alone | p50, shipped |
|---|---|---|---|---|
| tiny | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=tiny setting=iterative | full_rate | .1%}} | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=tiny setting=shipped | full_rate | .1%}} | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=tiny setting=iterative | p50_ms | .1f !nolink}} ms | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=tiny setting=shipped | p50_ms | .1f !nolink}} ms |
| small | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=small setting=iterative | full_rate | .1%}} | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=small setting=shipped | full_rate | .1%}} | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=small setting=iterative | p50_ms | .1f !nolink}} ms | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=small setting=shipped | p50_ms | .1f !nolink}} ms |
| large | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=large setting=iterative | full_rate | .1%}} | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=large setting=shipped | full_rate | .1%}} | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=large setting=iterative | p50_ms | .1f !nolink}} ms | {{results/2026-12-18-48250cb-recall/solo/recall.csv | tenant=large setting=shipped | p50_ms | .1f !nolink}} ms |

Both columns use the rebuilt index, so the left one is already better than it was before the fix. The price is time. The smaller the tenant, the more of the index the scan must read to find its rows.

Does the study repeat? We tested this before the fix. With one build per run, two runs did not agree within the tolerance set in advance ([runC](../results/2026-12-17-893a4ea-confirm/runC/recall.csv), [runD](../results/2026-12-17-893a4ea-confirm/runD/recall.csv), [tolerance.csv](../results/2026-12-17-69b2468/calibration/tolerance.csv)). That result stands: see [docs/methodology.md](methodology.md) section 5. We then pre-registered a new rule: a run is the mean of 5 builds. Two fresh 5-build runs met it; [compare.txt](../results/2026-12-18-438d515-agree/compare.txt) says "agree". That is one pair of runs. It does not prove the means are stable.

What to take from this: if your tenants are small next to the whole table, measure recall per tenant, as each tenant's user. Turn on iterative scans, fetch more candidates than you need and sort them again. And never trade RLS for recall.

## 7. Check your own app

The verifier ships as a GitHub Action. This is the whole workflow in the demo repo, 10 lines:

```yaml
on: [push, pull_request]
jobs:
  rls-proof:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    permissions: { contents: read, security-events: write }
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with: { persist-credentials: false }
      - uses: Berakhah/rls-proof-rag@932e9252fc5da0788a570c21f1c5efc798a51aa8 # v0.2.0
```

The Action starts a throwaway Postgres on the runner and applies your migrations. It seeds canaries, discovers the retrieval paths and probes each one as every identity. It never connects to your Supabase project. Your schema must follow a small contract: the four tables, `document_sections.embedding` as `vector(384)`, and `match_sections(vector, text, integer)`. `match_sections` and `document_sections` must also be reachable by the API roles. Otherwise the Action exits 4 and names what is missing.

On the demo repo, `match_sections` had {{results/2026-12-18-932e925-demo/migrations.json | leak_bound.per_cell[rpc:public.match_sections@sql].leak | | d}} leaks in {{results/2026-12-18-932e925-demo/migrations.json | leak_bound.per_cell[rpc:public.match_sections@sql].n | | d !nolink}} probes; 95% upper bound {{results/2026-12-18-932e925-demo/migrations.json | leak_bound.per_cell[rpc:public.match_sections@sql].upper_95 | | .2% !nolink}} for this probe set. The other paths are in [migrations.md](../results/2026-12-18-932e925-demo/migrations.md). The run details are in [docs/action-demo.md](action-demo.md).

A leak fails the job. It also puts a SARIF result in code scanning. On pull requests from forks the SARIF upload is skipped, because GitHub does not let them write code scanning results; the job summary says so. For a table, view or RPC leak it writes a pgTAP test that replays it.

## 8. Limits

Read [docs/limits.md](limits.md) before you rely on any number here. The main ones:

- **"0 leaks" is a bound for one probe set.** It covers the 6 identities, the seeded queries and the paths the verifier discovers. A hostile migration can behave well for these fixed identities only. Keep human review on migration changes.
- **Most probes run on plain Postgres with a Supabase shim.** The shim fakes the roles and `auth.uid()`. PostgREST, Supavisor and the Edge Function run only in the scratch Supabase stack. F05 was tested through Supavisor with one server connection only ([stack.md](../results/2026-12-18-ad4a82e/stack/stack.md)).
- **The `server` identity's context probe checks row IDs only.** It does not read the assembled context for that identity.
- **Recall was measured on one corpus and one model.** The gate still fails on the shipped setting. Recall of hybrid search (vector plus full text) is not measured.
- **The baseline comparison is for this schema.** Most misses were checks that did not run, not checks that cannot work.
