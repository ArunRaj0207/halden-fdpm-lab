-- Day 11 RLS: base state every attack starts from (after 00_reset.sql).
-- * halden_owner: NOLOGIN, NOBYPASSRLS stand-in for "the table owner", so FORCE RLS has
--   a visible effect even when the connecting role is a superuser or has BYPASSRLS.
-- * app_user: NOLOGIN, used via SET ROLE, granted only what it needs.
-- * RLS ENABLED (not forced) with one tenant policy per table. Attacks add FORCE themselves.
CREATE ROLE halden_owner NOLOGIN NOBYPASSRLS;
CREATE ROLE app_user     NOLOGIN NOBYPASSRLS;
-- PG16: creating a role does not by itself let the creator SET ROLE to it.
GRANT halden_owner TO CURRENT_USER;
GRANT app_user     TO CURRENT_USER;

GRANT USAGE, CREATE ON SCHEMA halden_rbac TO halden_owner;   -- CREATE: needed to own tables/views here
ALTER TABLE halden_rbac.customers       OWNER TO halden_owner;
ALTER TABLE halden_rbac.service_tickets OWNER TO halden_owner;

GRANT USAGE ON SCHEMA halden_rbac TO app_user;
GRANT SELECT, INSERT, UPDATE ON halden_rbac.customers, halden_rbac.service_tickets TO app_user;

ALTER TABLE halden_rbac.customers       ENABLE ROW LEVEL SECURITY;
ALTER TABLE halden_rbac.service_tickets ENABLE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON halden_rbac.customers
    USING      (distributor_id = current_setting('app.distributor_id', true))
    WITH CHECK (distributor_id = current_setting('app.distributor_id', true));
CREATE POLICY tenant_isolation ON halden_rbac.service_tickets
    USING      (distributor_id = current_setting('app.distributor_id', true))
    WITH CHECK (distributor_id = current_setting('app.distributor_id', true));
