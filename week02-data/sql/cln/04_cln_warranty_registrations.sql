-- purchase_date arrives in three formats. Classify each row by pattern, then parse
-- with that pattern's own format string. No parser ever guesses MM/DD.
CREATE OR REPLACE TABLE cln_warranty_registrations AS
WITH classified AS (
    SELECT *,
           trim(purchase_date) AS pd,
           CASE
               WHEN regexp_full_match(trim(purchase_date), '\d{2}/\d{2}/\d{4}')         THEN 'DD/MM/YYYY'
               WHEN regexp_full_match(trim(purchase_date), '\d{4}-\d{2}-\d{2}')         THEN 'YYYY-MM-DD'
               WHEN regexp_full_match(trim(purchase_date), '\d{2}-[A-Za-z]{3}-\d{2}')   THEN 'DD-Mon-YY'
               ELSE 'unrecognised'
           END AS purchase_date_format
    FROM stg_warranty_registrations
)
SELECT registration_id,
       customer_id,
       sku,
       NULLIF(trim(serial_no), '') AS serial_no,
       purchase_date              AS purchase_date_raw,
       purchase_date_format,
       CAST(CASE purchase_date_format
                WHEN 'DD/MM/YYYY' THEN try_strptime(pd, '%d/%m/%Y')
                WHEN 'YYYY-MM-DD' THEN try_strptime(pd, '%Y-%m-%d')
                WHEN 'DD-Mon-YY'  THEN try_strptime(pd, '%d-%b-%y')   -- 2-digit year: 21 -> 2021
            END AS DATE)          AS purchase_date,
       invoice_no,
       channel
FROM classified;
