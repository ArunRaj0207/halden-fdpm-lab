-- All customers with master_id: their master if auto-merged, else themselves.
-- Later days join on master_id.
CREATE OR REPLACE TABLE cln_customers AS
SELECT c.*,
       coalesce(CASE WHEN m.decision = 'auto_merge' THEN m.master_id END, c.customer_id) AS master_id,
       m.decision AS merge_decision,   -- NULL = not in any candidate pair
       m.score    AS merge_score
FROM cln_customers_base c
LEFT JOIN cln_customer_merge m USING (customer_id);
