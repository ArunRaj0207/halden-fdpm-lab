-- 05 Episodes: a customer's events (across all their tickets) are split into episodes;
-- a gap of more than 7 days since that customer's previous event starts a new one.
-- Customer = cln_customers.master_id (auto-merged duplicates share one master).
-- Same computation by raw customer_id for comparison.
-- Window: LAG(ts) for the gap flag, running SUM of the flag for the episode number.
-- @assert ev_x_ticket: before=ev after=ev_t expect=same
-- @assert ev_x_customer: before=ev_t after=ev_c expect=same
-- @print_rows 5
-- @note events | SELECT count(*) FROM ev_c
-- @note longest_episode_days (master_id) | SELECT max(date_diff('day', started, ended)) FROM ep_master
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
                     OR ts - LAG(ts) OVER (PARTITION BY master_id ORDER BY ts, event_id) > INTERVAL 7 DAY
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
    FROM num_m GROUP BY ALL
),
flag_c AS (
    SELECT *, CASE WHEN LAG(ts) OVER (PARTITION BY customer_id ORDER BY ts, event_id) IS NULL
                     OR ts - LAG(ts) OVER (PARTITION BY customer_id ORDER BY ts, event_id) > INTERVAL 7 DAY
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
    FROM num_c GROUP BY ALL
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
       round(count(*) / count(DISTINCT cust), 2)              AS episodes_per_customer,
       round(avg(events), 2)                                  AS events_per_episode,
       count(*) FILTER (WHERE tickets > 1)                    AS multi_ticket_episodes,
       round(100.0 * count(*) FILTER (WHERE tickets > 1) / count(*), 2) AS multi_ticket_pct,
       round(median(date_diff('hour', started, ended) / 24.0), 1) AS median_episode_days
FROM both_keys
GROUP BY customer_key
ORDER BY customer_key DESC;
