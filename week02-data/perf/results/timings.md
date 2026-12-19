# Day 13 timings

Median of 3 timed runs after 1 warm-up. 300k = every 7th ticket of the 2.1M set, with its events, customers, registrations; Postgres has only the columns the queries read.

| Query | DuckDB 2.1M (s) | DuckDB 300k (s) | Postgres 300k (s) | Postgres vs DuckDB, 300k | Result check |
|---|---|---|---|---|---|
| 01_close_hours | 0.026 | 0.011 | 1.022 | 93.4x | same (2 rows differ by one rounding unit) |
| 02_first_time_fix | 1.026 | 0.137 | 7.913 | 57.6x | identical |
| 03_repeat_failures | 0.162 | 0.034 | 1.299 | 38.4x | same rows, different order |
| 04_tech_leaderboard | 0.621 | 0.086 | 6.148 | 71.8x | identical |
| 05_episodes | 2.470 | 0.331 | 19.718 | 59.5x | identical |
| 06_leakage | 0.177 | 0.033 | 4.866 | 149.2x | identical |

DuckDB: arm64 Darwin, DuckDB 2.0.1; Postgres: Postgres 17.12

## Step 6: EXPLAIN and the (distributor_id, updated_at) index

| Query | Before index | After index | Plan after |
|---|---|---|---|
| Agent queue, database time (EXPLAIN ANALYZE) | 29.27 ms | 0.12 ms | Index Scan Backward using tickets_dist_updated on cln_service_tickets |
| Agent queue, wall clock from the client | 148.9 ms | 119.2 ms | network round trip alone: 118.3 ms |
| Slowest mart: 05_episodes | 27.45 s | 22.8 s | index used: False |

Index size: 9256 kB. Slowest mart, one EXPLAIN ANALYZE run each. With work_mem 64MB: 24.81 s (sorts: quicksort  Memory: 62543kB; external merge  Disk: 78072kB; external merge  Disk: 78072kB; default work_mem: external merge  Disk: 42424kB; external merge  Disk: 78104kB; external merge  Disk: 78104kB).

## Step 7: RLS overhead (DIST03 dashboard: status counts)

Database execution time (EXPLAIN ANALYZE, median of 5); wall clock from the client in brackets.

| Variant | With index (ms) | Without index (ms) |
|---|---|---|
| owner + WHERE (no RLS) | 17.64 (136.7) | 32.23 (152.1) |
| app_user, current_setting() per row | 17.63 (136.6) | 59.24 (177.7) |
| app_user, (SELECT current_setting()) once | 17.7 (137.8) | 33.3 (152.3) |
