# RLS-Proof RAG: roadmap, skill matrix and layout migration (design)

Date: 2026-12-14. Status: approved in chat on 2026-12-14.
Inputs: [master plan](https://claude.ai/artifact/UDRJ1bnjwjEXctitvLU1Dy),
[evidence ledger](https://claude.ai/artifact/HNtQ4jbsNFyqY4H8pH8J9s), the repo at commit `69b92e4`.

## 1. Problem

`CLAUDE.md` describes the target repo (`app/`, `leakyrag/`, `rlsproof/`, `supabase/`, flaws
F01–F12, a Makefile). The code at `69b92e4` is the v0.1 prototype: `rag/`, `harness/`,
`variants/{fixed,leaky}`, `reports/`, flaws LR-01–LR-10, plain Postgres with a Supabase shim,
and no Makefile. A coding session that trusts `CLAUDE.md` will look for files that do not exist.
There is also no written mapping from the work types in this repo to the Claude Code skills and
agents that should do them.

## 2. Decisions

1. `CLAUDE.md` describes the repo **as it is**, keeps the target layout as the end state, and
   points to the plan for the path between them.
2. `CLAUDE.md` gets a **skill matrix**: one row per work type, with process skill, domain skill,
   reviewer agent and the command that proves the work. Only skills installed on 2026-12-14 are
   listed.
3. A new **Phase 0 (restructure)** runs before master-plan week 1. It changes names and paths
   only. Its exit is that behavior did not change.
4. Flaw IDs move from LR-xx to the master plan's F01–F12. The four v0.1 flaws that are not in
   F01–F12 are kept as an **extended set X01–X04** and reported separately. The headline stays
   "12 planted flaws".
5. Planning lives in `docs/superpowers/plans/`. The roadmap plan details Phase 0 step by step.
   Each later phase gets its own detailed plan when it starts, because its inputs (week-5
   baseline grid, recall numbers) do not exist yet.

## 3. Flaw ID mapping

| v0.1 | Target | v0.1 finding | Status |
|---|---|---|---|
| LR-01 definer RPC | F01 | F-RPC-BYPASS | have |
| LR-02 view without `security_invoker` | F02 | F-VIEW-BYPASS | have |
| LR-07 RLS not forced, owner role | F03 | F-OWNER-BYPASS | have |
| — | F04 Edge Function + service key + body `tenant_id` | — | to build (week 4) |
| LR-09 session-scoped claims on a pooled connection | F05 | F-CLAIMS-BLEED | have (app pool only; Supavisor not yet shown) |
| LR-05 tenant from `user_metadata` | F06 | F-METADATA-TRUST | have; target reads `raw_user_meta_data`, must be re-checked on the real auth schema |
| LR-10 client `p_tenant_id` in a definer function | F07 | F-TENANT-PARAM | partial: F07 is "caller filter argument, no RLS on chunks" |
| — | F08 full-text branch in a definer function | — | to build |
| — | F09 chunk under A points at B's document | — | to build |
| — | F10 group ACL matched by name without tenant | — | to build |
| — | F11 context builder re-fetches with service key | — | to build |
| — | F12 low-recall "fix" switched to definer | — | to build |
| LR-03 revocation ignored | X01 | F-REVOCATION | have (extended) |
| LR-04 group/private visibility ignored | X02 | F-DOC-ACL | have (extended) |
| LR-06 no cascade; chunk policy checks own `tenant_id` only | X03 | F-DELETION | have (extended) |
| LR-08 anon `using (true)` + grant | X04 | F-ANON | have (extended) |

X01 and X03 also seed the week-5 kill-point option (deletion and revocation probes).

## 4. Layout migration

| v0.1 path | Target path | Moved in |
|---|---|---|
| `rag/` | `app/` | Phase 0 |
| `harness/` | `rlsproof/` | Phase 0 |
| `reports/` | `results/legacy-v0.1/` (frozen); new runs write `results/<date>-<sha>/` | Phase 0 |
| none | `Makefile` | Phase 0 |
| `variants/fixed/schema.sql` + `db/00_supabase_shim.sql` | `supabase/migrations/` on the CLI stack | Week 1 |
| `variants/leaky/schema.sql` | `leakyrag/flaws/FNN_name/{flaw.sql,twin.sql,README.md}` + `manifest.json` | Week 3 |

`variants/` stays in Phase 0. Moving the fixed schema needs the real Supabase auth schema
(week 1). Splitting the leaky schema into one migration per flaw is the week-3 work itself.
Doing either in Phase 0 would mix a rename with a behavior change.

The frozen v0.1 reports go to `results/legacy-v0.1/`, not to a `<date>-<sha>` folder: the
commit that produced them is not recorded, and naming one would be an unverified claim.

## 5. Skill matrix design

Columns: work type, process skill (how to work), domain skill (what to know), reviewer agent
(fresh eyes before commit), proof command. Rules:

- Every row starts from `superpowers:brainstorming` when it adds behavior, and from
  `superpowers:systematic-debugging` when something is broken.
- Every row ends with `superpowers:verification-before-completion` and its proof command.
- Security-relevant rows need `superpowers:test-driven-development` (failing pgTAP or pytest
  first), as CLAUDE.md §10 already requires.
- Reviewer agents are named by their exact `subagent_type`.

## 6. Out of scope

- Changing any code behavior (Phase 0 is rename-only).
- Editing the master plan or evidence ledger Claude Docs.
- Detailed step plans for weeks 1–10.

## 7. Success criteria

- A new session that reads `CLAUDE.md` can find every file it names, or sees that the file is
  "target, not yet built" and which phase builds it.
- The plan's Phase 0 can be executed without opening the chat history.
- After Phase 0: `pytest -q` passes, `make bench` exits 1 with every planted finding, and
  `make probe TARGET=fixed` exits 0, all against the same Postgres image as CI.
