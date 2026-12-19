-- 06 Warranty leakage, BUGGY on purpose (bug exercise).
-- Same logic as 06_leakage.sql, except the out-of-warranty tickets are joined to
-- ticket_events BEFORE summing repair cost ("join events to confirm the visit"). A ticket
-- has many events, so each ticket's cost is counted once PER EVENT: the classic fan-out.
-- The rowcount assertion on that join must catch it.
-- @title BUGGY: MAXIMUM POSSIBLE LEAKAGE after a tickets x ticket_events fan-out
-- @assert t_x_evflags: before=tk after=tk_flags expect=same
-- @assert t_x_reg: before=serviced after=with_reg expect=same
-- @assert reg_x_prod: before=with_reg after=with_prod expect=same
-- @assert prod_x_cost: before=with_prod after=with_cost expect=same
-- @assert leaked_x_events: before=leaked after=with_events expect=same
-- @print_rows 15
-- @note total_leakage_rs | SELECT sum(repair_cost_rs) FROM with_events
WITH
tk AS (
    SELECT ticket_id, registration_id, distributor_id, opened_at
    FROM cln_service_tickets
    WHERE status = 'closed' AND close_reason IS NULL
),
ev_flags AS (
    SELECT ticket_id,
           bool_or(to_status = 'visit_scheduled')                      AS has_visit,
           bool_or(from_status = 'assigned' AND to_status = 'resolved') AS has_remote_fix
    FROM cln_ticket_events
    GROUP BY ticket_id
),
tk_flags AS (
    SELECT tk.*, f.has_visit, f.has_remote_fix
    FROM tk LEFT JOIN ev_flags f USING (ticket_id)
),
serviced AS (
    SELECT * FROM tk_flags WHERE has_visit OR has_remote_fix
),
with_reg AS (
    SELECT s.*, r.sku, r.purchase_date
    FROM serviced s LEFT JOIN cln_warranty_registrations r USING (registration_id)
),
with_prod AS (
    SELECT w.*, p.category, p.warranty_months
    FROM with_reg w LEFT JOIN cln_products p USING (sku)
),
cost_seed(category, repair_cost_rs) AS (
    VALUES ('AC', 4200), ('fridge', 3100), ('washer', 2600), ('purifier', 1400)
),
with_cost AS (
    SELECT w.*, c.repair_cost_rs
    FROM with_prod w LEFT JOIN cost_seed c USING (category)
),
leaked AS (
    SELECT * FROM with_cost
    WHERE purchase_date + to_months(warranty_months) < opened_at
),
with_events AS (                      -- BUG: one row per event, not per ticket
    SELECT l.*, e.event_id, e.to_status
    FROM leaked l JOIN cln_ticket_events e USING (ticket_id)
),
by_dist AS (
    SELECT distributor_id, sum(repair_cost_rs) AS max_leakage_rs
    FROM with_events GROUP BY distributor_id
)
-- @final
SELECT RANK() OVER (ORDER BY max_leakage_rs DESC) AS rnk, distributor_id, max_leakage_rs,
       round(100.0 * max_leakage_rs / SUM(max_leakage_rs) OVER (), 2) AS share_of_total_pct
FROM by_dist
ORDER BY rnk;
