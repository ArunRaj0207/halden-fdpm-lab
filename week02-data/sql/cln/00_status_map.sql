-- Seed: every raw status label seen in service_tickets.status and
-- ticket_events.from_status/to_status -> one clean status.
-- Clean labels map to themselves; drifted labels per DATA_CARD "Reference vocabularies".
-- The empty from_status on creation events is NOT a label and stays NULL (not "unmapped").
CREATE OR REPLACE TABLE status_map AS
SELECT * FROM (VALUES
    ('new',                 'new'),
    ('assigned',            'assigned'),
    ('visit_scheduled',     'visit_scheduled'),
    ('in_progress',         'in_progress'),
    ('awaiting_part',       'awaiting_part'),
    ('resolved',            'resolved'),
    ('closed',              'closed'),
    ('reopened',            'reopened'),
    ('Closed',              'closed'),
    ('CLOSED',              'closed'),
    ('closed-pending-part', 'awaiting_part'),
    ('Resolved?',           'resolved'),
    ('re-open',             'reopened')
) AS t(raw_label, clean_status);
