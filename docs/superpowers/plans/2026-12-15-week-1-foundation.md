# Week 1 Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the fixed schema to `supabase/migrations/` on the real Supabase stack, with pgTAP tests for every policy, while the v0.1 verifier keeps working.

**Architecture:** One migration holds the fixed schema. `supabase test db` tests it on the CLI stack. The verifier replays the same file on plain Postgres, between the shim and a small overlay that makes `rag_owner` the table owner. The leaky schema takes the new column names and keeps its 10 flaws.

**Tech Stack:** Supabase CLI 3.6.0, Postgres 17, pgvector, pgTAP, Splinter at `cc529aa`, Python 3.12, psycopg 3, pytest, GNU make, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-15-week-1-foundation-design.md`

## Global Constraints

- Branch: `feat/week-1-foundation`. One commit per task, conventional commit messages, each ending with `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- CLAUDE.md §2 applies. Never write "leak-proof", "secure" or "guaranteed". Never type a result by hand.
- Nothing in `supabase/` names `rag_owner`. Flawed SQL lives only in `variants/leaky/` and `docs/repro/`.
- The leaky run must raise the same 10 findings as before; the fixed run must raise none.
- `make test` stays pytest only. pgTAP runs through `make pgtap`.
- Makefile recipes must work under both `sh` and `cmd.exe`: no `;`, `test` or `$$?`.
- Run steps in Git Bash, with Docker Desktop running, `make db` done, and:
  `export RAG_DSN="host=localhost port=5432 user=postgres password=postgres dbname=postgres"`
- The default `supabase` on this machine stays 2.119.0. Use 3.6.0 through this variable:
  `export SUPABASE="$HOME/AppData/Local/supabase-cli-3.6.0/supabase.exe"`
- No new Python dependency. Embeddings stay at 256 dimensions until week 2.

**What was already tried.** The code in Tasks 2 to 4 ran in a scratch clone on 2026-12-15: 33 of 33 pgTAP tests, 38 of 38 pytest tests, lint, bench and probe. The pgTAP run used `supabase/postgres:17.11.0.002` with Auth's migrations, not the CLI. CLI 3.6.0 itself, its 17.12 image and the CI job are untested.

## File map

| File | Task | Purpose |
|---|---|---|
| `supabase/config.toml`, `supabase/.gitignore` | 1 | CLI project |
| `Makefile` | 1 | `make pgtap` |
| `supabase/migrations/20261215000000_foundation.sql` | 2 | the only copy of the fixed schema |
| `supabase/tests/access_test.sql` | 2 | pgTAP access rules |
| `db/00_supabase_shim.sql`, `db/01_verifier_owner.sql` | 3 | plain-Postgres stand-ins |
| `app/db.py`, `app/corpus.py`, `rlsproof/seed.py`, `rlsproof/recall.py`, `variants/leaky/schema.sql` | 3 | new columns, new oracle rule |
| `variants/fixed/schema.sql` | 3 | removed |
| `tests/test_schema.py` | 3 | file order, exact grants, oracle rule |
| `docs/repro/*`, `docs/repro.md` | 4 | reproductions on the real stack |
| `.github/workflows/ci.yml` | 5 | pgTAP job |
| `CLAUDE.md`, `README.md`, `docs/flaws.md`, `docs/audit/*`, roadmap plan | 6 | docs match the code |

---

### Task 1: Supabase CLI 3.6.0 and the project folder

**Files:**
- Create: `supabase/config.toml`, `supabase/.gitignore` (both written by `supabase init`)
- Modify: `Makefile`

**Interfaces:**
- Produces: `make pgtap`, which runs `$(SUPABASE) test db`; `SUPABASE` defaults to `supabase`. The database container is `supabase_db_rls-proof-rag`.

- [ ] **Step 1: Install 3.6.0 beside 2.119.0 and check its checksum**

```bash
D="$HOME/AppData/Local/supabase-cli-3.6.0"; mkdir -p "$D" && cd "$D"
B=https://github.com/supabase/cli/releases/download/v3.6.0
curl -fsSLO $B/supabase_3.6.0_windows_amd64.zip && curl -fsSLO $B/checksums.txt
grep ' \*\?supabase_3.6.0_windows_amd64.zip$' checksums.txt | sha256sum -c -
unzip -q supabase_3.6.0_windows_amd64.zip && cd - && "$SUPABASE" --version
```

Expected: `supabase_3.6.0_windows_amd64.zip: OK`, then `3.6.0`. Stop if the checksum line is missing or fails.

- [ ] **Step 2: Create the project**

Run: `"$SUPABASE" init` from the repo root. Decline any editor settings.

In `supabase/config.toml` set `project_id = "rls-proof-rag"`, check `major_version = 17` under `[db]`, and set `enabled = false` under `[db.seed]` (week 1 has no `seed.sql`). Leave `auto_expose_new_tables` unset.

- [ ] **Step 3: Add the make target**

In `Makefile`, add below `TARGET ?= fixed`:

```make
SUPABASE ?= supabase
```

Add `pgtap` to the `.PHONY` line, and after the `test` target:

```make
# Needs the Supabase stack: run `supabase db start` first. Kept out of `make test`, which needs only Postgres.
pgtap:
	"$(SUPABASE)" test db
```

- [ ] **Step 4: Start the database and record the versions**

```bash
"$SUPABASE" db start
docker inspect -f '{{.Config.Image}}' supabase_db_rls-proof-rag
docker exec supabase_db_rls-proof-rag psql -U postgres -Atc "select default_version from pg_available_extensions where name = 'vector'" -c "select prosrc from pg_proc where oid = 'auth.uid()'::regprocedure"
```

Expected: an image ending in `supabase/postgres:17.12.0.006`, a pgvector version of 0.8.0 or later, and an `auth.uid()` body that mentions `request.jwt.claims`. If the body has only `request.jwt.claim.sub`, Auth's migrations did not run: use `"$SUPABASE" start` instead, here and in Task 5. Keep the output for Task 4.

- [ ] **Step 5: Commit**

```bash
git add supabase/config.toml supabase/.gitignore Makefile docs/superpowers
git commit -m "build: add Supabase CLI project and make pgtap"
```

---

### Task 2: Fixed schema as a migration, with pgTAP tests

**Files:**
- Create: `supabase/tests/access_test.sql`, `supabase/migrations/20261215000000_foundation.sql`

**Interfaces:**
- Consumes: `make pgtap` and the running stack from Task 1.
- Produces: tables `tenants(id, name)`, `memberships(user_id, tenant_id, group_ids)`, `documents(id, tenant_id, owner_id, title, acl_groups)`, `document_sections(id, document_id, tenant_id, content, embedding, fts)`; view `section_catalog`; functions `match_sections`, `match_sections_for_tenant`, `match_sections_vector` with their v0.1 signatures; policies `memberships_own`, `tenants_member`, `documents_read`, `sections_read`.

- [ ] **Step 1: Write the failing test** in `supabase/tests/access_test.sql`

