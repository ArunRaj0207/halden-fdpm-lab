# Day 14: Definition of Done (isolation audit)

Run 2026-12-20 11:12 on Postgres 17.12 by `week02-data/dod/run_dod.py`.

| # | Item | Status |
|---|---|---|
| 1 | Permission truth table (25 cases) incl. stale-grant and reassignment | **PASS** |
| 2 | Isolation test suite: at least 30 tests pass, incl. pool-bleed and owner-bypass | **PASS** |
| 3 | PII-redaction recall measured against DATA_CARD.md | **PASS** |
| 4 | All six Day 9 queries run with row-count assertions | **PASS** |
| 5 | Warranty leakage per distributor in ₹ (upper bound) | **PASS** |
| 6 | Duplicate rate measured against DATA_CARD.md | **PASS, open findings** |
| 7 | ADR-004 to ADR-007 committed | **FAIL** |
| 8 | 3-minute recording for Halden's InfoSec head | **TODO (you)** |

## Evidence

### Permission truth table (25 cases) incl. stale-grant and reassignment: PASS

- truth table: 25/25 passed
- stale grant after a region transfer (test_transfer_south_to_west_revokes_south): passed
- reassignment revokes the old technician (test_reassign_revokes_old_technician): passed
- all Day 10 tests: 29 passed in 33.85s

### Isolation test suite: at least 30 tests pass, incl. pool-bleed and owner-bypass: PASS

- passed: 54 (Day 11 + 14: 22, Day 12: 32); failed: 0; skipped: 0; xfailed (kept as evidence): 1
- owner bypass (test_owner_is_subject_to_rls_when_forced): passed
- pool-bleed regression (test_pool_reused_connection_does_not_bleed_tenant): passed
- forgotten SET LOCAL ROLE fails closed (test_app_login_forgetting_role_and_tenant_sees_nothing): passed
- app login cannot bypass RLS (test_app_login_role_cannot_bypass_rls): passed

### PII-redaction recall measured against DATA_CARD.md: PASS

- notes / planted phones: 19,540 / 1,563 (DATA_CARD: 19,540 / 1,563)
- data: recall 1.0000, precision 1.0000
- hard set (25 hand-made notes): recall 0.3529, precision 0.4615: the limit the Day 12 one-pager discloses

### All six Day 9 queries run with row-count assertions: PASS

- 01_close_hours: 1/1 row-count assertions OK, 741 result rows
- 02_first_time_fix: 2/2 row-count assertions OK, 15 result rows
- 03_repeat_failures: 2/2 row-count assertions OK, 5 result rows
- 04_tech_leaderboard: 3/3 row-count assertions OK, 12 result rows
- 05_episodes: 2/2 row-count assertions OK, 2 result rows
- 06_leakage: 5/5 row-count assertions OK, 15 result rows

### Warranty leakage per distributor in ₹ (upper bound): PASS

- Chahal Electricals Pvt Ltd: ₹530,200
- Balay Appliance Distributors: ₹526,900
- Bakshi Appliance Distributors: ₹521,500
- Choudhury Sales & Service: ₹485,300
- Dewan Electricals Pvt Ltd: ₹482,000
- Balan Sales & Service: ₹472,900
- Sami Sales & Service: ₹470,800
- Maharaj Appliance Distributors: ₹466,500
- Kaul Appliance Distributors: ₹464,700
- Chander Sales & Service: ₹463,900
- Kapoor Trading Co: ₹454,800
- Chaudry Electricals Pvt Ltd: ₹451,900
- Kamdar Enterprises: ₹448,100
- Konda Sales & Service: ₹410,500
- TOTAL: ₹6,650,000

### Duplicate rate measured against DATA_CARD.md: PASS, open findings

- planted: 500 duplicate rows of 10,000 (5.00%)
- found (auto_merge + review, true pairs): 429 = 4.29% of rows; blocking misses: 0
- auto_merge precision 349/349, recall 349/500; review queue 80
- false merges on the hard negatives: 9
- open: 71 planted duplicates not found (auto + review recall 85.8%)
- open: 9 of 20 hard negatives (different people, same phone) auto-merged: ADR-004's stricter auto-merge rule (second matching field) is not implemented yet; re-measure before a pilot

### ADR-004 to ADR-007 committed: FAIL

- ADR-004-entity-resolution.md: git unavailable; 2026-12-18 · Status: proposal (thresholds to re-measure on real data in discovery)
- ADR-005-access-model.md: git unavailable; Status:** Accepted for the pilot · 2026-12-19 · Day 10
- ADR-006-tenant-isolation.md: git unavailable; Status:** Accepted for the pilot · 2026-12-19 · Day 11
- ADR-007-pipeline-read-source.md: git unavailable; Status:** Proposed · 2026-12-20 · Day 13
- decision still open: 2 ADR(s) not Accepted

### 3-minute recording for Halden's InfoSec head: TODO (you)

- manual: talk track in week02-data/dod/RECORDING_SCRIPT.md

## Test inventory

- Day 10 (permissions): 29 passed of 29
- Day 11 + Day 14 (isolation): 22 passed, 1 xfailed in 42.28s
- Day 12 (PII, masking, audit): 32 passed in 61.85s (0:01:01)
- Isolation suite total (Day 11 + 14 + 12 passed): **54**
