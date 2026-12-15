# ADR-003: Webhooks are hints, polling is truth

2026-12-15 · Status: accepted (pilot) · Diagram: `day05-webhooks-polling.png`

## Context

Halden's CRM can push `ticket.updated` webhooks. Day 5 tested a naive receiver against four failures and then a fixed receiver (`webhooks/receiver_v2.py`) against all of them at once:

| Failure | Naive receiver | Receiver v2 |
| --- | --- | --- |
| Every event delivered twice | data fine, 200 duplicate customer messages | 0 duplicate messages |
| Out of order (shuffle 20, 5 tickets) | 4 of 5 tickets wrong | 0 wrong |
| 5% bad signatures | 13 forged events accepted, invisible to data checks | 0 accepted (421 rejected and retried, 0 lost) |
| Handler slower than sender's timeout | sender: 0 delivered, 10 dead; receiver: 40 messages for 10 changes | sender: 10 delivered; 10 messages |
| All at once, 4,000 events | n/a | 0 status differences, 0 duplicates, 0 dead |

v2 fixes everything that reaches it. It cannot fix an event that **never arrives**: in the naive test (d) the sender gave up on all 10 events, and a real sender can drop events during its own outage, deploy or misconfiguration. Day 3 also showed a source rollback silently invalidating a sync (7,959 tickets missed) that only a count against the source caught.

## Options considered

1. **Webhooks only.** Fastest and cheapest. A lost, abandoned or never-sent event is never recovered, and nothing tells you.
2. **Polling only.** Complete and simple, but changes arrive only once per interval, and each run costs API requests.
3. **Webhooks for speed, polling for truth.** Webhooks keep the local copy fresh in seconds; a reconciliation job periodically asks the source what changed and corrects anything webhooks missed.

## Decision

Option 3.

1. **Fast path: webhooks** through receiver v2. Verify the HMAC signature and a 300 s timestamp window, store in an inbox keyed by `event_id`, reply `202` at once, and let a worker apply an event only if its `version` is higher than the stored one.
2. **Safety net: reconciliation every 15 minutes.** The Day 3 sync client runs incrementally with `updated_since = last checkpoint − 5 minutes` (ADR-001), upserting by version, then compares its ticket count with the source and alerts on a mismatch.
   - **Cost:** Halden has ~40,000 tickets a month, about 14 changes per 15 minutes, so a run is 1-2 API requests: ~100-200 requests a day against a limit of 30 a minute. Cheap.
   - **Worst case:** a missed webhook leaves one ticket stale for up to 15 minutes.
   - **During the first pilot week, run every 5 minutes** while trust in the webhook feed is being established; drop back to 15 once the reconciliation job stops finding corrections.
3. **Both paths write to the same store with the same version rule**, so it never matters which one arrives first.
4. **Poison events: cap and dead-letter.** After 5 failed attempts in the worker, an event moves to a `dead_letter` table and an alert fires for a human. The queue keeps moving. Reconciliation still corrects the ticket's state from the source, so a dead-lettered event costs at most one interval of staleness, not lost data. (Receiver v2 currently retries a failing event forever and would block every event behind it; this is a known gap to fix before a pilot.)
5. **Measure what reconciliation corrects.** Count the tickets each run changes. A rising count means webhooks are being lost and is the alert to investigate the sender.

## What we require in a client's webhook specification

Before relying on a client's webhooks, we ask for, in writing:

1. **Event ID and version** on every event, for deduplication and ordering.
2. **Signing and a timestamp**: HMAC over timestamp and body, a documented way to rotate the secret, and a replay window.
3. **A documented retry schedule**: how often and for how long they retry, and which responses count as success (we reply `202`).
4. **A replay endpoint**: "resend every event since time T", for recovery after our own outage without a full re-sync.

If a client cannot provide 1 and 2, we treat their webhooks as untrusted "something changed" pings and fetch the real state from their API instead of trusting the event body.

## Consequences

- **Easier:** near-real-time updates without trusting the network; any lost event is corrected within one interval; forged events rejected; retries and duplicates harmless.
- **Harder:** two paths to build and monitor; the receiver's data lags while its inbox drains (~2 min in the slow-handler test); a dead-letter queue someone must own.
- **We never promise "every webhook is processed".** We promise the local copy matches the source within 15 minutes, and we measure it.

## What would make us revisit this

- Reconciliation keeps finding corrections: webhooks are unreliable, so shorten the interval or treat webhooks as pings only.
- Reconciliation finds nothing for a month: lengthen the interval to save API budget.
- The client offers change data capture (Debezium-style) from their database: it replaces both paths with one ordered stream (ADR-007, Day 13).
