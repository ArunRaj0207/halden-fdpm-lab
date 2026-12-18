-- Pairs needing a human decision, names side by side.
CREATE OR REPLACE TABLE review_queue AS
SELECT m.customer_id, p.customer_name, m.master_id, p.master_name, p.phone_key, m.score
FROM cln_customer_merge m
JOIN er_candidate_pairs p USING (customer_id, master_id)
WHERE m.decision = 'review'
ORDER BY m.score DESC;
