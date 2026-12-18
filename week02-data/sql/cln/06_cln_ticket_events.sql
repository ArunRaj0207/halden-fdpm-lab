-- from/to status mapped via status_map (raw kept). Creation events have empty
-- from_status: raw and mapped both NULL, which is correct, not unmapped.
CREATE OR REPLACE TABLE cln_ticket_events AS
SELECT e.event_id,
       e.ticket_id,
       NULLIF(trim(e.from_status), '')               AS from_status_raw,
       mf.clean_status                               AS from_status,
       NULLIF(trim(e.to_status), '')                 AS to_status_raw,
       mt.clean_status                               AS to_status,
       e.actor,
       strptime(e.ts, '%Y-%m-%d %H:%M:%S')           AS ts
FROM stg_ticket_events e
LEFT JOIN status_map mf ON mf.raw_label = NULLIF(trim(e.from_status), '')
LEFT JOIN status_map mt ON mt.raw_label = NULLIF(trim(e.to_status), '');
