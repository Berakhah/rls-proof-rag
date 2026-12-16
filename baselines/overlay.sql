-- Stack only, scratch project only. db/01_verifier_owner.sql needs this role, which the shim creates elsewhere.
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'rag_owner') then create role rag_owner nologin; end if;
end $$;
grant rag_owner to postgres;
