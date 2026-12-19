-- Day 11 RLS: roll back everything the attacks create, so they can rerun from scratch.
-- Order matters: ownership returns to the connecting role BEFORE "DROP OWNED BY", so that
-- DROP OWNED can never drop customers / service_tickets. Data and Day 10 objects are untouched.
RESET ROLE;
DROP VIEW IF EXISTS halden_rbac.v_tickets;
DROP POLICY IF EXISTS tenant_isolation ON halden_rbac.customers;
DROP POLICY IF EXISTS tenant_isolation ON halden_rbac.service_tickets;
DROP INDEX IF EXISTS halden_rbac.customers_phone_uniq;
DROP INDEX IF EXISTS halden_rbac.customers_tenant_phone_uniq;
ALTER TABLE halden_rbac.customers       NO FORCE ROW LEVEL SECURITY;
ALTER TABLE halden_rbac.service_tickets NO FORCE ROW LEVEL SECURITY;
ALTER TABLE halden_rbac.customers       DISABLE ROW LEVEL SECURITY;
ALTER TABLE halden_rbac.service_tickets DISABLE ROW LEVEL SECURITY;
ALTER TABLE halden_rbac.customers       OWNER TO CURRENT_USER;
ALTER TABLE halden_rbac.service_tickets OWNER TO CURRENT_USER;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') THEN
        EXECUTE 'DROP OWNED BY app_user';      -- revokes its grants (it owns nothing)
        EXECUTE 'DROP ROLE app_user';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'halden_owner') THEN
        EXECUTE 'DROP OWNED BY halden_owner';  -- tables already handed back above
        EXECUTE 'DROP ROLE halden_owner';
    END IF;
END
$$;
