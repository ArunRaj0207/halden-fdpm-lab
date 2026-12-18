-- Typed customers + phone_key. master_id is added later in er/04_cln_customers.sql,
-- because entity resolution needs phone_key from this table first.
CREATE OR REPLACE TABLE cln_customers_base AS
SELECT customer_id,
       distributor_id,
       full_name,                                                     -- untouched: ER scores raw names
       phone                                                     AS phone_raw,
       right(regexp_replace(phone, '[^0-9]', '', 'g'), 10)       AS phone_key,
       NULLIF(trim(email), '')                                   AS email,
       city,
       pincode,
       strptime(created_at, '%Y-%m-%d %H:%M:%S')                 AS created_at
FROM stg_customers;
