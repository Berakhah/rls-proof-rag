# Week 1 (Foundation): design

Date: 2026-12-15. Status: design approved in chat; spec awaiting review.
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
- `anon` has no privileges on these tables, the view or the functions. They are revoked
  explicitly, because Supabase default privileges may grant them.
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
- The shim gains the `extensions` schema, as on Supabase. Migrations do not create that schema.
- The leaky schema takes the new column names but keeps `revoked_at`, which X01 needs. The seed
  revokes by deleting the membership on `fixed`, and by setting `revoked_at` on `leaky`.
- The recall benchmark's inserts move to the new columns.

The leaky run must raise the same 10 findings as before, and the fixed run none.

## pgTAP tests (`supabase/tests/`)

Each is written first and seen to fail. They run under `set local role`, because the stack's
`postgres` role is expected to bypass RLS.

1. Each policy allows and denies as the access rule says: own tenant, other tenant, shared group,
   other group, owner, non-owner.
2. A user whose membership was deleted reads 0 rows, including documents they own.
3. `anon` reads 0 rows or is refused, on every table, the view and every function.
4. An `authenticated` insert fails on every table.
5. A section whose tenant differs from its document is rejected, inserted as `service_role`.
6. Changing the tenant of a document that has sections is rejected.
7. `FORCE` binds a table owner that does not bypass RLS. The test creates that role itself and
   rolls it back.
8. Deleting a user removes the membership, keeps the document and clears its owner.

## Reproductions (`docs/repro.md`, SQL in `docs/repro/`)

Run on the real stack and recorded with versions. A result that contradicts our assumption is
recorded as found, and the design is revisited.

- Definer function, view without `security_invoker`, and bypass-role leaks.
- F06 in both forms: JWT `user_metadata` after `updateUser` and a token refresh, and SQL
  `auth.users.raw_user_meta_data`. Record whether Splinter 0015 matches each.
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

## To verify while planning

- `supabase/setup-cli` can install 3.6.0, and which Postgres image 3.6.0 uses.
- Splinter reports a composite foreign key as indexed with the index we choose.
