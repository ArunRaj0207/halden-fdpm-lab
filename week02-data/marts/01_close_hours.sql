-- 01 Hours to close: median and P90 per distributor per month of closed_at.
-- Population: closed tickets, excluding cancels (close_reason set) and the
-- flagged closed_before_opened rows. closed_at is the FINAL close, so a ticket
-- that was reopened carries its reopen time too.
-- Window: LAG of the monthly median per distributor -> month-over-month change.
-- @assert t_x_dist: before=base after=with_dist expect=same
-- @print_rows 14
-- @note tickets_in_scope | SELECT count(*) FROM base
-- @note excluded_cancelled | SELECT count(*) FROM cln_service_tickets WHERE status = 'closed' AND close_reason IS NOT NULL
-- @note excluded_flagged | SELECT count(*) FROM cln_service_tickets WHERE status = 'closed' AND close_reason IS NULL AND closed_before_opened
WITH
base AS (
    SELECT ticket_id, distributor_id,
           date_trunc('month', closed_at)::DATE                 AS close_month,
           date_diff('second', opened_at, closed_at) / 3600.0  AS hours_to_close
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
           count(*)                              AS tickets,
           quantile_cont(hours_to_close, 0.5)    AS median_h,
           quantile_cont(hours_to_close, 0.9)    AS p90_h
    FROM with_dist
    GROUP BY ALL
),
trended AS (
    SELECT *,
           median_h - LAG(median_h) OVER (PARTITION BY distributor_id ORDER BY close_month) AS median_mom_h
    FROM monthly
)
-- @final
SELECT close_month, distributor_id, distributor, tickets,
       round(median_h, 1) AS median_h, round(p90_h, 1) AS p90_h, round(median_mom_h, 1) AS median_mom_h
FROM trended
ORDER BY close_month DESC, distributor_id;
