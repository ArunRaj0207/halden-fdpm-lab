-- Postgres port of marts/02_first_time_fix.sql. INTERVAL 30 DAY -> INTERVAL '30 days'.
-- @assert ev_x_tk: before=ev after=ev_tk expect=le
-- @assert ticket_x_dist: before=per_ticket after=per_ticket_d expect=same
-- @print_rows 15
WITH
tk AS (
    SELECT ticket_id, distributor_id
    FROM cln_service_tickets
    WHERE close_reason IS NULL AND NOT closed_before_opened
),
ev AS (SELECT ticket_id, event_id, to_status, ts FROM cln_ticket_events),
ev_tk AS (SELECT ev.* FROM ev JOIN tk USING (ticket_id)),
ordered AS (
    SELECT *,
           LEAD(to_status) OVER w AS next_status,
           LEAD(ts)        OVER w AS next_ts,
           MIN(CASE WHEN to_status IN ('resolved', 'closed') THEN ts END) OVER (PARTITION BY ticket_id) AS first_fix_ts,
           MIN(CASE WHEN to_status = 'closed' THEN ts END)                OVER (PARTITION BY ticket_id) AS first_close_ts
    FROM ev_tk
    WINDOW w AS (PARTITION BY ticket_id ORDER BY ts, event_id)
),
per_ticket AS (
    SELECT ticket_id,
           any_value(first_fix_ts)   AS first_fix_ts,
           any_value(first_close_ts) AS first_close_ts,
           coalesce(bool_or(to_status = 'reopened' AND ts > first_fix_ts
                            AND ts <= first_fix_ts + INTERVAL '30 days'), false)         AS headline_fail,
           coalesce(bool_or(to_status = 'closed' AND ts = first_close_ts
                            AND next_status = 'reopened'
                            AND next_ts <= ts + INTERVAL '30 days'), false)              AS literal_fail,
           coalesce(bool_or(to_status = 'reopened' AND ts > first_fix_ts
                            AND (first_close_ts IS NULL OR ts < first_close_ts)), false) AS reopen_before_first_close
    FROM ordered
    GROUP BY ticket_id
),
per_ticket_d AS (
    SELECT p.*, tk.distributor_id
    FROM per_ticket p
    LEFT JOIN tk USING (ticket_id)
),
agg AS (
    SELECT coalesce(distributor_id, 'ALL') AS distributor_id,
           count(*) FILTER (WHERE first_fix_ts < TIMESTAMP '2026-11-01')                         AS n_headline,
           count(*) FILTER (WHERE first_fix_ts < TIMESTAMP '2026-11-01' AND NOT headline_fail)  AS ok_headline,
           count(*) FILTER (WHERE first_close_ts < TIMESTAMP '2026-11-01')                       AS n_literal,
           count(*) FILTER (WHERE first_close_ts < TIMESTAMP '2026-11-01' AND NOT literal_fail) AS ok_literal
    FROM per_ticket_d
    GROUP BY GROUPING SETS ((distributor_id), ())
)
-- @final
SELECT distributor_id,
       n_headline,
       round(100.0 * ok_headline / n_headline, 2)                                   AS ftf_headline_pct,
       n_literal,
       round(100.0 * ok_literal / n_literal, 2)                                     AS ftf_literal_pct,
       round(100.0 * ok_headline / n_headline - 100.0 * ok_literal / n_literal, 2)  AS diff_pts
FROM agg
ORDER BY distributor_id = 'ALL' DESC, distributor_id;
