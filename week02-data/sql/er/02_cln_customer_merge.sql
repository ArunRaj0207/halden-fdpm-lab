-- One row per non-master customer in a candidate pair.
-- score comes from er_candidate_pairs (normalised names, see 01).
-- Thresholds: >=0.92 auto_merge, 0.80-<0.92 review, <0.80 ignore (keep in sync with 00_hard_negatives.sql).
CREATE OR REPLACE TABLE cln_customer_merge AS
SELECT customer_id,
       master_id,
       score,
       CASE WHEN score >= 0.92 THEN 'auto_merge'
            WHEN score >= 0.80 THEN 'review'
            ELSE 'ignore' END AS decision
FROM er_candidate_pairs;
