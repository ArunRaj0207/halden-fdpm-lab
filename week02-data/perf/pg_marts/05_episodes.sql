-- Postgres port of marts/05_episodes.sql. GROUP BY ALL -> explicit; count/count is
-- integer division in Postgres -> cast to numeric; DuckDB date_diff('hour') counts hour
-- boundaries -> difference of date_trunc('hour', ...).
-- @assert ev_x_ticket: before=ev after=ev_t expect=same
-- @assert ev_x_customer: before=ev_t after=ev_c expect=same
-- @print_rows 5
WITH
ev AS (SELECT event_id, ticket_id, ts FROM cln_ticket_events),
ev_t AS (
    SELECT ev.*, t.customer_id
    FROM ev LEFT JOIN cln_service_tickets t USING (ticket_id)
),
ev_c AS (
    SELECT e.*, c.master_id
    FROM ev_t e LEFT JOIN cln_customers c USING (customer_id)
),
flag_m AS (
    SELECT *, CASE WHEN LAG(ts) OVER (PARTITION BY master_id ORDER BY ts, event_id) IS NULL
                     OR ts - LAG(ts) OVER (PARTITION BY master_id ORDER BY ts, event_id) > INTERVAL '7 days'
                   THEN 1 ELSE 0 END AS new_ep
    FROM ev_c
),
num_m AS (
    SELECT *, SUM(new_ep) OVER (PARTITION BY master_id ORDER BY ts, event_id
                                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS episode_no
    FROM flag_m
),
ep_master AS (
    SELECT master_id AS cust, episode_no, min(ts) AS started, max(ts) AS ended,
           count(*) AS events, count(DISTINCT ticket_id) AS tickets
    FROM num_m GROUP BY master_id, episode_no
),
flag_c AS (
    SELECT *, CASE WHEN LAG(ts) OVER (PARTITION BY customer_id ORDER BY ts, event_id) IS NULL
                     OR ts - LAG(ts) OVER (PARTITION BY customer_id ORDER BY ts, event_id) > INTERVAL '7 days'
                   THEN 1 ELSE 0 END AS new_ep
    FROM ev_c
),
num_c AS (
    SELECT *, SUM(new_ep) OVER (PARTITION BY customer_id ORDER BY ts, event_id
                                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS episode_no
    FROM flag_c
),
ep_cust AS (
    SELECT customer_id AS cust, episode_no, min(ts) AS started, max(ts) AS ended,
           count(*) AS events, count(DISTINCT ticket_id) AS tickets
    FROM num_c GROUP BY customer_id, episode_no
),
both_keys AS (
    SELECT 'master_id' AS customer_key, * FROM ep_master
    UNION ALL
    SELECT 'customer_id', * FROM ep_cust
)
-- @final
SELECT customer_key,
       count(DISTINCT cust)                                   AS customers_with_events,
       count(*)                                               AS episodes,
       round(count(*)::numeric / count(DISTINCT cust), 2)     AS episodes_per_customer,
       round(avg(events), 2)                                  AS events_per_episode,
       count(*) FILTER (WHERE tickets > 1)                    AS multi_ticket_episodes,
       round(100.0 * count(*) FILTER (WHERE tickets > 1) / count(*), 2) AS multi_ticket_pct,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY
             extract(epoch FROM date_trunc('hour', ended) - date_trunc('hour', started)) / 3600 / 24.0))::numeric, 1)
                                                              AS median_episode_days
FROM both_keys
GROUP BY customer_key
ORDER BY customer_key DESC;
