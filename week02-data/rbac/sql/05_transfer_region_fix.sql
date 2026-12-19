-- Day 10 RBAC: fix BUG A. transfer_region REPLACES the grant: delete p_from and insert
-- p_to in the same transaction. Refuses if the user does not hold p_from, so a typo
-- cannot silently turn a transfer into an add.
SET search_path = halden_rbac;

CREATE OR REPLACE FUNCTION transfer_region(p_user_id text, p_from text, p_to text)
RETURNS void
LANGUAGE plpgsql
SET search_path = halden_rbac, pg_temp
AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM distributors WHERE region = p_to) THEN
        RAISE EXCEPTION 'transfer_region: unknown region %', p_to;
    END IF;
    DELETE FROM user_roles
    WHERE user_id = p_user_id AND role_id = 'regional_manager'
      AND scope_type = 'region' AND scope_id = p_from;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'transfer_region: % does not hold region %', p_user_id, p_from;
    END IF;
    INSERT INTO user_roles (user_id, role_id, scope_type, scope_id)
    VALUES (p_user_id, 'regional_manager', 'region', p_to)
    ON CONFLICT DO NOTHING;
END
$$;
REVOKE ALL ON FUNCTION transfer_region(text, text, text) FROM PUBLIC;
