# Skill and agent registry

Checked 2026-12-14 against: the session's available-skills listing, the SKILL.md frontmatter under
`~/.claude/plugins/cache/` (superpowers 6.3.0, ecc 2.2.1, ponytail 5.4.0), `~/.claude/skills/`,
`~/.claude/plugins/synced/`, and the session's agent-type list. "Purpose" is quoted or closely
paraphrased from the skill's own `description:` line, not guessed.

Legend: **Exists** = invocable in this session. **misfit** = exists, but does not do what CLAUDE.md §11 uses it for.

## 1. Process skills (superpowers 6.3.0)

| Skill / agent | Exists | Purpose (from its file) | Used for (work type) | Phase(s) | Substitute if missing |
|---|---|---|---|---|---|
| `superpowers:brainstorming` | Y | "Use before any creative work … Explores user intent, requirements and design" | start of any behavior change; contested plan choices | all | — |
| `superpowers:writing-plans` | Y | "Use when you have a spec or requirements for a multi-step task, before touching code" | weekly plans, master execution plan | 2, each week | — |
| `superpowers:subagent-driven-development` | Y | "executing implementation plans with independent tasks in the current session" | executing a written plan | 4 | `superpowers:executing-plans` |
| `superpowers:executing-plans` | Y | "execute in a separate session with review checkpoints" | same, single-threaded | 4 | — |
| `superpowers:using-git-worktrees` | Y | "feature work that needs isolation … before executing implementation plans" | parallel tasks (flaws, baselines) | 4 | — |
| `superpowers:test-driven-development` | Y | "implementing any feature or bugfix, before writing implementation code" | every security behavior (pgTAP / pytest first) | 4 | `ecc:tdd-workflow` |
| `superpowers:systematic-debugging` | Y | "any bug, test failure, or unexpected behavior, before proposing fixes" | failing baseline, flaky probe, Postgres-behavior repro | 1, 4 | — |
| `superpowers:verification-before-completion` | Y | "before claiming work is complete … requires running verification commands" | end of every task | all | `ecc:verification-loop` |
| `superpowers:requesting-code-review` | Y | "completing tasks … before merging to verify work meets requirements" | dispatch reviewer agent | 3, 4 | — |
| `superpowers:receiving-code-review` | Y | "receiving code review feedback … technically questionable" | triage audit / review findings | 3, 4 | — |
| `superpowers:dispatching-parallel-agents` | Y | "2+ independent tasks … without shared state" | parallel reviewers (Phase 3), parallel flaws | 3, 4 | — |
| `superpowers:finishing-a-development-branch` | Y | "implementation is complete, all tests pass … decide how to integrate" | end of each phase | 4 | — |

## 2. Domain skills named in CLAUDE.md §11

