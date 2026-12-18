-- Raw load of data/raw/warranty_registrations.csv: every column VARCHAR, no cleaning.
CREATE OR REPLACE TABLE stg_warranty_registrations AS
SELECT * FROM read_csv('data/raw/warranty_registrations.csv', header = true, all_varchar = true);