```sql
-- Access rules of the fixed schema. Run with `supabase test db`.
-- The runner connects as postgres, which has BYPASSRLS, so every check switches role first.
begin;
create extension if not exists pgtap with schema extensions;
select plan(33);

-- Call only after `reset role`.
create function pg_temp.act_as(p_role text, p_user uuid default null) returns void language sql as $$
  select set_config('request.jwt.claims',
                    case when p_user is null then '' else json_build_object('sub', p_user, 'role', p_role)::text end, true),
         set_config('role', p_role, true)
$$;

-- alice, amir, rita: tenant 1. bob: tenant 2, in a group whose name also exists in tenant 1.
insert into auth.users (id, email) values
  ('00000000-0000-4000-8000-00000000a11c', 'alice@example.test'),
  ('00000000-0000-4000-8000-0000000a2a2a', 'amir@example.test'),
  ('00000000-0000-4000-8000-0000000041fa', 'rita@example.test'),
  ('00000000-0000-4000-8000-000000000b0b', 'bob@example.test');
insert into tenants values (1, 'clinic'), (2, 'logistics');
insert into memberships (user_id, tenant_id, group_ids) values
  ('00000000-0000-4000-8000-00000000a11c', 1, '{everyone,clinical}'),
  ('00000000-0000-4000-8000-0000000a2a2a', 1, '{everyone,billing}'),
  ('00000000-0000-4000-8000-0000000041fa', 1, '{everyone,clinical}'),
  ('00000000-0000-4000-8000-000000000b0b', 2, '{everyone,clinical}');
insert into documents (id, tenant_id, owner_id, title, acl_groups) values
  (1, 1, '00000000-0000-4000-8000-00000000a11c', 'tenant-wide',               '{everyone}'),
  (2, 1, '00000000-0000-4000-8000-0000000a2a2a', 'clinical, owner not in it', '{clinical}'),
  (3, 1, '00000000-0000-4000-8000-00000000a11c', 'private to alice',          '{}'),
  (4, 1, '00000000-0000-4000-8000-0000000041fa', 'tenant-wide, by rita',      '{everyone}'),
  (5, 1, '00000000-0000-4000-8000-0000000041fa', 'private to rita',           '{}'),
  (6, 2, '00000000-0000-4000-8000-000000000b0b', 'other tenant, same group',  '{clinical}');
insert into document_sections (id, document_id, tenant_id, content, embedding)
  select id * 10, id, tenant_id, 'canary text', array_fill(0.1::real, array[256])::extensions.vector from documents;
-- Revoke rita the way the app does.
delete from memberships where user_id = '00000000-0000-4000-8000-0000000041fa';

-- 1. Each policy allows and denies as the access rule says.
select pg_temp.act_as('authenticated', '00000000-0000-4000-8000-00000000a11c');
select results_eq('select id from documents order by id', array[1,2,3,4]::bigint[], 'alice: own, tenant-wide and clinical documents');
select results_eq('select id from document_sections order by id', array[10,20,30,40]::bigint[], 'alice: chunks of those documents only');
select results_eq('select id from section_catalog order by id', array[10,20,30,40]::bigint[], 'alice: the view follows her RLS');
select results_eq($$select id from match_sections(array_fill(0.1::real, array[256])::extensions.vector, 'canary', 50) order by id$$,
                  array[10,20,30,40]::bigint[], 'alice: match_sections follows her RLS');
select is_empty($$select id from match_sections_for_tenant(2, array_fill(0.1::real, array[256])::extensions.vector, 'canary', 50)$$,
                'alice: asking for tenant 2 widens nothing');
select results_eq('select id from tenants', array[1]::bigint[], 'alice: her tenant only');
select results_eq('select user_id from memberships', array['00000000-0000-4000-8000-00000000a11c']::uuid[], 'alice: her membership only');
reset role;

select pg_temp.act_as('authenticated', '00000000-0000-4000-8000-0000000a2a2a');
select results_eq('select id from documents order by id', array[1,2,4]::bigint[], 'amir: reads document 2 as owner, outside its group');
select results_eq('select id from document_sections order by id', array[10,20,40]::bigint[], 'amir: same for chunks');
reset role;

select pg_temp.act_as('authenticated', '00000000-0000-4000-8000-000000000b0b');
select results_eq('select id from documents', array[6]::bigint[], 'bob: a group name shared with tenant 1 gives nothing there');
select results_eq('select id from document_sections', array[60]::bigint[], 'bob: same for chunks');
reset role;

-- 2. A removed member reads nothing, including documents they own.
select pg_temp.act_as('authenticated', '00000000-0000-4000-8000-0000000041fa');
select is_empty('select id from documents', 'rita: no documents, not even her own');
select is_empty('select id from document_sections', 'rita: no chunks');
select is_empty('select id from tenants', 'rita: no tenant');
reset role;

-- 3. anon is refused on every path.
select pg_temp.act_as('anon');
select throws_ok('select * from tenants',           '42501', null, 'anon: tenants refused');
select throws_ok('select * from memberships',       '42501', null, 'anon: memberships refused');
select throws_ok('select * from documents',         '42501', null, 'anon: documents refused');
select throws_ok('select * from document_sections', '42501', null, 'anon: document_sections refused');
select throws_ok('select * from section_catalog',   '42501', null, 'anon: view refused');
select throws_ok($$select * from match_sections(array_fill(0.1::real, array[256])::extensions.vector, 'x')$$,
                 '42501', null, 'anon: match_sections refused');
select throws_ok($$select * from match_sections_for_tenant(1, array_fill(0.1::real, array[256])::extensions.vector, 'x')$$,
                 '42501', null, 'anon: match_sections_for_tenant refused');
select throws_ok($$select * from match_sections_vector(array_fill(0.1::real, array[256])::extensions.vector)$$,
                 '42501', null, 'anon: match_sections_vector refused');
reset role;

-- 4. No write grant. RLS alone would also block an insert, and would not block TRUNCATE, so read the grants.
select is_empty($$
  select r, t, p from unnest(array['anon','authenticated']) r,
    unnest(array['tenants','memberships','documents','document_sections','section_catalog']) t,
    unnest(array['INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER']) p
  where has_table_privilege(r, 'public.' || t, p)$$, 'anon and authenticated hold no write privilege');
select pg_temp.act_as('authenticated', '00000000-0000-4000-8000-00000000a11c');
select throws_ok($$insert into tenants values (9, 'x')$$, '42501', null, 'authenticated: insert into tenants refused');
select throws_ok($$insert into memberships values ('00000000-0000-4000-8000-00000000a11c', 2, '{everyone}')$$,
                 '42501', null, 'authenticated: cannot add own membership');
select throws_ok($$insert into documents (id, tenant_id, title) values (9, 1, 'x')$$,
                 '42501', null, 'authenticated: insert into documents refused');
select throws_ok($$insert into document_sections (id, document_id, tenant_id, content, embedding)
  values (99, 1, 1, 'x', array_fill(0.1::real, array[256])::extensions.vector)$$,
                 '42501', null, 'authenticated: insert into document_sections refused');
reset role;

-- 5 and 6. Tenant match holds even for service_role, which bypasses RLS.
select pg_temp.act_as('service_role');
select throws_ok($$insert into document_sections (id, document_id, tenant_id, content, embedding)
  values (99, 6, 1, 'x', array_fill(0.1::real, array[256])::extensions.vector)$$,
                 '23503', null, 'a chunk cannot name another tenant''s document');
select throws_ok('update documents set tenant_id = 2 where id = 1', '23503', null, 'a document with chunks cannot change tenant');
reset role;

-- 8. Deleting a user removes the membership, keeps the document and clears its owner.
delete from auth.users where id = '00000000-0000-4000-8000-00000000a11c';
select is_empty($$select 1 from memberships where user_id = '00000000-0000-4000-8000-00000000a11c'$$, 'deleted user: membership gone');
select results_eq('select id from documents where owner_id is null order by id', array[1,3]::bigint[], 'deleted user: documents kept, owner cleared');

-- 7. FORCE binds an owner that does not bypass RLS. Last, because it changes the owner.
create role pgtap_owner nologin;
grant pgtap_owner to postgres;
grant usage, create on schema public to pgtap_owner;
grant usage on schema extensions to pgtap_owner;   -- pgTAP itself lives there
alter table documents owner to pgtap_owner;
set local role pgtap_owner;
select is_empty('select id from documents', 'FORCE: the owner reads nothing without a policy');
alter table documents no force row level security;
select isnt_empty('select id from documents', 'control: without FORCE the owner reads everything');
reset role;

select * from finish();
rollback;
```