| Skill / agent | Exists | Purpose (from its file) | Used for (work type) | Phase(s) | Substitute if missing / misfit |
|---|---|---|---|---|---|
| `ecc:search-first` | Y | "Research-before-coding workflow. Search for existing tools, libraries, and patterns" | prior art, baseline tool selection | 2, wk 5 | — |
| `ecc:postgres-patterns` | Y | "PostgreSQL … schema design, indexing, and security. Based on Supabase best practices" | RLS / migrations / flaws | wk 1, 3–4 | — |
| `ecc:database-migrations` | Y | "migration best practices … rollbacks … PostgreSQL" | `supabase/migrations/` | wk 1 | — |
| `sql-pro` | Y | "Master modern SQL with cloud-native databases" | SQL review | wk 1, 3–4 | — |
| `ecc:security-review` | Y | "adding authentication, handling user input, working with secrets, creating API endpoints" | flaws, release | wk 3–4, 10 | built-in `security-review` |
| `ecc:documentation-lookup` | Y (**misfit here**) | "Use up-to-date library and framework docs via **Context7 MCP**" | "is this Postgres behavior real?" | all | Context7 MCP is not connected in this session. Use Supabase MCP `search_docs` + `web-fetch` agent on primary docs. |
| Supabase MCP `search_docs` | Y | GraphQL search over Supabase docs | Supabase facts | all | — |
| `ecc:python-testing` | Y | "pytest, TDD methodology, fixtures, mocking, parametrization" | probes, stats, oracle tests | 0–8 | — |
| `ecc:python-patterns` | Y | "Pythonic idioms, PEP 8 standards, type hints" | rlsproof code | 0–8 | — |
| `ecc:benchmark-methodology` | Y (**misfit**) | "Use after competitive-platform-analysis … Scores each competitor across nine weighted dimensions (positioning, voice, visual craft…)" | §11 uses it for the recall study | — | Wrong skill (marketing competitor scoring). Use `ecc:benchmark` for latency; stats method is CLAUDE.md §8 + tests on known inputs. |
| `ecc:eval-harness` | Y (**misfit**) | "Formal evaluation framework for **Claude Code sessions** … eval-driven development" | §11 uses it for the recall study | — | Wrong skill for retrieval recall. Drop from that row. |
| `fastapi-pro` | Y | "Build high-performance async APIs with FastAPI" | app API | wk 2 | — |
| `ecc:fastapi-patterns` | Y | "FastAPI patterns for async APIs, dependency injection, Pydantic … security" | app API | wk 2 | — |
| `ecc:docker-patterns` | Y | "Docker and Docker Compose patterns … container security" | baseline runners, `make db` | 0.5, wk 5 | `docker-expert` |
| `ecc:architecture-decision-records` | Y | "Capture architectural decisions … as structured ADRs" | `docs/decision-wk5.md` | wk 5 | — |
| `github-actions-templates` | Y | "production-ready GitHub Actions workflows" | CI, the Action | 0.5, wk 8 | — |
| `sast-configuration` | Y | "Configure Static Application Security Testing (SAST) tools" | SARIF upload / code scanning | wk 8 | `security-scanning-security-sast` |
| `ecc:article-writing` | Y | "articles, guides, blog posts … long-form content" | write-up | wk 9 | — |
| `simple-english:simple-english` | Y | "simple English, plain language, easy words" (synced plugin) | README, docs | wk 9 | — |
| `dataviz` | Y | built-in skill: use before creating any chart | write-up charts | wk 9 | — |
| `ecc:update-docs` | Y (command) | "Update documentation for recent changes" | docs | each phase | `ecc:doc-updater` agent |
| `ecc:git-workflow` | Y | "branching strategies, commit conventions, merge vs rebase" | branches/PRs | 4 | — |
| `upwork-small-jobs:upwork-small-jobs` | Y | "Find small … Upwork jobs … draft short proposals" (synced plugin) | offers, demand test | wk 9–10 | — |

## 3. Reviewer agents named in CLAUDE.md §11

All agent types below appear in this session's Agent list. Purposes are from that list.

| Agent (`subagent_type`) | Exists | Purpose | Used for | Phase(s) | Note / substitute |
|---|---|---|---|---|---|
| `Plan` | Y | "architect agent for designing implementation plans" | plan second opinion | 2–3 | read-only |
| `ecc:database-reviewer` | Y | "PostgreSQL specialist … security … Supabase best practices" | RLS / migration review; DB lens | 3, wk 1–4 | — |
| `ecc:security-reviewer` | Y | "Security vulnerability detection … secrets … OWASP" | flaw review; security lens | 3, wk 3–4 | — |
| `ecc:docs-lookup` | Y (**degraded**) | "use Context7 MCP to fetch current documentation" | fact checks | — | Its tools are `mcp__context7__*`, not connected. Use `web-fetch`. |
| `web-fetch` | Y | fetch and read web pages | primary-source fact re-check | 3 | — |
| `ecc:python-reviewer` | Y | "PEP 8, Pythonic idioms, type hints, security" | rlsproof code | 0–8 | — |
| `ecc:silent-failure-hunter` | Y | "silent failures, swallowed errors, bad fallbacks" | probes / harness; test-quality lens | 3, 4 | — |
| `ecc:performance-optimizer` | Y | "Performance analysis … bottlenecks" | recall latency | wk 7 | — |
| `ecc:rag-pipeline-reviewer` | Y | "RAG pipelines … retrieval quality, chunking, embedding" | app | wk 2 | — |
| `ecc:fastapi-reviewer` | Y | "FastAPI … async correctness … security" | app API | wk 2 | — |
| `ecc:code-reviewer` | Y | "quality, security, and maintainability" | CI, Action, baselines; DevOps lens | 3, 0.5, wk 5, 8 | — |
| `ecc:doc-updater` | Y | "Documentation and codemap specialist" | docs | wk 9 | — |
| `ecc:pr-test-analyzer` | Y | "PR test coverage quality … real bug prevention" | finish branch; test-quality lens | 3, 4 | — |
| `ecc:opensource-sanitizer` | Y | "Scans for leaked secrets, PII … PASS/FAIL report" | before public push | wk 10 | — |

