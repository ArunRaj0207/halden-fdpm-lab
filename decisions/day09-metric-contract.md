# Day 9: Metric contract for the Halden pilot

2026-12-19 · Status: proposal, to agree with the Service Head and Finance Controller before the pilot reports anything

Every number the pilot reports uses exactly these definitions. Source: `week02-data/halden.duckdb` (`cln_*` tables), queries in `week02-data/marts/`. Baselines are from the synthetic data (data cut-off 2026-11-30) and will be recomputed on Halden's real export.

## Common rules

- **Serviced ticket:** status `closed`, no `close_reason` (not cancelled), and a visit or a remote fix in its events.
- **Always excluded:** cancelled tickets (`close_reason` set; 3,598) and tickets whose `closed_at` is before `opened_at` (data defect; 500 flagged).
- **Status skipped:** a ticket that goes from `new` straight to `closed` with no visit or sign-off events (834 in scope). This is not treated as misconduct: field staff often do the work and close their jobs together at the end of the day. The close time is real; the sign-off time is unknown. Reported weekly as a data-quality count.
- **Censoring:** a ticket enters a time-window metric only once its window has fully passed (for example, 30 days after its first fix).
- **Reopened tickets** (a `reopened` event after a sign-off or close): reported in their own line for time metrics; counted by the first-time-fix rate.

## KPI 1a: Time to sign-off (owner: Service Head)

| Field | Definition |
| --- | --- |
| **Meaning** | How long until the technician says the job is done |
| **Measure** | Hours from `opened_at` to the ticket's first `resolved` event |
| **Grain** | Per distributor per month of sign-off; median and P90 |
| **In scope** | Serviced tickets with a `resolved` event; never-reopened and reopened shown separately |
| **Excluded** | Common exclusions; status-skipped tickets (no sign-off time) |
| **Source** | `cln_service_tickets`, `cln_ticket_events`, `cln_distributors` |
| **Baseline** | Median 86.6 h, P90 191.6 h (13,934 tickets) |

## KPI 1b: Time to final close (owner: Finance Controller)

| Field | Definition |
| --- | --- |
| **Meaning** | How long until the ticket is closed after parts reconciliation |
| **Measure** | Hours from `opened_at` to `closed_at` (the final close) |
| **Grain** | Per distributor per month of close; median and P90 |
| **In scope** | Serviced tickets, **including** status-skipped ones (their close time is real); never-reopened and reopened shown separately |
| **Excluded** | Common exclusions |
| **Source** | `cln_service_tickets`, `cln_distributors`; query `01_close_hours.sql` |
| **Baseline** | Median 202.9 h, P90 654.4 h on the 13,934 tickets that also have a sign-off; median 197.5 h, P90 621.4 h with status-skipped tickets included |

**Never report either as just "time to close".** They measure different moments and rank distributors differently.

## KPI 2: First-time-fix rate (owner: Service Head)

| Field | Definition |
| --- | --- |
| **Meaning** | Share of tickets with a sign-off (a first `resolved` or `closed` event) fixed on the first attempt, from the customer's side, **whatever their current status**. Not limited to tickets closed today: that would drop tickets that were reopened and are still open, the clearest failures (found on Day 14.5) |
| **Measure** | Not followed by a `reopened` event within 30 days of the ticket's first `resolved` or `closed` event |
| **Grain** | Per distributor per month; per technician only with at least 30 tickets |
| **Excluded** | Common exclusions; tickets whose 30-day window has not passed; **status-skipped tickets** (they have no recorded fix and were never reopened, so they could only ever count as successes and would flatter the rate) |
| **Source** | `cln_service_tickets`, `cln_ticket_events`; query `02_first_time_fix.sql` |
| **Baseline** | Day 9 SQL: 92.0% (13,117 tickets), before the status-skipped exclusion. Contract definition (status-skipped excluded): about 91.4% on 12,283 tickets; exact figure in `fluency/RESULTS.md`. The literal "reopen after first close" version is 91.9% |

## KPI 3: Maximum possible warranty leakage (owner: Finance Controller)

| Field | Definition |
| --- | --- |
| **Meaning** | The most Halden could be paying for repairs the warranty didn't require |
| **Measure** | Serviced tickets where `purchase_date + warranty_months` is before `opened_at`, × average repair cost per category (AC ₹4,200, fridge ₹3,100, washer ₹2,600, purifier ₹1,400) |
| **Grain** | Total ₹ per distributor per month of `opened_at` |
| **Excluded** | Common exclusions; registrations with no purchase date or product |
| **Source** | `cln_service_tickets`, `cln_warranty_registrations`, `cln_products`; query `06_leakage.sql` |
| **Baseline** | ₹66.5 lakh over the data period; 2,552 of 14,520 serviced tickets (17.6%) out of warranty |

**This is an upper bound**, always labelled "maximum possible leakage". There is no field showing which repairs were charged, so it assumes every out-of-warranty repair was free. Finance is asked to provide charged-repair data in discovery; the metric becomes actual leakage once that arrives.

## Known disputes

1. **"Closed" means two different moments.** Service counts technician sign-off; Finance counts final close after parts reconciliation. On the same 13,934 tickets: median 86.6 h vs 202.9 h; P90 191.6 h vs 654.4 h. Resolved by reporting both under different names (KPI 1a, 1b).
2. **The gap between them is mostly reopens.** Per ticket, sign-off to final close takes a median 96.7 h for tickets never reopened and 875.1 h for reopened ones. "Gap" is always measured per ticket, never as one median minus another.
3. **The definitions rank distributors differently.** DIST10 has the best P90 to sign-off but the 5th-worst P90 to close. Targets name the KPI they apply to.
4. **Status-skipped tickets**: their real completion time is unknown, so KPI 1a can only cover tickets whose technicians updated the status. **Competing explanations:** end-of-day batch closing (work done, updates skipped), closing without the work to protect an SLA, or duplicates closed without a cancel reason. Each needs a different fix (app, incentives, data entry).
   - **Screening test (`day09` read-only checks), run on every real export:** hour of day of the close; closures by the same technician within 10 minutes; 30-day reopen rate; share from the top 10% of technicians **compared with a random baseline at the same counts**.
   - **On the synthetic data** (planted at random) all four show no pattern: 33.5% vs 34.0% closed overnight; 0 closing bursts; top-10% share 39.8% vs 38.8% expected by chance. The only difference, 0% vs 8.3% reopened, comes from how the generator built them.
   - **Lesson:** a concentration figure without a random baseline looks like a few bad actors when it is chance. Confirm the explanation in Week 5 interviews with field staff.
5. **Leakage is an upper bound** until Finance shares which repairs were charged; 666 technician notes mention a "chargeable visit", which suggests some were.

## Data caveats on today's other queries

- **Repeat failures (30.5% within 90 days)** are likely an artefact of the synthetic data (tickets assigned randomly to registrations) and are not reported as a Halden finding.
- **The technician leaderboard** is not reported: 242 technicians tie at 100% on 10-23 tickets. Per-technician rates need at least 30 tickets and a confidence range.
