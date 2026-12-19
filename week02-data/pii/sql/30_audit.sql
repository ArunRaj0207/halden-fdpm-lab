-- Day 12 step 5: audit log on service_tickets.
-- * audit_owner (NOLOGIN, NOBYPASSRLS) owns audit_log and the trigger function. It is not
--   the table owner and not app_user, so neither can rewrite history through ownership.
-- * The trigger function is SECURITY DEFINER, so app_user needs NO grant on audit_log.
--   Consequence: inside it current_user is audit_owner, so the actor fallback is
--   session_user (the login role), not current_user. Step 6 shows the difference.
-- * Triggers do not need EXECUTE at fire time; only the role creating the trigger does.
-- * tech_notes is stored through redact_pii() (20_redact_pii.sql must run first), so the
--   audit log is not a second, longer-lived copy of the phones in the notes. Trade-off: the
--   log shows THAT a note changed and its redacted text, not the raw value. Recall limits
--   of redact_pii (step 4 hard set) apply here too.
CREATE ROLE audit_owner NOLOGIN NOBYPASSRLS;
GRANT audit_owner TO CURRENT_USER;
GRANT USAGE, CREATE ON SCHEMA halden_rbac TO audit_owner;          -- CREATE revoked below

SET ROLE audit_owner;
CREATE TABLE halden_rbac.audit_log (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor      text        NOT NULL,
    action     text        NOT NULL,
    table_name text        NOT NULL,
    old_row    jsonb,
    new_row    jsonb,
    ts         timestamptz NOT NULL DEFAULT clock_timestamp()
);
REVOKE ALL ON halden_rbac.audit_log FROM PUBLIC;

CREATE FUNCTION halden_rbac.audit_row() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    INSERT INTO halden_rbac.audit_log (actor, action, table_name, old_row, new_row)
    VALUES (coalesce(nullif(current_setting('app.user_id', true), ''), session_user::text),
            TG_OP,
            TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME,
            CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD)
                 || jsonb_build_object('tech_notes', halden_rbac.redact_pii(OLD.tech_notes)) END,
            CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW)
                 || jsonb_build_object('tech_notes', halden_rbac.redact_pii(NEW.tech_notes)) END);
    RETURN NULL;
END
$$;
REVOKE EXECUTE ON FUNCTION halden_rbac.audit_row() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION halden_rbac.audit_row() TO halden_owner;   -- needed to CREATE TRIGGER
RESET ROLE;
REVOKE CREATE ON SCHEMA halden_rbac FROM audit_owner;

SET ROLE halden_owner;
CREATE TRIGGER audit_service_tickets
    AFTER INSERT OR UPDATE OR DELETE ON halden_rbac.service_tickets
    FOR EACH ROW EXECUTE FUNCTION halden_rbac.audit_row();
RESET ROLE;
