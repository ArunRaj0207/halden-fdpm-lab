-- Hand-made HARD NEGATIVES: 20 pairs of DIFFERENT people who share one phone, as
-- happens in Indian households (one family number on every registration).
-- The generated data has none, so precision on it is 100% by construction.
-- These are scored with exactly the same rule as real candidates
-- (normalised-name jaro_winkler: lower, strip dots, collapse spaces, trim; >=0.92 auto_merge, 0.80-0.92 review, else ignore)
-- and live only in this table: never in cln_customers or cln_customer_merge.
-- Keep thresholds in sync with 02_cln_customer_merge.sql.
CREATE OR REPLACE TABLE er_hard_negatives AS
WITH seed(pair_id, name_a, phone_a, name_b, phone_b, relation) AS (VALUES
    ('HN01', 'Ramesh Kumar',        '9840012345',     'Suresh Kumar',          '+91-9840012345', 'brothers'),
    ('HN02', 'Priya Sharma',        '9811122233',     'Pooja Sharma',          '09811122233',    'sisters'),
    ('HN03', 'Mohan Lal Verma',     '9415566778',     'Rohan Verma',           '94155 66778',    'father / son'),
    ('HN04', 'K. Ramachandran',     '9444455566',     'K. Ravichandran',       '9444455566',     'brothers, father''s initial'),
    ('HN05', 'Anil Patel',          '9825011122',     'Sunil Patel',           '+91-9825011122', 'brothers'),
    ('HN06', 'Sunita Devi',         '9934123456',     'Anita Devi',            '9934123456',     'sisters-in-law'),
    ('HN07', 'Rahul Singh',         '9876501234',     'Rohit Singh',           '09876501234',    'cousins'),
    ('HN08', 'Lakshmi Narayanan',   '9003344556',     'Lakshmi Narasimhan',    '9003344556',     'mother / uncle'),
    ('HN09', 'Arjun Reddy',         '9848022338',     'Arun Reddy',            '98480 22338',    'brothers'),
    ('HN10', 'Deepak Joshi',        '9822233344',     'Deepika Joshi',         '9822233344',     'siblings'),
    ('HN11', 'Manoj Yadav',         '9450011223',     'Manju Yadav',           '+91-9450011223', 'husband / wife'),
    ('HN12', 'Srinivas Rao',        '9866012345',     'S. Nikhil Rao',         '9866012345',     'father / son, father''s initial'),
    ('HN13', 'Kavita Mehta',        '9820098765',     'Kavya Mehta',           '09820098765',    'mother / daughter'),
    ('HN14', 'Abdul Rahman',        '9895012345',     'Abdul Rahim',           '9895012345',     'brothers'),
    ('HN15', 'Gurpreet Kaur',       '9814012345',     'Harpreet Kaur',         '98140 12345',    'sisters'),
    ('HN16', 'Vijay Kumar',         '9845098450',     'Vinay Kumar',           '9845098450',     'brothers'),
    ('HN17', 'Meena Iyer',          '9840198401',     'Meera Iyer',            '+91-9840198401', 'sisters'),
    ('HN18', 'Prakash Nair',        '9447012345',     'Prakash Nair',          '9447012345',     'father / son, same name'),
    ('HN19', 'Neha Agarwal',        '9831012345',     'Sneha Agarwal',         '09831012345',    'cousins'),
    ('HN20', 'Ashok Chatterjee',    '9830098300',     'Alok Chatterjee',       '9830098300',     'brothers')
),
normed AS (
    SELECT *, trim(regexp_replace(replace(lower(name_a), '.', ''), '\s+', ' ', 'g')) AS name_a_norm,
              trim(regexp_replace(replace(lower(name_b), '.', ''), '\s+', ' ', 'g')) AS name_b_norm
    FROM seed
)
SELECT pair_id, relation, name_a, name_b, name_a_norm, name_b_norm, phone_a, phone_b,
       right(regexp_replace(phone_a, '[^0-9]', '', 'g'), 10) AS phone_key_a,
       right(regexp_replace(phone_b, '[^0-9]', '', 'g'), 10) AS phone_key_b,
       jaro_winkler_similarity(name_a_norm, name_b_norm)               AS score,
       CASE WHEN jaro_winkler_similarity(name_a_norm, name_b_norm) >= 0.92 THEN 'auto_merge'
            WHEN jaro_winkler_similarity(name_a_norm, name_b_norm) >= 0.80 THEN 'review'
            ELSE 'ignore' END                                 AS decision
FROM normed;