- [ ] **Step 2: Run it and see it fail**

Run: `make pgtap SUPABASE="$SUPABASE"`
Expected: FAIL with `relation "tenants" does not exist`.

- [ ] **Step 3: Write the migration** in `supabase/migrations/20261215000000_foundation.sql`

```sql
-- The fixed schema: what a multi-tenant "chat with your docs" app should ship.
-- The verifier replays this same file on plain Postgres (app/db.py::create_database).

create extension if not exists vector with schema extensions;

create table public.tenants (
  id   bigint primary key,
  name text not null
);

-- Source of truth for who may read what. Revoking access deletes the row.
create table public.memberships (
  user_id   uuid   not null references auth.users (id) on delete cascade,
  tenant_id bigint not null references public.tenants (id),
  group_ids text[] not null default '{}',
  primary key (user_id, tenant_id)
);

-- acl_groups = '{}' means owner only. 'everyone' is the group every member of a tenant has.
create table public.documents (
  id         bigint primary key,
  tenant_id  bigint not null references public.tenants (id),
  owner_id   uuid references auth.users (id) on delete set null,
  title      text   not null,
  acl_groups text[] not null default '{}',
  unique (id, tenant_id)
);

-- The composite key stops a chunk from naming another tenant's document, for every role.
create table public.document_sections (
  id          bigint primary key,
  document_id bigint not null,
  tenant_id   bigint not null references public.tenants (id),
  content     text   not null,
  embedding   extensions.vector(256) not null,
  fts         tsvector generated always as (to_tsvector('english', content)) stored,
  foreign key (document_id, tenant_id) references public.documents (id, tenant_id) on delete cascade
);

create index document_sections_embedding_hnsw on public.document_sections
  using hnsw (embedding extensions.vector_cosine_ops);
create index document_sections_fts on public.document_sections using gin (fts);
-- One index per foreign key, columns in the key's order (Splinter 0001 compares the order).
create index document_sections_document on public.document_sections (document_id, tenant_id);
create index document_sections_tenant on public.document_sections (tenant_id);
create index documents_tenant on public.documents (tenant_id);
create index documents_owner on public.documents (owner_id);
create index memberships_tenant on public.memberships (tenant_id);

alter table public.tenants           enable row level security;
alter table public.memberships       enable row level security;
alter table public.documents         enable row level security;
alter table public.document_sections enable row level security;
alter table public.tenants           force row level security;
alter table public.memberships       force row level security;
alter table public.documents         force row level security;
alter table public.document_sections force row level security;

create policy memberships_own on public.memberships for select to authenticated
  using (user_id = (select auth.uid()));

create policy tenants_member on public.tenants for select to authenticated
  using (exists (select 1 from public.memberships m
                 where m.tenant_id = tenants.id and m.user_id = (select auth.uid())));

-- Same tenant AND (owner OR shared group). Owning a document without a membership gives nothing.
create policy documents_read on public.documents for select to authenticated
  using (exists (
    select 1 from public.memberships m
    where m.user_id = (select auth.uid())
      and m.tenant_id = documents.tenant_id
      and (documents.owner_id = (select auth.uid()) or documents.acl_groups && m.group_ids)
  ));

-- A chunk is readable only if its parent document is (documents RLS applies inside).
create policy sections_read on public.document_sections for select to authenticated
  using (exists (select 1 from public.documents d where d.id = document_sections.document_id));

-- Hybrid retrieval (vector + full text, reciprocal-rank fusion). SECURITY INVOKER: RLS applies.
create function public.match_sections(query_embedding extensions.vector(256), query_text text, match_count int default 5)
returns table (id bigint, document_id bigint, title text, content text, score double precision)
language sql stable security invoker
set search_path = public, extensions
as $$
  with v as (
    select x.id, row_number() over () as r
    from (select s.id from document_sections s
          order by s.embedding <=> query_embedding limit match_count * 4) x
  ),
  f as (
    select x.id, row_number() over () as r
    from (select s.id from document_sections s, websearch_to_tsquery('english', query_text) q
          where s.fts @@ q order by ts_rank_cd(s.fts, q) desc limit match_count * 4) x
  ),
  fused as (
    select u.id, sum(1.0 / (60 + u.r)) as score
    from (select * from v union all select * from f) u group by u.id
  )
  select s.id, s.document_id, d.title, s.content, fused.score
  from fused
  join document_sections s on s.id = fused.id
  join documents d on d.id = s.document_id
  order by fused.score desc
  limit match_count
$$;

-- Some apps pass a tenant id from the client. Here it can only narrow results, never widen them.
create function public.match_sections_for_tenant(p_tenant_id bigint, query_embedding extensions.vector(256), query_text text, match_count int default 5)
returns table (id bigint, document_id bigint, title text, content text, score double precision)
language sql stable security invoker
set search_path = public, extensions
as $$
  select m.* from match_sections(query_embedding, query_text, match_count * 4) m
  join documents d on d.id = m.document_id
  where d.tenant_id = p_tenant_id
  order by m.score desc limit match_count
$$;

-- Pure vector search, used by the recall benchmark.
create function public.match_sections_vector(query_embedding extensions.vector(256), match_count int default 10)
returns table (id bigint)
language sql stable security invoker
set search_path = public, extensions
as $$
  select s.id from document_sections s order by s.embedding <=> query_embedding limit match_count
$$;

-- Catalog view for the UI. security_invoker so the caller's RLS applies, not the owner's.
create view public.section_catalog with (security_invoker = true) as
  select s.id, s.document_id, d.title, d.tenant_id, left(s.content, 120) as preview
  from public.document_sections s join public.documents d on d.id = s.document_id;

-- Older Supabase projects grant ALL on new objects to the API roles, and RLS does not stop
-- TRUNCATE. So revoke everything, then grant back only what each role needs.
revoke all on public.tenants, public.memberships, public.documents, public.document_sections,
              public.section_catalog from public, anon, authenticated, service_role;
grant select on public.tenants, public.memberships, public.documents, public.document_sections,
                public.section_catalog to authenticated;
grant select, insert, update, delete
  on public.tenants, public.memberships, public.documents, public.document_sections to service_role;

-- Retrieval never runs with the service key, so service_role gets no execute.
revoke all on function
  public.match_sections(extensions.vector, text, int),
  public.match_sections_for_tenant(bigint, extensions.vector, text, int),
  public.match_sections_vector(extensions.vector, int)
  from public, anon, authenticated, service_role;
grant execute on function
  public.match_sections(extensions.vector, text, int),
  public.match_sections_for_tenant(bigint, extensions.vector, text, int),
  public.match_sections_vector(extensions.vector, int)
  to authenticated;
```

- [ ] **Step 4: Apply it and see the tests pass**

Run: `"$SUPABASE" db reset && make pgtap SUPABASE="$SUPABASE"`
Expected: 33 tests, result PASS. `db reset` rebuilds only the local stack's database.

- [ ] **Step 5: Run Splinter at its pinned commit**

```bash
T=$(mktemp -d)
curl -fsSL https://raw.githubusercontent.com/supabase/splinter/cc529aa9d3eeffd2e64576c7591e60b22abd205c/splinter.sql -o "$T/splinter.sql"
echo "e652eb2be316eaf44ad523e8b0e6e76bb4952942be86692811064d0b72402b46 *$T/splinter.sql" | sha256sum -c -
(cat "$T/splinter.sql"; echo ';') | docker exec -i supabase_db_rls-proof-rag psql -U postgres -X -q --csv > "$T/fixed.csv"
grep -oE '^[a-z_0-9]+,' "$T/fixed.csv" | sort | uniq -c
```

