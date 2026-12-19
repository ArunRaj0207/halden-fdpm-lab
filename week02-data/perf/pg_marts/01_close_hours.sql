-- Postgres port of marts/01_close_hours.sql (same CTE chain, same assertions).
-- DuckDB -> Postgres: quantile_cont -> percentile_cont WITHIN GROUP, date_diff('second')
-- -> extract(epoch), GROUP BY ALL -> explicit columns, round(double) -> round(numeric).
-- @assert t_x_dist: before=base after=with_dist expect=same
-- @print_rows 14
-- @note tickets_in_scope | SELECT count(*) FROM base
WITH
base AS (
    SELECT ticket_id, distributor_id,
           date_trunc('month', closed_at)::date                 AS close_month,
           extract(epoch FROM closed_at - opened_at) / 3600.0  AS hours_to_close
    FROM cln_service_tickets
    WHERE status = 'closed'
      AND closed_at IS NOT NULL
      AND close_reason IS NULL
      AND NOT closed_before_opened
),
with_dist AS (
    SELECT b.*, d.name AS distributor
    FROM base b
    LEFT JOIN cln_distributors d USING (distributor_id)
),
monthly AS (
    SELECT distributor_id, distributor, close_month,
           count(*)                                                       AS tickets,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY hours_to_close)    AS median_h,
           percentile_cont(0.9) WITHIN GROUP (ORDER BY hours_to_close)    AS p90_h
    FROM with_dist
    GROUP BY distributor_id, distributor, close_month
),
trended AS (
    SELECT *,
           median_h - LAG(median_h) OVER (PARTITION BY distributor_id ORDER BY close_month) AS median_mom_h
    FROM monthly
)
-- @final
SELECT close_month, distributor_id, distributor, tickets,
       round(median_h::numeric, 1) AS median_h, round(p90_h::numeric, 1) AS p90_h,
       round(median_mom_h::numeric, 1) AS median_mom_h
FROM trended
ORDER BY close_month DESC, distributor_id;
