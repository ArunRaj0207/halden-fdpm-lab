-- Status mapped via status_map (raw kept); timestamps typed; bad closed_at kept but flagged.
CREATE OR REPLACE TABLE cln_service_tickets AS
SELECT t.ticket_id,
       t.customer_id,
       t.registration_id,
       t.distributor_id,
       t.status                                                     AS status_raw,
       m.clean_status                                               AS status,     -- NULL = unmapped
       t.priority,
       strptime(t.opened_at,  '%Y-%m-%d %H:%M:%S')                  AS opened_at,
       strptime(t.updated_at, '%Y-%m-%d %H:%M:%S')                  AS updated_at,
       try_strptime(NULLIF(trim(t.closed_at), ''), '%Y-%m-%d %H:%M:%S') AS closed_at,
       coalesce(try_strptime(NULLIF(trim(t.closed_at), ''), '%Y-%m-%d %H:%M:%S')
                < strptime(t.opened_at, '%Y-%m-%d %H:%M:%S'), false) AS closed_before_opened,
       NULLIF(trim(t.close_reason), '')                             AS close_reason,
       NULLIF(trim(t.technician_id), '')                            AS technician_id,
       t.issue_category,
       NULLIF(t.tech_notes, '')                                     AS tech_notes,
       CAST(t.version AS INTEGER)                                   AS version
FROM stg_service_tickets t
LEFT JOIN status_map m ON m.raw_label = t.status;
