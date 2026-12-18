-- Raw load of data/raw/distributors.csv: every column VARCHAR, no cleaning.
CREATE OR REPLACE TABLE stg_distributors AS
SELECT * FROM read_csv('data/raw/distributors.csv', header = true, all_varchar = true);
