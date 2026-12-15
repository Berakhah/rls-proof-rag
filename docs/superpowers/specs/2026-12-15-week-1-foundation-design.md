# Week 1 (Foundation): design

Date: 2026-12-15. Status: approved; amended after review the same day.
Roadmap row: week 1 in `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`.

## Goal

Move the fixed schema to `supabase/migrations/` on the real Supabase stack, with a pgTAP test for
every policy. The v0.1 verifier must keep working all week.

## Decisions

| # | Decision | Reason |
|---|---|---|
| C1 | Policies read tenant and groups from `memberships`, keyed by `(select auth.uid())` | A JWT claim stays valid until the token refreshes, so a revoked user could keep reading |
| C7 | Revoking access deletes the `memberships` row. The fixed schema has no `revoked_at` | One rule, and no predicate to forget |
| W1 | Tenant match on sections is a composite foreign key, not a trigger | Applies to every role, also blocks a tenant change on a document that has chunks, needs no function |
| W2 | Document access is "same tenant AND (owner OR shared group)". `sensitivity` is dropped | One rule that fails closed; no rule ever used `sensitivity` |
| W3 | The verifier stays on plain Postgres plus the shim until week 3 | Rebuilding its scratch databases on the CLI stack would be redone when week 3 splits the leaky schema |
| W4 | Supabase CLI 3.6.0, installed beside 2.119.0 | No v2 config to migrate; local by default; hosted changes need consent |
| W5 | Deleting a user deletes their memberships and sets `documents.owner_id` to null | Shared documents survive. Private ones become readable only by `service_role` |

## Schema

| Table | Columns that change | Constraints |
|---|---|---|
| `memberships` | `groups` becomes `group_ids text[] not null default '{}'`; `revoked_at` removed | `user_id` references `auth.users` on delete cascade |
| `documents` | `visibility` and `group_name` become `acl_groups text[] not null default '{}'`; `owner_id` becomes nullable | `unique (id, tenant_id)`; `owner_id` references `auth.users` on delete set null |
| `document_sections` | none | `(document_id, tenant_id)` references `documents (id, tenant_id)` on delete cascade |

Group values are text names, because flaw F10 (week 4) depends on names that collide across tenants.

| Old value | New value |
|---|---|
| `visibility = 'private'` | `acl_groups = '{}'`: owner only |
| `visibility = 'group'` | `acl_groups = '{<group>}'` |
| `visibility = 'tenant'` | `acl_groups = '{everyone}'`; every seeded membership has `everyone` in `group_ids` |

Other rules:

- `vector` is created `with schema extensions` in the first migration.
- Every foreign key has an index that starts with its columns. `memberships_user` is dropped,
  because the primary key already starts with `user_id`.
- RLS is enabled and forced on all four tables. Every `auth.uid()` is written `(select auth.uid())`.
- `memberships`: `authenticated` may select its own rows only, and has no write grant.
- `documents`: readable when the caller has a membership in the document's tenant and either owns
  the document or shares a group. Ownership without a membership gives no access.
- `document_sections`: readable when the parent document is readable.
- The migration revokes every privilege on the tables, view and functions from `public`, `anon`,
  `authenticated` and `service_role`, then grants back only what is needed: `select` to
  `authenticated`, row reads and writes on the tables to `service_role`, and execute on the
  functions to `authenticated`. Reasons: older Supabase projects grant everything on new objects
  to the API roles, RLS does not stop `TRUNCATE`, and a function stays callable through `public`
  when only `anon` is revoked. CLI 3.6.0 still grants them by default (see `docs/repro.md`), which is why the migration
  revokes them. It grants to `service_role` explicitly because the revoke removes those grants too.
- `service_role` cannot execute the retrieval functions (CLAUDE.md §2 rule 4).
- The index for the composite key is `(document_id, tenant_id)`, in that order. Splinter flags the
  reverse order.
- The retrieval functions and the view keep their v0.1 behavior and 256-dimension embeddings.

**Behavior change:** an owner can now read their own document without being in its group, as long
as they are an active member. The oracle in `rlsproof/seed.py` changes to the same rule, written
from the seed data and not from the policies.

## Verifier on plain Postgres

- `supabase/migrations/` is the only copy of the fixed schema. `variants/fixed/schema.sql` is
  removed; `variants/fixed/settings.json` stays.
- `app/db.py::create_database` builds `fixed` from the shim, then the migrations in file-name
  order, then a verifier-only overlay. `leaky` is still the shim plus `variants/leaky/schema.sql`.
- The overlay lives in `db/`. It makes `rag_owner` the owner of the app objects and adds
  `rag_owner` to the policies, so the owner-path probe (F03) still tests `FORCE`. Nothing in
  `supabase/` names `rag_owner`.
- The shim creates the `extensions` schema and `vector` inside it, grants usage on the schema, and
  puts it on the database's `search_path`, as on Supabase. Without that, the verifier's `::vector`
  casts fail. `leaky` also gets `vector` from the shim. Migrations do not create the schema.
