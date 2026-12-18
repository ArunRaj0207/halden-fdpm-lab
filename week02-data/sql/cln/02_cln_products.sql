CREATE OR REPLACE TABLE cln_products AS
SELECT trim(sku)                        AS sku,
       trim(name)                       AS name,
       trim(category)                   AS category,
       CAST(warranty_months AS INTEGER) AS warranty_months
FROM stg_products;
