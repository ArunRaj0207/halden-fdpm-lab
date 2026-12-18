-- Raw load of data/raw/duplicate_pairs.csv: every column VARCHAR, no cleaning.
CREATE OR REPLACE TABLE stg_duplicate_pairs AS
SELECT * FROM read_csv('data/raw/duplicate_pairs.csv', header = true, all_varchar = true);
