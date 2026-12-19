-- Day 12 step 1b: the fix. The view runs with its OWNER's rights (no security_invoker), and
-- the owner is a dedicated role that is NOLOGIN, NOBYPASSRLS and owns no tables, so RLS
-- still applies to it. One extra policy lets that role (and only that role) see every
-- distributor, read-only. Column grants keep tech_notes out of its reach entirely.
-- Email token is a PLAIN sha256 here (core sha256(), no pgcrypto); step 2 shows why that
-- is not enough.
DROP VIEW IF EXISTS halden_rbac.v_tickets_finance;

CREATE ROLE finance_view_owner NOLOGIN NOBYPASSRLS;
GRANT finance_view_owner TO CURRENT_USER;
GRANT USAGE, CREATE ON SCHEMA halden_rbac TO finance_view_owner;   -- CREATE revoked below

GRANT SELECT (customer_id, phone, email) ON halden_rbac.customers TO finance_view_owner;
GRANT SELECT (ticket_id, customer_id, distributor_id, status, opened_at, closed_at, close_reason)
    ON halden_rbac.service_tickets TO finance_view_owner;

CREATE POLICY finance_all ON halden_rbac.customers       FOR SELECT TO finance_view_owner USING (true);
CREATE POLICY finance_all ON halden_rbac.service_tickets FOR SELECT TO finance_view_owner USING (true);

SET ROLE finance_view_owner;
CREATE VIEW halden_rbac.v_tickets_finance WITH (security_barrier = true) AS
SELECT t.ticket_id, t.distributor_id, t.status, t.opened_at, t.closed_at, t.close_reason,
       '******' || right(regexp_replace(c.phone, '\D', '', 'g'), 4)               AS phone_last4,
       encode(sha256(convert_to(lower(c.email), 'UTF8')), 'hex')                  AS email_token
FROM halden_rbac.service_tickets t
JOIN halden_rbac.customers c ON c.customer_id = t.customer_id;
RESET ROLE;

REVOKE CREATE ON SCHEMA halden_rbac FROM finance_view_owner;       -- it owns one view, nothing more
GRANT SELECT ON halden_rbac.v_tickets_finance TO finance_ro;
