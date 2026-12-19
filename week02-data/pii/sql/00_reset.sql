-- Day 12: remove everything Day 12 created. Safe to run twice, and safe to run when the
-- Day 11 roles (halden_owner, app_user) are absent. Day 10 data and the Day 11 RLS setup
-- are left alone. pgcrypto stays installed (Supabase ships it in the extensions schema).
RESET ROLE;
DROP VIEW IF EXISTS halden_rbac.v_tickets_finance;
DROP TRIGGER IF EXISTS audit_service_tickets ON halden_rbac.service_tickets;
DROP FUNCTION IF EXISTS halden_rbac.audit_row();
DROP TABLE IF EXISTS halden_rbac.audit_log;
DROP FUNCTION IF EXISTS halden_rbac.redact_pii(text);
DROP POLICY IF EXISTS finance_all ON halden_rbac.customers;
DROP POLICY IF EXISTS finance_all ON halden_rbac.service_tickets;
DROP SCHEMA IF EXISTS halden_private CASCADE;
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['finance_ro', 'finance_view_owner', 'audit_owner'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('DROP OWNED BY %I', r);   -- revokes its grants, drops what it owns
            EXECUTE format('DROP ROLE %I', r);
        END IF;
    END LOOP;
END
$$;
