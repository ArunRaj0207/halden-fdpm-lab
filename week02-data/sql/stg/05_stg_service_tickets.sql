-- Raw load of data/raw/service_tickets.csv: every column VARCHAR, no cleaning.
CREATE OR REPLACE TABLE stg_service_tickets AS
SELECT * FROM read_csv('data/raw/service_tickets.csv', header = true, all_varchar = true);
