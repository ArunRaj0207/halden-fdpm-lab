# ADR-007: Where the AI pipeline reads from

**Status:** Proposed · 2026-12-20 · Day 13

## Context
The triage pipeline needs two kinds of reads from Halden's ticket data: **point lookups** (one ticket, its customer and registration, at triage time) and **analytical history** (repeat failures per serial number, first-time-fix rates, customer episodes, warranty leakage). Day 13 measured both on a 2.1M-ticket copy of Halden's data. On the same 300k rows, the six Day 9 queries ran **38–149× slower in Postgres** (Supabase free tier, Postgres 17) than in DuckDB on a laptop. The heaviest took 19.7 s against 0.33 s, because it reads every row of the 1.43M-row events table and no index helps it. A point lookup with the right index takes 0.12 ms in the database, but every call from the client pays a **118 ms network round trip**.

## Options considered
| | **Live OLTP:** query Halden's production database | **Read replica** of production | **Nightly extract** (Parquet) into DuckDB | **CDC** (Debezium-style) into a separate store |
|---|---|---|---|---|
| Freshness | Live | Seconds behind | Up to 24 h behind | Seconds to minutes |
| Load on Halden's production database | **High:** a history query scans whole tables (Day 13: 20–27 s each on a small server) during service hours | None on the primary; the replica carries it | One export a night, off-peak | Reads the write-ahead log only; no query load |
| InfoSec approval | Hardest: a vendor login on the live system | Hard: still a login, and the replica holds every column, PII included | **Easiest:** Halden runs the export inside its network, redacts and drops columns first (Day 12), and sends a file | Hard: replication access to the database log, a new always-on connector |
| Pilot build time | Low, but each history query needs tuning against a row store | Medium (Halden's DBA provisions it) | **Low:** DuckDB builds the warehouse in under 30 s for 2.1M tickets | **High:** connector, schema-change handling, a store to run |
| Fit for analytical history | Poor (row store; Day 13) | Poor (same engine as OLTP) | **Good** (columnar; Day 13) | Good once the sink is columnar |

## Decision
1. **Pilot (3 weeks): nightly extract into DuckDB, plus a small intraday feed of new and changed tickets.**
   - Halden's job exports the agreed columns as Parquet each night, with notes redacted and contact details dropped inside Halden's network (Day 12 one-pager). DuckDB serves all history queries from it.
   - New tickets cannot wait a day for triage. Every 15 minutes the pilot pulls tickets changed since its last cursor through the CRM's REST facade, using the Week 1 `updated_since` cursor sync. That is a point query, and the Day 13 index on `(distributor_id, updated_at)` serves exactly this pattern in 0.12 ms.
   - The pilot never logs in to Halden's production database.
2. **Production: CDC into a separate columnar store.** Change events stream from Halden's database log into the pipeline's own store, filtered to the agreed columns at the connector, so history stays fresh within minutes without any query load on production.
3. **Why the two differ:** the pilot optimises for InfoSec approval and build time, and 24-hour-old history is acceptable when the intraday feed keeps new tickets current. Production optimises for freshness and zero load on Halden's systems, and can justify the build and the replication access once the pilot has shown value.

## Consequences
- **Easier:** history queries run in DuckDB in well under a second at 300k tickets and about 2.5 s at 2.1M (Day 13), with no load on Halden's production system. InfoSec reviews a file transfer, not a database login. Redaction and column-dropping run inside Halden's network.
- **Harder:**
  - Two paths (nightly batch and 15-minute feed) must agree. A ticket can be in the feed but not yet in last night's history, so the pipeline must treat "no history yet" as normal, not as "no history".
  - Nightly export failures need monitoring and an alert. A missed night means stale history, not wrong data, and the triage output must show how old its history is.
  - The REST facade's rate limits (Week 1) cap the intraday feed.
  - CDC in production needs Halden's DBA, replication privileges and handling for schema changes. That project starts only after the pilot.
- **Not solved by any option:** the 118 ms round trip to a database in another region is a floor on every interactive call. Host the pilot store in the same region as the pipeline, ideally India (Day 12).

## What would make us revisit this
- Agents need triage on history less than a day old (for example, two tickets for the same appliance on the same day): move the pilot to an hourly extract, or to CDC early.
- Halden cannot export nightly or redact inside its network: use a read replica, with column-level grants and the Day 12 masking view, as the fallback.
- Ticket volume grows by another order of magnitude, or many distributors run the pipeline at once: re-measure DuckDB on a single machine against a warehouse.
