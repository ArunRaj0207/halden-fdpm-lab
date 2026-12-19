-- Day 12 step 2: keyed token. HMAC-SHA256(lower(email), key).
-- The key is generated INSIDE the database and never leaves it: not in the repo, not in
-- .env, not printed. It lives in halden_private.pii_keys:
--   * owned by the connecting admin role, REVOKE ALL FROM PUBLIC;
--   * finance_view_owner may read it (the view reads it with the owner's rights);
--   * finance_ro and app_user have no USAGE on halden_private at all.
-- Functions inside a view run as the CALLER, so finance_ro does execute hmac_sha256(); that
-- is harmless because finance_ro never holds the key. A SECURITY DEFINER "token(email)"
-- function that read the key itself would NOT be harmless: an oracle for guessed emails.
-- On Supabase the stronger home is Vault (vault.decrypted_secrets); same access rules apply.
-- Honest limit: superusers and the admin role that owns the key can always read it.
CREATE SCHEMA halden_private;
REVOKE ALL ON SCHEMA halden_private FROM PUBLIC;
CREATE TABLE halden_private.pii_keys (
    key_name   text PRIMARY KEY,
    key        bytea NOT NULL CHECK (length(key) = 32),
    created_at timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON halden_private.pii_keys FROM PUBLIC;
INSERT INTO halden_private.pii_keys (key_name, key)
VALUES ('email_v1', extensions.gen_random_bytes(32));

-- HMAC wrapper. On Supabase the extensions schema (pgcrypto) is usable by named roles only,
-- and the connecting role cannot grant that on, so the view owner cannot call
-- extensions.hmac() itself. This function is owned by the connecting role and runs with
-- its rights. It is safe for anyone to EXECUTE: without the key it is just HMAC.
CREATE FUNCTION halden_private.hmac_sha256(data bytea, key bytea) RETURNS bytea
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
RETURN extensions.hmac(data, key, 'sha256');

GRANT USAGE ON SCHEMA halden_private TO finance_view_owner;
GRANT SELECT (key_name, key) ON halden_private.pii_keys TO finance_view_owner;

GRANT CREATE ON SCHEMA halden_rbac TO finance_view_owner;   -- CREATE OR REPLACE VIEW needs it
SET ROLE finance_view_owner;
CREATE OR REPLACE VIEW halden_rbac.v_tickets_finance WITH (security_barrier = true) AS
SELECT t.ticket_id, t.distributor_id, t.status, t.opened_at, t.closed_at, t.close_reason,
       '******' || right(regexp_replace(c.phone, '\D', '', 'g'), 4)                      AS phone_last4,
       encode(halden_private.hmac_sha256(convert_to(lower(c.email), 'UTF8'), k.key), 'hex')   AS email_token
FROM halden_rbac.service_tickets t
JOIN halden_rbac.customers c ON c.customer_id = t.customer_id
CROSS JOIN (SELECT key FROM halden_private.pii_keys WHERE key_name = 'email_v1') k;
RESET ROLE;
REVOKE CREATE ON SCHEMA halden_rbac FROM finance_view_owner;
