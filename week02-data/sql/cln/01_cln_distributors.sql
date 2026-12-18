CREATE OR REPLACE TABLE cln_distributors AS
SELECT trim(distributor_id) AS distributor_id,
       trim(name)           AS name,
       trim(region)         AS region,
       trim(state)          AS state
FROM stg_distributors;