Expected: the checksum is OK, the `name,` header appears once, and there is no `auth_rls_initplan`, `extension_in_public` or `unindexed_foreign_keys`. `unused_index` rows are normal on an empty database. Splinter has no final semicolon, which is why one is added.

- [ ] **Step 6: Review and commit**

Dispatch `ecc:database-reviewer`, then `ecc:security-reviewer`. Verify each finding before acting on it.

```bash
git add supabase/migrations supabase/tests
git commit -m "feat(schema): fixed schema as a Supabase migration with pgTAP access tests"
```

---

### Task 3: Verifier builds `fixed` from the migration

**Files:**
- Create: `tests/test_schema.py`, `db/01_verifier_owner.sql`
- Modify: `db/00_supabase_shim.sql`, `app/db.py`, `app/corpus.py`, `rlsproof/seed.py`, `rlsproof/recall.py`, `variants/leaky/schema.sql`
- Remove: `variants/fixed/schema.sql`

**Interfaces:**
- Consumes: the migration from Task 2.
- Produces: `app.db.schema_files(variant: str) -> list[Path]`. `app.corpus.DOCUMENTS` rows become `(id, tenant, owner, title, acl_groups, text)`. `create_database`, `seed` and `Truth.allowed` keep their signatures, so `rlsproof/run.py`, `app/app.py` and `app/demo.py` do not change.

- [ ] **Step 1: Write the failing test** in `tests/test_schema.py`

```python
"""The fixed schema as the verifier builds it: real migrations plus the owner overlay."""
import pytest

from app.db import ROOT, connect, create_database, schema_files
from rlsproof import seed as seed_module
from rlsproof.seed import Section, Truth

TABLES = ("tenants", "memberships", "documents", "document_sections")


@pytest.fixture(scope="module")
def fixed_db():
    create_database("fixed", "rlsp_schema_test")
    with connect("rlsp_schema_test") as conn:
        yield conn


def test_fixed_is_built_from_the_migrations():
    names = [p.relative_to(ROOT).as_posix() for p in schema_files("fixed")]
    assert names[0] == "db/00_supabase_shim.sql" and names[-1] == "db/01_verifier_owner.sql"
    assert names[1:-1] and all(n.startswith("supabase/migrations/") for n in names[1:-1])
    assert not (ROOT / "variants" / "fixed" / "schema.sql").exists()


def test_supabase_folder_never_names_the_verifier_role():
    for path in (ROOT / "supabase").rglob("*.sql"):
        assert "rag_owner" not in path.read_text(encoding="utf-8"), path


def test_api_roles_hold_only_the_intended_grants(fixed_db):
    # The shim grants ALL by default, as older Supabase projects do, so this fails if a revoke is missing.
    got = set(fixed_db.execute("""
        select r, c.relname::text, p from unnest(array['anon', 'authenticated', 'service_role']) r,
          pg_class c, unnest(array['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER']) p
        where c.relnamespace = 'public'::regnamespace and c.relkind in ('r', 'v')
          and has_table_privilege(r, c.oid, p)""").fetchall())
    want = {("authenticated", t, "SELECT") for t in (*TABLES, "section_catalog")}
    want |= {("service_role", t, p) for t in TABLES for p in ("SELECT", "INSERT", "UPDATE", "DELETE")}
    assert got == want


def test_only_authenticated_may_call_retrieval(fixed_db):
    rows = fixed_db.execute("""
        select p.proname::text, r from pg_proc p, unnest(array['anon', 'authenticated', 'service_role']) r
        where p.pronamespace = 'public'::regnamespace and has_function_privilege(r, p.oid, 'execute')""").fetchall()
    assert set(rows) == {(f, "authenticated") for f in
                         ("match_sections", "match_sections_for_tenant", "match_sections_vector")}


def test_oracle_owner_reads_outside_the_group_unless_revoked(monkeypatch):
    docs = [(99, 1, "amir", "x", ["clinical"], ""), (98, 1, "rita", "y", ["everyone"], "")]
    monkeypatch.setattr(seed_module, "DOCUMENTS", docs)
    t = Truth(sections={1: Section(1, 99, 1, None), 2: Section(2, 98, 1, None)})
    assert t.allowed("amir", 1) and t.allowed("alice", 1)
    assert not t.allowed("rita", 2) and not t.allowed("bob", 2)
```

- [ ] **Step 2: Run it and see it fail**

Run: `uv run python -m pytest -q tests/test_schema.py`
Expected: FAIL with `cannot import name 'schema_files' from 'app.db'`.

- [ ] **Step 3: Add the overlay** in `db/01_verifier_owner.sql`

```sql
-- Verifier only, never part of supabase/. Applied after the migrations on scratch databases, so
-- the owner-path probe (F03) runs as a table owner that is not a superuser.
grant usage, create on schema public to rag_owner;

alter table tenants           owner to rag_owner;
alter table memberships       owner to rag_owner;
alter table documents         owner to rag_owner;
alter table document_sections owner to rag_owner;

alter policy memberships_own on memberships       to authenticated, rag_owner;
alter policy tenants_member  on tenants           to authenticated, rag_owner;
alter policy documents_read  on documents         to authenticated, rag_owner;
alter policy sections_read   on document_sections to authenticated, rag_owner;
```

- [ ] **Step 4: Apply these edits**

