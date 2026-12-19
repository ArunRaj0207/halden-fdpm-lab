-- Day 10 RBAC: region operations. transfer_region here is BUG A on purpose:
-- it APPENDS the new region and never removes the old one.
-- Fixed in 05_transfer_region_fix.sql.
SET search_path = halden_rbac;

-- Promotion: ADD a region to a regional manager (idempotent).
CREATE OR REPLACE FUNCTION add_region(p_user_id text, p_region text)
RETURNS void
LANGUAGE plpgsql
SET search_path = halden_rbac, pg_temp
AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM distributors WHERE region = p_region) THEN
        RAISE EXCEPTION 'add_region: unknown region %', p_region;
    END IF;
    INSERT INTO user_roles (user_id, role_id, scope_type, scope_id)
    VALUES (p_user_id, 'regional_manager', 'region', p_region)
    ON CONFLICT DO NOTHING;
END
$$;

-- Transfer: should REPLACE p_from with p_to.  BUG A: only inserts p_to.
CREATE OR REPLACE FUNCTION transfer_region(p_user_id text, p_from text, p_to text)
RETURNS void
LANGUAGE plpgsql
SET search_path = halden_rbac, pg_temp
AS $$
BEGIN
    INSERT INTO user_roles (user_id, role_id, scope_type, scope_id)
    VALUES (p_user_id, 'regional_manager', 'region', p_to)
    ON CONFLICT DO NOTHING;
END
$$;
REVOKE ALL ON FUNCTION add_region(text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION transfer_region(text, text, text) FROM PUBLIC;
