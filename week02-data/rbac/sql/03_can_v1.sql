-- Day 10 RBAC: can() v1 (BUG B on purpose).
-- Technician checks read technician_assignment_cache, a snapshot taken here and never
-- refreshed. After a ticket is reassigned the cache still names the OLD technician.
-- Fixed in 06_can_v2_live_assignment.sql.
SET search_path = halden_rbac;

CREATE TABLE technician_assignment_cache AS
SELECT ticket_id, technician_id FROM service_tickets WHERE technician_id IS NOT NULL;
ALTER TABLE technician_assignment_cache ADD PRIMARY KEY (ticket_id);

CREATE OR REPLACE FUNCTION can(p_user_id text, p_action text, p_resource_type text, p_resource_id text)
RETURNS boolean
LANGUAGE sql STABLE
SET search_path = halden_rbac, pg_temp
AS $$
    WITH res AS (
        SELECT 'ticket'::text AS rtype, t.distributor_id, d.region,
               c.technician_id,                          -- BUG B: cached assignee
               t.status, t.closed_at
        FROM service_tickets t
        JOIN distributors d USING (distributor_id)
        LEFT JOIN technician_assignment_cache c USING (ticket_id)
        WHERE p_resource_type = 'ticket' AND t.ticket_id = p_resource_id
        UNION ALL
        SELECT 'customer', cu.distributor_id, d.region, NULL, NULL, NULL
        FROM customers cu
        JOIN distributors d USING (distributor_id)
        WHERE p_resource_type = 'customer' AND cu.customer_id = p_resource_id
    )
    SELECT EXISTS (
        SELECT 1
        FROM user_roles ur
        JOIN role_permissions rp
          ON rp.role_id = ur.role_id
         AND rp.action = p_action
         AND rp.resource_type = p_resource_type
        CROSS JOIN res
        WHERE ur.user_id = p_user_id
          AND CASE ur.scope_type
                WHEN 'global'      THEN true
                WHEN 'region'      THEN res.region = ur.scope_id
                WHEN 'distributor' THEN res.distributor_id = ur.scope_id
                WHEN 'self'        THEN res.rtype = 'ticket'
                                    AND res.technician_id = ur.scope_id
                                    AND (p_action <> 'read_pii'
                                         OR res.status <> 'closed'
                                         OR res.closed_at > now() - interval '7 days')
                ELSE false
              END
    )
$$;
REVOKE ALL ON FUNCTION can(text, text, text, text) FROM PUBLIC;