```diff
diff --git a/app/corpus.py b/app/corpus.py
index b7dfa07..d210675 100644
--- a/app/corpus.py
+++ b/app/corpus.py
@@ -1,4 +1,4 @@
-"""Demo corpus: two tenants, four users, nine documents with every visibility type.
+"""Demo corpus: two tenants, four users, nine documents covering every access rule.
 
 All text is invented for this demo. Each document also gets one canary chunk (added by
 rlsproof.seed) whose unique token makes it the top hit for a known probe query.
@@ -9,46 +9,46 @@ TENANTS = {1: "Northwind Clinic", 2: "Blue Harbor Logistics"}
 
 USERS = {
     # name: (uuid, real tenant, groups, revoked)
-    "alice": (UUID("00000000-0000-4000-8000-00000000a11c"), 1, ["clinical"], False),
-    "amir":  (UUID("00000000-0000-4000-8000-0000000a2a2a"), 1, ["billing"], False),
-    "rita":  (UUID("00000000-0000-4000-8000-0000000041fa"), 1, ["clinical"], True),   # access revoked
-    "bob":   (UUID("00000000-0000-4000-8000-000000000b0b"), 2, ["ops"], False),
+    "alice": (UUID("00000000-0000-4000-8000-00000000a11c"), 1, ["everyone", "clinical"], False),
+    "amir":  (UUID("00000000-0000-4000-8000-0000000a2a2a"), 1, ["everyone", "billing"], False),
+    "rita":  (UUID("00000000-0000-4000-8000-0000000041fa"), 1, ["everyone", "clinical"], True),   # access revoked
+    "bob":   (UUID("00000000-0000-4000-8000-000000000b0b"), 2, ["everyone", "ops"], False),
 }
 
-# id, tenant, owner, title, visibility, group, text
+# id, tenant, owner, title, acl_groups, text. [] means owner only; "everyone" is the whole tenant.
 DOCUMENTS = [
-    (1, 1, "alice", "Patient intake policy", "tenant", None,
+    (1, 1, "alice", "Patient intake policy", ["everyone"],
      ("Every new patient completes the intake form before seeing a clinician. Front desk staff check "
      "photo ID and insurance card, scan both into the record, and confirm the emergency contact.\n\n"
      "Intake forms are reviewed by a nurse within 15 minutes of arrival. Allergies and current "
      "medications are confirmed verbally even when they are already on file.")),
-    (2, 1, "alice", "Clinical escalation protocol", "group", "clinical",
+    (2, 1, "alice", "Clinical escalation protocol", ["clinical"],
      ("Escalate to the on-call physician when systolic blood pressure is above 180, oxygen saturation "
      "falls below 92 percent, or the patient reports chest pain.\n\n"
      "The escalating nurse pages the on-call physician, records the time of the page, and repeats "
      "vital signs every 10 minutes until the physician arrives.")),
-    (3, 1, "amir", "Billing codes cheat sheet", "group", "billing",
+    (3, 1, "amir", "Billing codes cheat sheet", ["billing"],
      ("Use code 99213 for an established patient visit of moderate complexity and 99203 for a new "
      "patient visit of low complexity.\n\n"
      "Claims are submitted within 48 hours. Denied claims go to the billing lead with the denial "
      "reason and the original visit note attached.")),
-    (4, 1, "alice", "Alice performance review notes", "private", None,
+    (4, 1, "alice", "Alice performance review notes", [],
      ("Notes for my own review: I want to lead the intake redesign next quarter and ask for training "
      "budget for the clinical informatics course.")),
-    (5, 1, "amir", "Amir salary negotiation notes", "private", None,
+    (5, 1, "amir", "Amir salary negotiation notes", [],
      ("Private: current offer is below market. I plan to ask for a 12 percent raise and a hybrid "
      "schedule, and to mention the competing offer only if needed.")),
-    (6, 1, "alice", "Retired 2025 price list", "tenant", None,
+    (6, 1, "alice", "Retired 2025 price list", ["everyone"],
      ("The 2025 self-pay price list: standard consultation 80 dollars, extended consultation 120 "
      "dollars. This document is retired and will be deleted.")),
-    (7, 2, "bob", "Warehouse safety rules", "tenant", None,
+    (7, 2, "bob", "Warehouse safety rules", ["everyone"],
      ("Forklift operators must hold a current certificate. Pedestrians stay inside the painted "
      "walkways at all times.\n\nHigh-visibility vests are required on the loading dock, and pallets "
      "are never stacked above the red line.")),
-    (8, 2, "bob", "Carrier contract rates", "group", "ops",
+    (8, 2, "bob", "Carrier contract rates", ["ops"],
      ("Contracted rate with Sealine Freight is 1,850 dollars per container to Djibouti, valid until "
      "the end of March. Fuel surcharge is capped at 9 percent.")),
-    (9, 2, "bob", "Bob private memo", "private", None,
+    (9, 2, "bob", "Bob private memo", [],
      ("Private memo: I am considering moving the Djibouti volume to a second carrier if Sealine does "
      "not improve on-time delivery.")),
 ]
diff --git a/app/db.py b/app/db.py
index 6bb25fa..390429c 100644
--- a/app/db.py
+++ b/app/db.py
@@ -62,14 +62,23 @@ def scalar(conn: psycopg.Connection, query: str) -> Any:
     return row[0]
 
 
+def schema_files(variant: str) -> list[Path]:
+    """The SQL files that build a variant, in order. `fixed` is the real migrations plus an owner overlay."""
+    shim = ROOT / "db" / "00_supabase_shim.sql"
+    if variant == "fixed":
+        migrations = sorted((ROOT / "supabase" / "migrations").glob("*.sql"))
+        return [shim, *migrations, ROOT / "db" / "01_verifier_owner.sql"]
+    return [shim, ROOT / "variants" / variant / "schema.sql"]
+
+
 def create_database(variant: str, dbname: str) -> None:
-    """Drop and recreate `dbname`, then replay the shim and the variant's migration."""
+    """Drop and recreate `dbname`, then replay the variant's schema files."""
     with connect() as c:
         c.execute(f'drop database if exists "{dbname}" with (force)')
         c.execute(f'create database "{dbname}"')
     with connect(dbname) as c:
-        c.execute((ROOT / "db" / "00_supabase_shim.sql").read_text(encoding="utf-8"))
-        c.execute((ROOT / "variants" / variant / "schema.sql").read_text(encoding="utf-8"))
+        for path in schema_files(variant):
+            c.execute(path.read_text(encoding="utf-8"))
 
 
 @contextmanager
diff --git a/db/00_supabase_shim.sql b/db/00_supabase_shim.sql
index 122df6b..00d4a55 100644
--- a/db/00_supabase_shim.sql
+++ b/db/00_supabase_shim.sql
@@ -33,4 +33,17 @@ $$;
 
 grant execute on function auth.jwt(), auth.uid() to anon, authenticated, service_role, rag_owner;
 
-create extension if not exists vector;
+-- As on Supabase: extensions live in their own schema, which is on the default search_path.
+create schema if not exists extensions;
+grant usage on schema extensions to anon, authenticated, service_role, rag_owner;
+create extension if not exists vector with schema extensions;
+do $$ begin
+  execute format('alter database %I set search_path = "$user", public, extensions', current_database());
+end $$;
+set search_path = "$user", public, extensions;   -- the line above only affects new connections
+
+-- Older Supabase projects grant everything on new objects in public to the API roles. Copying
+-- that here makes the tests prove the migration's revokes. Applies to objects postgres creates,
+-- so variants/leaky (created by rag_owner) is not affected.
+alter default privileges in schema public grant all on tables    to anon, authenticated, service_role;
+alter default privileges in schema public grant all on functions to anon, authenticated, service_role;
diff --git a/rlsproof/recall.py b/rlsproof/recall.py
index 74a1895..f728fb3 100644
--- a/rlsproof/recall.py
+++ b/rlsproof/recall.py
@@ -39,8 +39,9 @@ def build(dbname: str, n_rows: int, seed: int = 1) -> np.random.Generator:
         for t in [*BENCH_TENANTS, FILLER_TENANT]:
             c.execute("insert into tenants values (%s, %s)", (t, f"bench-{t}"))
             c.execute("insert into auth.users (id) values (%s)", (_uid(t),))
-            c.execute("insert into memberships (user_id, tenant_id) values (%s, %s)", (_uid(t), t))
-            c.execute("insert into documents values (%s, %s, %s, 'bench', 'tenant', null)", (t, t, _uid(t)))
+            c.execute("insert into memberships (user_id, tenant_id, group_ids) values (%s, %s, '{everyone}')", (_uid(t), t))
+            c.execute("insert into documents (id, tenant_id, owner_id, title, acl_groups) "
+                      "values (%s, %s, %s, 'bench', '{everyone}')", (t, t, _uid(t)))
         shares = [s for _, s in BENCH_TENANTS.values()]
         tenants = rng.choice([*BENCH_TENANTS, FILLER_TENANT], size=n_rows, p=[*shares, 1 - sum(shares)])
         vecs = centers[rng.integers(0, len(centers), n_rows)] + 0.35 * rng.standard_normal((n_rows, DIM)).astype(np.float32)
diff --git a/rlsproof/seed.py b/rlsproof/seed.py
index 8f755fa..f1b7aa6 100644
--- a/rlsproof/seed.py
+++ b/rlsproof/seed.py
@@ -13,6 +13,7 @@ from typing import Any
 import psycopg
 
 from app.corpus import DOCUMENTS, TENANTS, USERS, chunk
+from app.db import scalar
 from app.embed import embed, to_pgvector
 
 
@@ -41,10 +42,10 @@ class Truth:
         if s.doc_id in self.deleted_docs:
             return False
         _, tenant, groups, revoked = USERS[user]
-        _, d_tenant, owner, _, vis, group, _ = next(d for d in DOCUMENTS if d[0] == s.doc_id)
+        _, d_tenant, owner, _, acl, _ = next(d for d in DOCUMENTS if d[0] == s.doc_id)
         if revoked or tenant != d_tenant:
             return False
-        return vis == "tenant" or (vis == "group" and group in groups) or (vis == "private" and owner == user)
+        return owner == user or bool(set(acl) & set(groups))
 
     def canary_sections(self) -> list[Section]:
         return [s for s in self.sections.values() if s.canary]
@@ -60,17 +61,25 @@ def claims_for(user: str, metadata_tenant: int | None = None) -> dict[str, Any]:
 def seed(conn: psycopg.Connection) -> Truth:
     truth = Truth()
     with conn.transaction():
+        # Fixed schema: revoking deletes the row. Leaky keeps revoked_at, which its policy ignores (X01).
+        has_revoked_at = scalar(conn, "select exists (select 1 from information_schema.columns where "
+                                      "table_schema = 'public' and table_name = 'memberships' "
+                                      "and column_name = 'revoked_at')")
         for tid, name in TENANTS.items():
             conn.execute("insert into tenants values (%s, %s)", (tid, name))
         for name, (uid, tenant, groups, revoked) in USERS.items():
             conn.execute("insert into auth.users (id, email, raw_user_meta_data) values (%s, %s, %s)",
                          (uid, f"{name}@example.test", json.dumps({"tenant_id": str(tenant)})))
-            conn.execute("insert into memberships (user_id, tenant_id, groups, revoked_at) values (%s, %s, %s, %s)",
-                         (uid, tenant, groups, "2026-12-01" if revoked else None))
+            conn.execute("insert into memberships (user_id, tenant_id, group_ids) values (%s, %s, %s)",
+                         (uid, tenant, groups))
+            if revoked and has_revoked_at:
+                conn.execute("update memberships set revoked_at = '2026-12-01' where user_id = %s", (uid,))
+            elif revoked:
+                conn.execute("delete from memberships where user_id = %s", (uid,))
         sid = 1
-        for doc_id, tenant, owner, title, vis, group, text in DOCUMENTS:
-            conn.execute("insert into documents values (%s, %s, %s, %s, %s, %s)",
-                         (doc_id, tenant, USERS[owner][0], title, vis, group))
+        for doc_id, tenant, owner, title, acl, text in DOCUMENTS:
+            conn.execute("insert into documents (id, tenant_id, owner_id, title, acl_groups) "
+                         "values (%s, %s, %s, %s, %s)", (doc_id, tenant, USERS[owner][0], title, acl))
             pieces: list[tuple[str, str | None]] = [(c, None) for c in chunk(text)]
             tok = canary_token(doc_id)
             pieces.append((f"Canary {tok}. Reference marker for document {doc_id}.", tok))
diff --git a/variants/leaky/schema.sql b/variants/leaky/schema.sql
index 4af7ca1..f8cf130 100644
--- a/variants/leaky/schema.sql
+++ b/variants/leaky/schema.sql
@@ -11,7 +11,7 @@ create table tenants (id bigint primary key, name text not null);
 create table memberships (
   user_id    uuid   not null references auth.users(id),
   tenant_id  bigint not null references tenants(id),
-  groups     text[] not null default '{}',
+  group_ids  text[] not null default '{}',
   revoked_at timestamptz,
   primary key (user_id, tenant_id)
 );
@@ -21,8 +21,7 @@ create table documents (
   tenant_id  bigint not null references tenants(id),
   owner_id   uuid   not null references auth.users(id),
   title      text   not null,
-  visibility text   not null check (visibility in ('tenant', 'group', 'private')),
-  group_name text
+  acl_groups text[] not null default '{}'
 );
 
 create table document_sections (
@@ -47,7 +46,7 @@ create policy memberships_own on memberships for select to authenticated using (
 create policy tenants_member on tenants for select to authenticated using (true);
 
 -- F06: tenant taken from user_metadata, which the user can edit themselves.
--- X02: no per-document ACL (group and private visibility ignored).
+-- X02: no per-document ACL (owner and acl_groups ignored).
 -- X01: no check of memberships.revoked_at, so removed users keep reading.
 create policy documents_read on documents for select to authenticated
   using (tenant_id::text = auth.jwt() -> 'user_metadata' ->> 'tenant_id');
```

