-- Raw load of data/raw/customers.csv: every column VARCHAR, no cleaning.
CREATE OR REPLACE TABLE stg_customers AS
SELECT * FROM read_csv('data/raw/customers.csv', header = true, all_varchar = true);
