-- Blocking: candidate pairs are customers sharing phone_key.
-- Master = earlier created_at (tie -> lower customer_id).
-- Run 2: names normalised before scoring (lower, strip dots, collapse spaces, trim).
-- Raw names kept in master_name / customer_name; normalised in *_name_norm.
CREATE OR REPLACE TABLE er_candidate_pairs AS
WITH n AS (
    SELECT *, trim(regexp_replace(replace(lower(full_name), '.', ''), '\s+', ' ', 'g')) AS name_norm
    FROM cln_customers_base
)
SELECT CASE WHEN (a.created_at, a.customer_id) <= (b.created_at, b.customer_id)
            THEN a.customer_id ELSE b.customer_id END       AS master_id,
       CASE WHEN (a.created_at, a.customer_id) <= (b.created_at, b.customer_id)
            THEN b.customer_id ELSE a.customer_id END       AS customer_id,
       a.phone_key,
       CASE WHEN (a.created_at, a.customer_id) <= (b.created_at, b.customer_id)
            THEN a.full_name ELSE b.full_name END           AS master_name,
       CASE WHEN (a.created_at, a.customer_id) <= (b.created_at, b.customer_id)
            THEN b.full_name ELSE a.full_name END           AS customer_name,
       CASE WHEN (a.created_at, a.customer_id) <= (b.created_at, b.customer_id)
            THEN a.name_norm ELSE b.name_norm END           AS master_name_norm,
       CASE WHEN (a.created_at, a.customer_id) <= (b.created_at, b.customer_id)
            THEN b.name_norm ELSE a.name_norm END           AS customer_name_norm,
       jaro_winkler_similarity(a.name_norm, b.name_norm)    AS score
FROM n a
JOIN n b
  ON a.phone_key = b.phone_key
 AND a.customer_id < b.customer_id;