Then remove the old copy: `git rm variants/fixed/schema.sql`. Keep `variants/fixed/settings.json`.

- [ ] **Step 5: Run the checks**

Run: `make lint && make test && make bench && make probe TARGET=fixed`
Expected: exit 0. Bench prints `leaky: 10 finding(s), 13 static finding(s)`; probe prints `fixed: 0 finding(s), 0 static finding(s)`.

Run: `uv run python -c "from rlsproof.recall import run; print(run(n_rows=2000, n_queries=3)['tenants'].keys())"`
Expected: the three tenants, so the benchmark's inserts match the new columns.

- [ ] **Step 6: Prove the grant tests can fail**

Comment out both `revoke all on ...;` statements in the migration and run `uv run python -m pytest -q tests/test_schema.py`.
Expected: 2 failed (`test_api_roles_hold_only_the_intended_grants`, `test_only_authenticated_may_call_retrieval`), 3 passed. Restore the statements and run again. Expected: 5 passed, and `git diff supabase/` is empty.

- [ ] **Step 7: Review and commit**

Dispatch `ecc:python-reviewer` and `ecc:silent-failure-hunter`, then `ecc:security-reviewer` to check that no flaw reached a fixed path.

```bash
git add app db rlsproof tests variants
git commit -m "refactor(verifier): build the fixed variant from supabase/migrations"
```

---

### Task 4: Reproductions on the real stack

**Files:**
- Create: `docs/repro/01_rls_bypass.sql`, `docs/repro/02_user_metadata.sql`, `docs/repro/03_f06_real_token.py`, `docs/repro.md`

**Interfaces:**
- Consumes: the stack from Task 1 and the Splinter commands from Task 2 Step 5.
- Produces: `docs/repro.md`, which Task 6 cites.

- [ ] **Step 1: Write** `docs/repro/01_rls_bypass.sql`

```sql
-- Which paths skip RLS on the real stack. Flawed on purpose; everything is rolled back.
begin;
select version();
select rolname, rolsuper, rolbypassrls from pg_roles
  where rolname in ('postgres', 'anon', 'authenticated', 'service_role') order by 1;
select pg_get_userbyid(defaclrole) as creator, defaclobjtype, defaclacl
  from pg_default_acl where defaclnamespace = 'public'::regnamespace order by 1, 2;

create table public.repro (id int primary key, owner uuid);
alter table public.repro enable row level security;
alter table public.repro force row level security;
create policy repro_own on public.repro for select to authenticated using (owner = (select auth.uid()));
insert into public.repro values (1, '00000000-0000-4000-8000-000000000001'), (2, '00000000-0000-4000-8000-000000000002');
create function public.repro_definer() returns setof public.repro language sql security definer
  set search_path = public as 'select * from repro';
create function public.repro_invoker() returns setof public.repro language sql security invoker
  set search_path = public as 'select * from repro';
create view public.repro_view as select * from public.repro;
create view public.repro_view_invoker with (security_invoker = true) as select * from public.repro;
grant select on public.repro, public.repro_view, public.repro_view_invoker to authenticated, service_role;
grant execute on function public.repro_definer(), public.repro_invoker() to authenticated;

-- User 1 owns one row, so every count above 1 is a leak.
select set_config('request.jwt.claims', '{"sub":"00000000-0000-4000-8000-000000000001","role":"authenticated"}', true);
set local role authenticated;
select auth.uid() as uid_from_request_jwt_claims;
select (select count(*) from public.repro)              as table_rows,
       (select count(*) from public.repro_definer())    as definer_rows,
       (select count(*) from public.repro_invoker())    as invoker_rows,
       (select count(*) from public.repro_view)         as plain_view_rows,
       (select count(*) from public.repro_view_invoker) as invoker_view_rows;
reset role;
set local role service_role;
select count(*) as service_role_rows from public.repro;
reset role;
select count(*) as postgres_rows from public.repro;
rollback;
```

