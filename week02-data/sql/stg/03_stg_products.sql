-- Raw load of data/raw/products.csv: every column VARCHAR, no cleaning.
CREATE OR REPLACE TABLE stg_products AS
SELECT * FROM read_csv('data/raw/products.csv', header = true, all_varchar = true);
