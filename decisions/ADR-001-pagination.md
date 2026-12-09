# ADR-001: Pagination for syncing Halden data that changes during the sync

2026-12-09 · Status: accepted (pilot)

## Context

Halden's legacy CRM exposes customers with page numbers (offset) and tickets with a cursor and an `updated_since` filter. The data changes while we read it: about 20 tickets every 10 seconds in the mock, and new customers at any time. We need one full copy of 25,000 tickets, then changes every 15 minutes.

The Day 2 experiment (`week01-integrations/experiments/offset_bug.py`) paged through 10,000 customers by page number and inserted 50 new customers after page 10:

| Result | Value |
| --- | --- |
| Rows received | 10,050 |
| Customers seen twice | 50 |
| New customers never seen | 50 of 50 |
| Errors raised | 0 |

The sync looked complete, with more rows than it started with, but held 50 duplicates and missed every new record. With deletes instead of inserts, records would shift up and real customers would be skipped silently.

## Options considered

1. **Offset (page numbers).** Simplest. Fails silently whenever records are inserted or deleted mid-sync, as measured above.
2. **Cursor only.** Stable: each page continues after the last `(updated_at, ticket_id)` seen, so inserts cannot shift it. But re-reading all 25,000 tickets every 15 minutes is 250 requests against a 30 requests/minute limit (over 8 minutes per run).
3. **`updated_since` only.** Cheap for changes, but on its own has no tie-breaker for the many tickets that share the same `updated_at` second.
4. **Cursor for the full copy, then `updated_since` plus cursor for changes.** Combines a stable full read with cheap incremental reads.

## Decision

Option 4, with two rules:

1. **Full copy:** page through all tickets with the cursor, ordered by `(updated_at, ticket_id)`. Save the cursor after every page so a crash resumes instead of restarting (Day 3).
2. **Incremental sync every 15 minutes:** request `updated_since = last checkpoint minus 5 minutes`, paged with the cursor. The 5-minute overlap re-reads some tickets on purpose, so tickets that share the checkpoint's second, or arrive late, are never missed.
3. **Storing results:** upsert by `ticket_id`, and apply a row only if its `version` is higher than the stored one. A ticket updated mid-sync comes back later in the cursor order with a higher version; it replaces the old copy instead of becoming a duplicate.
4. **Customers** (offset only today): until the API changes, sync them with the overlap-and-upsert rule, then compare the distinct `customer_id` count with the server's `total` after every run and alert on any gap.

## Consequences

- **Easier:** no silent misses on tickets; crash recovery from a saved cursor; incremental runs cost a few requests instead of 250.
- **Harder:** the overlap means re-reading some tickets every run, so storage must be idempotent (upsert plus version check). The customers sync stays a known weak point until Halden adds a stable key.
- **What we promise the client:** every change is delivered at least once and stored once. We never claim "exactly once" delivery.

## Questions for Halden's API owner (if only page numbers existed)

1. **Can you add a stable sort key?** Ordering by a unique, never-changing ID, oldest first, stops new records from shifting pages already read.
2. **Can you add an `updated_since` filter?** Then we fetch only what changed instead of re-reading everything.

Considered but not asked first: a one-off **snapshot export** (useful for the 2.1 million historical tickets, see Day 3's backfill plan) and a **read replica** (removes load from production, but needs DBA work and security review).

## What would make us revisit this

- Halden's API adds webhooks or change data capture: then webhooks become hints and this sync becomes the reconciliation job (Day 5, ADR-003).
- Change volume grows so that a 15-minute incremental run exceeds the rate limit.
- The customers endpoint gains a cursor or `updated_since`: drop the count-and-alert workaround.
