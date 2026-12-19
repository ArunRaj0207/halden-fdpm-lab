-- Postgres port of marts/06_leakage.sql (maximum possible leakage, upper bound).
-- to_months(n) -> make_interval(months => n).
-- @assert t_x_evflags: before=tk after=tk_flags expect=same
-- @assert t_x_reg: before=serviced after=with_reg expect=same
-- @assert reg_x_prod: before=with_reg after=with_prod expect=same
-- @assert prod_x_cost: before=with_prod after=with_cost expect=same
-- @assert agg_x_dist: before=by_dist after=by_dist_named expect=same
-- @print_rows 15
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
scored AS (
    SELECT *,
           purchase_date + make_interval(months => warranty_months)          AS warranty_end,
           purchase_date + make_interval(months => warranty_months) < opened_at AS out_of_warranty
    FROM with_cost
),
leaked AS (
    SELECT * FROM scored WHERE out_of_warranty
),
by_dist AS (
    SELECT distributor_id,
           count(*)                                         AS serviced_tickets,
           count(*) FILTER (WHERE out_of_warranty)          AS oow_tickets,
           coalesce(sum(repair_cost_rs) FILTER (WHERE out_of_warranty), 0) AS max_leakage_rs
    FROM scored
    GROUP BY distributor_id
),
by_dist_named AS (
    SELECT b.*, d.name AS distributor, d.region
    FROM by_dist b LEFT JOIN cln_distributors d USING (distributor_id)
),
ranked AS (
    SELECT *,
           RANK() OVER (ORDER BY max_leakage_rs DESC)                     AS rnk,
           100.0 * max_leakage_rs / SUM(max_leakage_rs) OVER ()           AS share_of_total_pct
    FROM by_dist_named
)
-- @final
SELECT rnk, distributor_id, distributor, region, serviced_tickets, oow_tickets,
       round(100.0 * oow_tickets / serviced_tickets, 2) AS oow_pct,
       max_leakage_rs, round(share_of_total_pct, 2) AS share_of_total_pct
FROM ranked
UNION ALL
SELECT NULL, 'ALL', 'all distributors', NULL, sum(serviced_tickets), sum(oow_tickets),
       round(100.0 * sum(oow_tickets) / sum(serviced_tickets), 2), sum(max_leakage_rs), 100.00
FROM ranked
ORDER BY rnk NULLS LAST;
