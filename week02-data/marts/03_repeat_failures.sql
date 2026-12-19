-- 03 Repeat failures: a ticket is a repeat when the same serial_no had another ticket
-- opened within the previous 90 days. Cancelled tickets are excluded (a 'duplicate'
-- cancel would fake a repeat). Registrations with NULL serial_no cannot be matched.
-- Window: LAG(opened_at) partitioned by serial_no.
-- @assert t_x_reg: before=tk after=with_reg expect=same
-- @assert reg_x_prod: before=with_reg after=with_prod expect=same
-- @print_rows 10
-- @note tickets_dropped_null_serial | SELECT count(*) FROM with_prod WHERE serial_no IS NULL
-- @note serials_with_a_repeat | SELECT count(DISTINCT serial_no) FROM lagged WHERE is_repeat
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
                    <= INTERVAL 90 DAY, false) AS is_repeat
    FROM with_prod
    WHERE serial_no IS NOT NULL
)
-- @final
SELECT coalesce(category, 'ALL')                          AS category,
       count(*)                                           AS tickets,
       count(*) FILTER (WHERE is_repeat)                  AS repeat_tickets,
       round(100.0 * count(*) FILTER (WHERE is_repeat) / count(*), 2) AS repeat_pct,
       round(median(date_diff('day', prev_opened_at, opened_at)) FILTER (WHERE is_repeat), 1) AS median_gap_days
FROM lagged
GROUP BY GROUPING SETS ((category), ())
ORDER BY category = 'ALL' DESC, repeat_pct DESC;
