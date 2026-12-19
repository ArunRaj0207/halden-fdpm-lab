-- Day 12 step 1a: the view exactly as specified. security_invoker = true means every
-- base-table check runs as the READER (finance_ro), who by design has no base-table grants.
-- Expected: finance_ro gets "permission denied for table service_tickets".
CREATE ROLE finance_ro NOLOGIN NOBYPASSRLS;
GRANT finance_ro TO CURRENT_USER;                  -- PG16: lets the harness SET ROLE to it
GRANT USAGE ON SCHEMA halden_rbac TO finance_ro;

SET ROLE halden_owner;
CREATE VIEW halden_rbac.v_tickets_finance WITH (security_invoker = true) AS
SELECT t.ticket_id, t.distributor_id, t.status, t.opened_at, t.closed_at, t.close_reason,
       '******' || right(regexp_replace(c.phone, '\D', '', 'g'), 4)               AS phone_last4,
       encode(sha256(convert_to(lower(c.email), 'UTF8')), 'hex')                  AS email_token
FROM halden_rbac.service_tickets t
JOIN halden_rbac.customers c ON c.customer_id = t.customer_id;
RESET ROLE;

GRANT SELECT ON halden_rbac.v_tickets_finance TO finance_ro;