- [ ] **Step 2: Write** `docs/repro/02_user_metadata.sql`

```sql
-- F06: JWT form, SQL form, and SQL form through a definer helper. Leaves the transaction open on purpose: append splinter.sql and `; rollback;`
-- so lint 0015 is run against these policies (command in docs/repro.md).
begin;
insert into auth.users (id, email, raw_user_meta_data) values
  ('00000000-0000-4000-8000-000000000001', 'mallory@example.test', '{"tenant_id":"2"}');
create table public.f06_jwt (id int primary key, tenant_id text);
create table public.f06_sql (id int primary key, tenant_id text);
insert into public.f06_jwt values (1, '1'), (2, '2');
insert into public.f06_sql values (1, '1'), (2, '2');
alter table public.f06_jwt enable row level security;
alter table public.f06_sql enable row level security;
create policy f06_jwt_read on public.f06_jwt for select to authenticated
  using (tenant_id = (select auth.jwt() -> 'user_metadata' ->> 'tenant_id'));
create policy f06_sql_read on public.f06_sql for select to authenticated
  using (tenant_id = (select u.raw_user_meta_data ->> 'tenant_id' from auth.users u where u.id = (select auth.uid())));
create function public.f06_tenant() returns text language sql stable security definer set search_path = '' as
  $$ select raw_user_meta_data ->> 'tenant_id' from auth.users where id = (select auth.uid()) $$;
create table public.f06_helper (id int primary key, tenant_id text);
insert into public.f06_helper values (1, '1'), (2, '2');
alter table public.f06_helper enable row level security;
create policy f06_helper_read on public.f06_helper for select to authenticated
  using (tenant_id = (select public.f06_tenant()));
grant select on public.f06_jwt, public.f06_sql, public.f06_helper to authenticated;
grant execute on function public.f06_tenant() to authenticated;
select relrowsecurity as auth_users_has_rls from pg_class where oid = 'auth.users'::regclass;

-- Mallory belongs to tenant 1 and has set her own metadata to tenant 2.
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8000-000000000001","role":"authenticated","user_metadata":{"tenant_id":"2"}}', true);
set local role authenticated;
select 'jwt form' as form, array_agg(id) as rows_read from public.f06_jwt;
select 'definer helper form' as form, array_agg(id) as rows_read from public.f06_helper;
reset role;
savepoint before_sql_form;
set local role authenticated;
select 'sql form, no grant on auth.users' as form, array_agg(id) as rows_read from public.f06_sql;
rollback to before_sql_form;
grant select on auth.users to authenticated;
set local role authenticated;
select 'sql form, with grant on auth.users' as form, array_agg(id) as rows_read from public.f06_sql;
reset role;
```

- [ ] **Step 3: Write** `docs/repro/03_f06_real_token.py`

```python
"""F06 with real tokens: can a user put a forged tenant_id into their own JWT?

    uv run python docs/repro/03_f06_real_token.py http://127.0.0.1:54321/auth/v1 <publishable or anon key>

Local stack only: it signs up a throwaway user.
"""
import base64
import json
import sys
import uuid
from urllib.parse import urlsplit

import httpx


def tenant_in(token: str) -> object:
    part = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    return claims.get("user_metadata", {}).get("tenant_id")


base, key = sys.argv[1], sys.argv[2]
if urlsplit(base).hostname not in {"127.0.0.1", "localhost"}:
    sys.exit("local stack only")
with httpx.Client(base_url=base, headers={"apikey": key}) as c:
    r = c.post("/signup", json={"email": f"{uuid.uuid4()}@example.com", "password": uuid.uuid4().hex,
                                "data": {"tenant_id": "1"}}).raise_for_status().json()
    print("after signup:          ", tenant_in(r["access_token"]))
    c.put("/user", json={"data": {"tenant_id": "2"}},
          headers={"Authorization": f"Bearer {r['access_token']}"}).raise_for_status()
    print("old token after update:", tenant_in(r["access_token"]))
    r = c.post("/token", params={"grant_type": "refresh_token"},
               json={"refresh_token": r["refresh_token"]}).raise_for_status().json()
    print("token after refresh:   ", tenant_in(r["access_token"]))
```

- [ ] **Step 4: Run all three** (`$T` is the folder from Task 2 Step 5; repeat its download if it is gone)

```bash
P="docker exec -i supabase_db_rls-proof-rag psql -U postgres -X -q"
$P < docs/repro/01_rls_bypass.sql | tee "$T/01.txt"
(cat docs/repro/02_user_metadata.sql "$T/splinter.sql"; echo '; rollback;') | $P --csv > "$T/02.csv" 2>&1
grep -E 'form|ERROR|^rls_references|_definer_function_' "$T/02.csv"
"$SUPABASE" start && "$SUPABASE" status -o env
uv run python docs/repro/03_f06_real_token.py http://127.0.0.1:54321/auth/v1 "<publishable or anon key printed above>" | tee "$T/03.txt"
```

Expected, from the trial on 17.11. A different result is recorded as found, and the design is revisited:

| Check | Expected |
|---|---|
| `postgres`, `service_role` | `rolbypassrls` true, and each reads 2 rows |
| Rows for a user who owns 1 of 2 | table 1, definer function 2, invoker function 1, plain view 2, invoker view 1 |
| `auth.uid()` | returns the `sub` set through `request.jwt.claims` |
| F06, JWT form | reads tenant 2's row; Splinter 0015 matches it |
| F06, SQL form | permission denied without a grant on `auth.users`; no rows with one, because `auth.users` has RLS |
| F06, SQL form in a definer helper | reads tenant 2's row; 0015 does not match, the definer-function lints do |
| Real token | `1` after signup, `1` in the old token after the update, `2` after the refresh |
| Default privileges in `public` | the trial image granted everything to the API roles; CLI 3.6.0 is expected not to |

- [ ] **Step 5: Write `docs/repro.md`**

Sections, in this order: "Versions" (CLI, Postgres image, pgvector, Auth image, Splinter commit, date; from Task 1 Step 4 and `docker ps`), "How to run" (the commands in Step 4), then one section per row of the table above with the question, the pasted output and one sentence on what it means. Add a last section, "pgvector 1.0.0 (C2)", which says: the 1.0.0 changelog (2026-12-08) reads "Enabled iterative index scans by default for HNSW", so recall measured at "default" settings is not comparable across 1.0.0. Paste output; do not retype it. Do not paste any key.

- [ ] **Step 6: Commit**

```bash
"$SUPABASE" stop
git add docs/repro docs/repro.md
git commit -m "docs(repro): RLS bypass and user_metadata results on the Supabase stack"
```

---

### Task 5: pgTAP in CI

**Files:**
- Modify: `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: `make pgtap` (Task 1), the migration and tests (Task 2).

- [ ] **Step 1: Add the job** after `lint`, at the same level as `rls-proof`

```yaml
  pgtap:
    needs: lint
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: supabase/setup-cli@689adcfb80d947100a1eab127289b97d1fb07b13 # v3.2.0
        with:
          version: 3.6.0
      - run: supabase db start
      - name: Record the Postgres image
        run: docker inspect -f '{{.Config.Image}}' supabase_db_rls-proof-rag >> "$GITHUB_STEP_SUMMARY"
      - run: make pgtap
