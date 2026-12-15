-- X01: revoking sets a flag that no policy reads. The seed sets revoked_at instead of deleting
-- the membership, so the revoked user keeps reading.
alter table public.memberships add column revoked_at timestamptz;