- The shim copies the older Supabase default privileges for objects that `postgres` creates. A
  pytest then compares the exact grants on `fixed`, so a missing revoke fails. pgTAP on the CLI stack also
  checks every relation in `public` (`supabase/tests/access_test.sql`). `leaky` objects are created by `rag_owner`, so they are not affected.
- The leaky schema takes the new column names but keeps `revoked_at`, which X01 needs. The seed
  revokes by deleting the membership on `fixed`, and by setting `revoked_at` on `leaky`.
- The recall benchmark's inserts move to the new columns.

The leaky run must raise the same 10 findings as before, and the fixed run none.

## pgTAP tests (`supabase/tests/`)

Each is written first and seen to fail. They run under `set local role`, because the stack's
`postgres` role is expected to bypass RLS.

1. Each policy allows and denies as the access rule says: own tenant, other tenant, shared group,
   other group, owner, non-owner. One owner is outside their document's group, because no document
   in the demo corpus covers that case. A unit test covers the same case in the oracle.
2. A user whose membership was deleted reads 0 rows, including documents they own.
3. `anon` reads 0 rows or is refused, on every table, the view and every function.
4. An `authenticated` insert fails on every table, and `anon` and `authenticated` hold no write
   privilege. RLS alone also blocks the insert, so the grants are read from the catalog.
5. A section whose tenant differs from its document is rejected, inserted as `service_role`.
6. Changing the tenant of a document that has sections is rejected.
7. `FORCE` binds a table owner that does not bypass RLS. The test creates that role itself,
   grants it to `postgres` (which is not a superuser), and rolls it back.
8. Deleting a user removes the membership, keeps the document and clears its owner.

## Reproductions (`docs/repro.md`, SQL in `docs/repro/`)

Run on the real stack and recorded with versions. A result that contradicts our assumption is
recorded as found, and the design is revisited.

- Definer function, view without `security_invoker`, and bypass-role leaks.
- F06 in both forms: JWT `user_metadata` after `updateUser` and a token refresh, and SQL
  `auth.users.raw_user_meta_data`. Record whether Splinter 0015 matches each. In a trial the plain
  SQL form did not leak, because `auth.users` has RLS of its own. The same read inside a definer
  helper function did leak, and 0015 did not match it. So the helper form is tested too.
- Whether `postgres` has BYPASSRLS, what default privileges in `public` give `anon`, and whether
  the real `auth.uid()` honors `request.jwt.claims` set by `set_config`.
- The pgvector version on the stack, and the 1.0.0 changelog check (C2).

CLAUDE.md §2 rule 5 gets one exception: flawed SQL may live in `docs/repro/` for a
reproduction. It is never applied by the app, the migrations or CI.

## Tooling and CI

- The CLI version and the Postgres image it uses are pinned and recorded.
- A new CI job starts the local database and runs `supabase test db`. Its action is pinned by
  commit SHA, like the others. The existing jobs stay.
- `make test` stays pytest only, so it still runs without the Supabase stack. A separate make
  target runs the pgTAP tests.
- Splinter is run from a pinned commit.
- F06 with real tokens needs the Auth service, so it runs locally only.

## Document changes

- `CLAUDE.md`: §2 rules 4 and 5, the §3 stack notes, the §4 commands, the §5 "Now" column, the §6
  tables and tenant-match rule, the §7 F09 mechanism if needed, and the §12 phase line.
- Roadmap plan: the week 4 wording for F09, which becomes "the composite foreign key is missing".
- `docs/flaws.md` and `README.md`, where they describe the old columns.
- Master plan: matching edits, added as suggestions for the user to accept.

## Exit

- `supabase test db` passes locally and in CI.
- Splinter on the fixed stack reports 0 `auth_rls_initplan`, 0 `extension_in_public` and
  0 `unindexed_foreign_keys`.
- `docs/repro.md` is written, with versions.
- `make lint`, `make test`, `make bench` and `make probe TARGET=fixed` pass.

## Not in week 1

- 384-dimension embeddings and the `match_sections` rewrite (week 2).
- The six identities, the split of the leaky schema, and probes on the CLI stack (week 3).

## Verified while planning (2026-12-15)

Trials ran on `supabase/postgres:17.11.0.002`, with the migrations of Auth v2.197.0 applied. Task 1 of the
plan moves to the image CLI 3.6.0 uses, and the plan repeats these checks there.

- `supabase/setup-cli` v3.2.0 accepts a fixed version, and 3.6.0 is on npm. Not yet run in CI.
- CLI 3.6.0 uses `supabase/postgres:17.12.0.006`.
- Splinter (commit `cc529aa`) accepts the composite index as ordered above.
- The bare Postgres image has an old `auth.uid()` that ignores `request.jwt.claims`. Auth's own
  migrations replace it, so pgTAP needs the CLI stack and not the bare image.
- Correction (2026-12-15): the expectation that CLI 3.6.0 stops granting default privileges to the API roles was wrong. It still grants them; evidence is the "Default privileges in public" section of `docs/repro.md`.
- C2: pgvector 1.0.0 (2026-12-08) enables iterative index scans by default for HNSW. CLAUDE.md §3
  says they are off by default, which holds only before 1.0.0. The Supabase image has 0.8.2.