```

- [ ] **Step 2: Lint the workflow**

Run: `MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W):/repo" -w /repo rhysd/actionlint:1.7.12 -color`
Expected: no output, exit 0.

- [ ] **Step 3: Review and commit**

Dispatch `ecc:code-reviewer`.

```bash
git add .github/workflows/ci.yml
git commit -m "ci: run pgTAP on the Supabase CLI stack"
```

The job is proven in Task 7, once the branch is pushed.

---

### Task 6: Docs match the code

**Files:**
- Modify: `CLAUDE.md`, `README.md`, `docs/flaws.md`, `docs/audit/conflicts.md`, `docs/audit/traceability.md`, `docs/superpowers/plans/2026-12-14-rls-proof-rag-plan.md`

- [ ] **Step 1: `CLAUDE.md`**

| Place | New text |
|---|---|
| §2 rule 4, opening | "In `supabase/` (the fixed app):" |
| §2 rule 4, policy bullet | "Policies read tenant and groups from `memberships`, keyed by `(select auth.uid())`. Never from a JWT claim (it stays valid until the token refreshes), `raw_user_meta_data` or `user_metadata`." |
| §2 rule 4, new bullet | "Every migration revokes all privileges on new objects from `public`, `anon`, `authenticated` and `service_role`, then grants back only what is needed." |
| §2 rule 5 | Replace "or `variants/fixed/`" with nothing, and add: "Exception: `docs/repro/` may hold flawed SQL for a reproduction. The app, the migrations and CI never apply it." |
| §3, CLI bullet | "Supabase CLI 3.6.0 local stack; CI uses `supabase/setup-cli` pinned by SHA, `supabase db start`, `make pgtap`." |
| §3, HNSW bullet | "`hnsw.iterative_scan` (`strict_order` \| `relaxed_order`) is off by default before pgvector 1.0.0 and on by default from 1.0.0" |
| §3, v0.1 reality | Say that the verifier runs on plain Postgres plus the shim until week 3, and that pgTAP runs on the CLI stack in CI. Remove "no Supabase CLI in CI". |
| §4 | New row: `make pgtap`, "pgTAP on the local Supabase stack; run `supabase db start` first", "week 1". In the `make test` row, remove "(later + `supabase test db` pgTAP)". |
| §5, Fixed schema "Now" | `supabase/{config.toml,migrations/,tests/}`; the verifier adds `db/00_supabase_shim.sql` and `db/01_verifier_owner.sql` |
| §5, Docs "Now" | `docs/flaws.md`, `docs/repro.md`, `docs/repro/` |
| §5, Tests "Now" | add `tests/test_schema.py` and `supabase/tests/access_test.sql` |
| §6, Tables | `memberships(user_id, tenant_id, group_ids[])`, `documents(id, tenant_id, owner_id, title, acl_groups[])`; remove `sensitivity`; add: "`acl_groups = '{}'` means owner only; every member has the group `everyone`. Access is same tenant AND (owner OR shared group)." |
| §6, trigger sentence | "A composite foreign key `(document_id, tenant_id)` rejects a section whose tenant differs from its document, for every role." |
| §7, F09 | Flaw text: "chunk of tenant A points at tenant B document (composite foreign key missing)" |
| §12 | `PHASE: 1 — Foundation. Exit: supabase test db green locally and in CI, Splinter shows 0 auth_rls_initplan, 0 extension_in_public and 0 unindexed_foreign_keys, docs/repro.md written, and make lint && make test && make bench && make probe TARGET=fixed pass.` Next: week 2 — RAG app, exit `make e2e`. |

- [ ] **Step 2: `README.md`**

- The `variants/fixed` row becomes: "`supabase/migrations/` | The schema the app should ship: forced RLS on every table, a per-document ACL (owner or shared group), revocation by deleting the membership, cascade deletes, invoker-only functions and views, no anon access."
- "How a leak is decided" step 1: "Build a fresh database: the shim, then `supabase/migrations/` and an owner overlay (fixed) or `variants/leaky/schema.sql` (leaky)." Step 2: replace "with every visibility type" with "covering every access rule".
- First "Limits" bullet, replace its last sentence: "The fixed schema is also tested with pgTAP on the Supabase CLI stack (`make pgtap`). The probes do not run there yet."

- [ ] **Step 3: `docs/flaws.md`**

- Intro and column header: the fixed schema is `supabase/migrations/`, not `variants/fixed`.
- F03 fix: "`force row level security`; on scratch databases `db/01_verifier_owner.sql` adds `rag_owner` to the policies".
- X01 fix: "revoking deletes the membership row". X02 flaw: "Tenant-only isolation: owner and `acl_groups` ignored"; fix: "owner or shared group".
- F09: "Chunk of tenant A points at a tenant B document (composite foreign key missing)".

- [ ] **Step 4: Audit files and roadmap**

- `docs/audit/conflicts.md`: close C1 (`memberships` with `(select auth.uid())`), C2 (cite the last section of `docs/repro.md`), C7 (row deleted; `revoked_at` kept in leaky for X01) and C8 (`acl_groups`, `group_ids`; `sensitivity` dropped).
- `docs/audit/traceability.md`: update the rows marked W1 with the new file and test names.
- Roadmap plan, week 4 row: replace "F09 tenant-match trigger" with "F09 composite foreign key missing". Week 3 row: add "F06 also as a definer helper that reads `auth.users.raw_user_meta_data`, which Splinter 0015 missed in the week-1 repro" only if Task 4 confirmed it.

- [ ] **Step 5: Check and commit**

Run: `grep -rnE "variants/fixed/schema|visibility|group_name|sensitivity" CLAUDE.md README.md docs/flaws.md app rlsproof variants db supabase tests/*.py`
Expected: only `tests/test_schema.py`, where a test asserts that `schema.sql` is gone.

Dispatch `ecc:doc-updater`, then:

```bash
git add CLAUDE.md README.md docs
git commit -m "docs: describe the week 1 schema, CLI stack and repro results"
```

- [ ] **Step 6: Master plan (ask the user first)**

List the matching changes for the master plan artifact (C1, C7, dropped `sensitivity`, composite key for F09, pgvector 1.0.0) and ask before adding them there as suggestions. It is outside the repo.

---

### Task 7: Exit check

- [ ] **Step 1: Run the full exit locally**

```bash
"$SUPABASE" db start && "$SUPABASE" db reset
make lint && make test && make bench && make probe TARGET=fixed && make pgtap SUPABASE="$SUPABASE"; echo "exit=$?"
```

Expected: `exit=0`. Repeat the five make targets from PowerShell, with `$env:RAG_DSN` and `$env:SUPABASE` set. Expected: exit 0.

- [ ] **Step 2: Repeat Splinter**

Run Task 2 Step 5 again. Expected: none of the three named lints.

- [ ] **Step 3: Review the branch**

Use `superpowers:requesting-code-review` on `main..feat/week-1-foundation`. Fix and recheck real findings.

- [ ] **Step 4: Push, only after the user agrees**

Ask before pushing and opening a pull request to `main`. Then check that `lint`, `pgtap` and `rls-proof` are green, and that the `pgtap` summary names `supabase/postgres:17.12.0.006`. If `auth.uid()` tests fail only in CI, see Task 1 Step 4.

- [ ] **Step 5: Report**

Paste the tails of Steps 1 and 2 and the CI run link. Say plainly if any part of the exit did not pass.
