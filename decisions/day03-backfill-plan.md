# Day 3: Backfill plan for Halden's 2.1 million historical tickets

2026-12-10 · Status: proposal, to agree with Halden IT

## The problem in numbers

| | Value | Source |
| --- | --- | --- |
| Historical tickets | 2.1 million | Halden |
| API pages (100 tickets each) | 21,000, about 24,000 with ~12% retries | Day 3 measured retry rate |
| Measured sync speed | ~21 pages/min (258 pages in 12.1 min, throttled to 25 req/min) | Day 3 run |
| **Time through the API** | **~17 hours** (curriculum estimate at the full 30/min: 11.7 h) | |
| Halden API capacity left for other users of our key during that time | none | rate limit 30/min per key |

Two risks measured on Day 3 make a 17-hour API read worse than it looks:

1. **Data changes during the read.** Tickets updated mid-sync jump past the cursor and are read again (743 extra rows in a 12-minute run).
2. **A source rollback silently skips records.** When the source was restored mid-sync, a resumed cursor finished without error but missed 1,225 tickets (7,959 in a longer run). Only the reconciliation check caught it. A backup restore or failover during a 17-hour window is a real possibility.

## Options

| Option | What Halden IT must do | Lead time | Security review risk | Verdict |
| --- | --- | --- | --- | --- |
| **Bulk database export over SFTP** | DBA exports the tickets table (and events) to files at one point in time; opens an SFTP drop | Days to 2 weeks | Medium: data leaves their boundary in bulk; needs the Day 12 data-handling one-pager | **Primary** |
| Off-hours API window | Nothing new: we run the existing API sync at night over 2-3 nights | None | Low: uses access already approved | **Fallback** |
| Temporary rate-limit raise | Change API gateway settings for our key, e.g. 300/min for a weekend | Days; needs a change request | Low-medium: load on a 12-year-old production system | Not chosen: puts their production CRM at risk for our convenience |
| Read replica | DBA provisions a replica and grants read access | Weeks | High: direct database access for a vendor | Not chosen for the pilot; consider for production (ADR-007, Day 13) |

## Decision

1. **The pilot does not wait for history.** The last 90 days (~120,000 tickets, ~1,200 pages) syncs through the existing API in about **1 hour**, with no new access. That is enough for the pilot's baselines and evals.
2. **Primary path for the full history: a one-time bulk export over SFTP**, taken at a single point in time. A snapshot cannot drift or be rolled back mid-read, which removes both Day 3 risks.
3. **Fallback if the export is refused or stuck in security review:** the off-hours API window, run at night over 2-3 nights with the Day 3 client (throttled, checkpointed, reconciled after each night).
4. **After the backfill, the API is used only for changes:** `updated_since` from the export's timestamp minus an overlap (ADR-001).

## Verification (all four, after every load)

| Check | Catches |
| --- | --- |
| Total row count vs Halden's own count | Missing rows |
| Counts per month and per status vs the source | A missing month or status that a matching total would hide |
| Checksum of all ticket IDs vs the source | Swapped or substituted rows that counts miss |
| 50 random tickets compared field by field with the CRM screen | Wrong values, mangled dates, encoding problems |

Any mismatch blocks the backfill from being used and triggers a reload of the affected range.

## Risks

- **Security review delays the export.** Mitigation: the pilot runs on the 90-day API slice meanwhile; the Day 12 one-pager goes to InfoSec with the request.
- **Export format surprises** (dirty dates, status drift, encodings). Mitigation: ask for a 1,000-row sample first and run the Week 2 cleaning layers on it.
- **The export and the API disagree at the seam.** Mitigation: start API change-sync from the export timestamp minus 24 hours; the version-based upsert resolves overlaps.
- **Halden restores or fails over during the fallback API run.** Mitigation: reconciliation after each night; on mismatch, reload that night's range.

## Email to Halden's IT head

> **Subject:** Historical ticket data for the warranty pilot: one request, one fallback
>
> Hi [name],
>
> For the warranty triage pilot we need Halden's historical service tickets (about 2.1 million). Pulling them through the CRM API would take roughly 17 hours of continuous calls and use our whole API allowance for that time, so we'd rather not load your production system that way.
>
> **Our request:** a one-time export of the service tickets and ticket events tables as CSV, taken at a single point in time, delivered to an SFTP folder you control. A 1,000-row sample first would let us check the format before the full file.
>
> **What we'll do with it:** load it into the pilot environment described in the data-handling note (attached), keep it for the pilot only, and delete it at the end. No customer phone numbers or emails leave in clear text if you can mask them in the export; we can work with masked values.
>
> **We're not blocked meanwhile:** we'll start the pilot with the last 90 days through the existing API (about an hour, off-peak).
>
> **If an export isn't possible soon,** we can instead run the API pull overnight over two or three nights at our normal throttled rate. Could you tell us which nights avoid your backup windows?
>
> Could we have a 15-minute call this week to agree the export format and who on your side owns it?
>
> Thanks,
> Arun
