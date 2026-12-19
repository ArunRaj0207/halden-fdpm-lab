-- Postgres port of marts/03_repeat_failures.sql. median(x) -> percentile_cont(0.5);
-- DuckDB date_diff('day', a, b) counts calendar-day boundaries -> b::date - a::date.
-- @assert t_x_reg: before=tk after=with_reg expect=same
-- @assert reg_x_prod: before=with_reg after=with_prod expect=same
-- @print_rows 10
-- Ordering note: "ORDER BY category = 'ALL'" binds to the OUTPUT column in Postgres
-- (already coalesced to 'ALL', so the total row sorts first) but to the INPUT column in
-- DuckDB (NULL for the total row, so it sorts last). Same rows, different order.
WITH
tk AS (
    SELECT ticket_id, registration_id, distributor_id, opened_at
    FROM cln_service_tickets
    WHERE close_reason IS NULL
),
with_reg AS (
    SELECT tk.*, r.serial_no, r.sku
    FROM tk
    LEFT JOIN cln_warranty_registrations r USING (registration_id)
),
with_prod AS (
    SELECT w.*, p.category
    FROM with_reg w
    LEFT JOIN cln_products p USING (sku)
),
lagged AS (
    SELECT *,
           LAG(opened_at) OVER (PARTITION BY serial_no ORDER BY opened_at, ticket_id) AS prev_opened_at,
           coalesce(opened_at - LAG(opened_at) OVER (PARTITION BY serial_no ORDER BY opened_at, ticket_id)
                    <= INTERVAL '90 days', false) AS is_repeat
    FROM with_prod
    WHERE serial_no IS NOT NULL
)
-- @final
SELECT coalesce(category, 'ALL')                          AS category,
       count(*)                                           AS tickets,
       count(*) FILTER (WHERE is_repeat)                  AS repeat_tickets,
       round(100.0 * count(*) FILTER (WHERE is_repeat) / count(*), 2) AS repeat_pct,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY opened_at::date - prev_opened_at::date)
              FILTER (WHERE is_repeat))::numeric, 1) AS median_gap_days
FROM lagged
GROUP BY GROUPING SETS ((category), ())
ORDER BY category = 'ALL' DESC, repeat_pct DESC;
