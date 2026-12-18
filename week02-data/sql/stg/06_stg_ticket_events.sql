-- Raw load of data/raw/ticket_events.csv: every column VARCHAR, no cleaning.
CREATE OR REPLACE TABLE stg_ticket_events AS
SELECT * FROM read_csv('data/raw/ticket_events.csv', header = true, all_varchar = true);
