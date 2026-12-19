-- 04 Technician leaderboard per region, by HEADLINE first-time-fix rate (see 02),
-- same exclusions and 30-day censoring. Technician = ticket's technician_id; each
-- technician belongs to one distributor, so one region. Minimum 10 rated tickets.
-- Rate rounded to 1 decimal so genuine ties exist; DENSE_RANK shows ties without gaps.
-- Output: top 3 ranks per region, one row per rank, with every tied technician listed.
-- Full per-technician ranking: the 'ranked' CTE.
-- @assert ev_x_tk: before=ev after=ev_tk expect=le
-- @assert ticket_x_tk: before=per_ticket after=per_ticket_t expect=same
-- @assert t_x_dist: before=per_ticket_t after=with_region expect=same
-- @print_rows 12
-- @note technicians_rated (>=10 tickets) | SELECT count(*) FROM tech
-- @note technicians_below_min | SELECT count(*) FROM tech_all WHERE n < 10
-- @note rated_technicians_at_100pct | SELECT count(*) FROM tech WHERE ftf_pct = 100
-- @note median_rated_tickets_per_tech | SELECT median(n) FROM tech
WITH
tk AS (
    SELECT ticket_id, distributor_id, technician_id
    FROM cln_service_tickets
    WHERE close_reason IS NULL AND NOT closed_before_opened
),
ev AS (SELECT ticket_id, event_id, to_status, ts FROM cln_ticket_events),
ev_tk AS (SELECT ev.* FROM ev JOIN tk USING (ticket_id)),
ordered AS (
    SELECT *,
           MIN(CASE WHEN to_status IN ('resolved', 'closed') THEN ts END) OVER (PARTITION BY ticket_id) AS first_fix_ts
    FROM ev_tk
),
per_ticket AS (
    SELECT ticket_id, any_value(first_fix_ts) AS first_fix_ts,
           coalesce(bool_or(to_status = 'reopened' AND ts > first_fix_ts
                            AND ts <= first_fix_ts + INTERVAL 30 DAY), false) AS headline_fail
    FROM ordered
    GROUP BY ticket_id
),
per_ticket_t AS (
    SELECT p.*, tk.technician_id, tk.distributor_id
    FROM per_ticket p
    LEFT JOIN tk USING (ticket_id)
),
with_region AS (
    SELECT p.*, d.region
    FROM per_ticket_t p
    LEFT JOIN cln_distributors d USING (distributor_id)
),
tech_all AS (
    SELECT region, technician_id, distributor_id,
           count(*)                         AS n,
           count(*) FILTER (WHERE NOT headline_fail) AS ok
    FROM with_region
    WHERE technician_id IS NOT NULL AND first_fix_ts < TIMESTAMP '2026-11-01'
    GROUP BY ALL
),
tech AS (
    SELECT *, round(100.0 * ok / n, 1) AS ftf_pct FROM tech_all WHERE n >= 10
),
ranked AS (
    SELECT *, DENSE_RANK() OVER (PARTITION BY region ORDER BY ftf_pct DESC) AS rnk
    FROM tech
)
-- @final
SELECT region, rnk, ftf_pct,
       count(*)                                        AS techs_tied,
       min(n) || '-' || max(n)                         AS rated_tickets_range,
       CASE WHEN count(*) <= 4 THEN string_agg(technician_id, ', ' ORDER BY n DESC, technician_id)
            ELSE string_agg(technician_id, ', ' ORDER BY n DESC, technician_id)
                     FILTER (WHERE true) [1:28] || ' ...' END AS technicians
FROM ranked
WHERE rnk <= 3
GROUP BY region, rnk, ftf_pct
ORDER BY region, rnk;