## 4. Not named anywhere, but fit this project

| Skill / agent | Exists | Purpose (from its file / list) | Why it fits | Phase(s) |
|---|---|---|---|---|
| `ecc:planner` (agent) | Y | "Expert planning specialist for complex features" | feasibility lens in Phase 3 | 3 |
| `ecc:architect` (agent) | Y | "system design … technical decision-making" | claims / prior-art lens; kill-point design | 3, wk 5 |
| `ecc:tdd-guide` (agent) | Y | "Test-Driven Development specialist enforcing write-tests-first" | test-quality lens | 3 |
| `ecc:verification-loop` | Y | "verifying a Claude Code session's work before claiming it is complete" | backup to verification-before-completion | all |
| `ecc:benchmark` | Y | "measure performance baselines, detect regressions before/after PRs" | replaces the misfit for latency (E6) | wk 7 |
| `ecc:contract-first` | Y | "API or event schema without field drift" | versioned JSON schemas for `probes.jsonl`, `grid.csv`, `env.json` (D3) | 0.5, wk 6–8 |
| `posix-shell-pro` | Y | "strict POSIX sh scripting for maximum portability" | Makefile recipes on Windows + ubuntu (O4); see baseline suspect 3 | 0, 0.5 |
| `changelog-automation` | Y | "changelog generation from commits … Keep a Changelog" | O10 | wk 8–10 |
| `deployment-pipeline-design` | Y | "multi-stage CI/CD pipelines with approval gates, security checks" | layered CI (O5) | 0.5 |
| `threat-modeling-expert` | Y | "STRIDE, PASTA, attack trees" | red-team of the verifier | 3 |
| `ecc:council` | Y | "four-voice council for … go/no-go calls" | week-5 kill point | wk 5 |
| `ponytail:ponytail-review` | Y | "Quality review of a diff: bugs, security, real load, missing tests, speed, and what to delete" | small-diff review | 4 |
| built-in `security-review` | Y | listed built-in skill | branch security review | 4, 10 |

## 5. Listed but not to be used for this project

| Skill | Why not |
|---|---|
| `ecc:security-scan` | Scans the `.claude/` config with AgentShield, not the repo. Not a secret scanner for history. Use `ecc:opensource-sanitizer` + a pinned gitleaks in CI. |
| `supabase-automation` | Works "via Rube MCP (Composio)", which is not configured. Use the Supabase CLI. |
| `ecc:benchmark-methodology`, `ecc:eval-harness` | Misfits (see §2). |

## 6. CLAUDE.md §11 changes this registry requires (apply in Phase 0.5, not in Phase 1)

1. Recall/stats row: replace `ecc:benchmark-methodology` and `ecc:eval-harness` with `ecc:benchmark` (latency) and `ecc:python-testing` (stats on known inputs).
2. "Is this behavior real?" row: replace `ecc:documentation-lookup` / `ecc:docs-lookup` with Supabase MCP `search_docs` + `web-fetch`, until Context7 is connected.
3. Add `posix-shell-pro` to the CI/Makefile row and `ecc:contract-first` to the rlsproof row.
