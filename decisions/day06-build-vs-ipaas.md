# Day 6: Build vs iPaaS for the pilot's P1 → WhatsApp flow

2026-12-16 · Status: proposal (revised after review, see the end)

**The flow:** a ticket changes → if priority is high → look up the customer → build a WhatsApp message (header ≤ 60, body ≤ 1,024 characters) → send through the WhatsApp provider (BSP).

**Options:** n8n self-hosted (built and failure-tested today, `week01-integrations/n8n/`), a custom FastAPI worker (extends Day 5's receiver v2), or Halden's existing middleware (assumed MuleSoft; to confirm in discovery).

## Decision matrix

| | n8n self-hosted | Custom FastAPI worker | Halden's MuleSoft |
| --- | --- | --- | --- |
| **Time to first demo** | Hours for the happy path (built in one day, mostly setup) | 1-2 days: receiver v2 already handles intake | Weeks: Halden's integration team, change request, their release cycle |
| **Time to a *safe* version** | Days: signature check, a durable store of processed event_ids, content checks and alerting must all be written in Code nodes, plus queue mode so a crash mid-run doesn't lose the event | Already safe: receiver v2 verifies signatures, dedupes by event_id, applies by version, replies 202 and keeps the event in an inbox (Day 5: 0 errors over 4,000 events) | Depends on Halden's build; the four checks must be written into their spec |
| **Measured today, unhardened** | Accepted an unsigned forged event; sent one WhatsApp twice for one event; replied 200 before the work, so a failed send was invisible to the sender | The naive v1 had the same class of problems; v2 took a day of fixes, now in tested code | n/a |
| **Observability** | Per-run execution history; metrics and alerts only if built | Whatever we build: logs, counters, /debug/state; alerting to add | Halden's existing platform monitoring |
| **InfoSec review** | New self-hosted tool and runtime; stores API credentials; full review | Our code and dependencies to review; runs where Halden allows | Already approved; data stays on Halden's platform |
| **Who maintains it on day 90** | Halden ops if trained; the free self-hosted edition has no built-in approval of edits, so review depends on team habit | Us, as part of the product | Halden IT, with their on-call |
| **Cost at 1M events/month** (~23/min; only high-priority ones send) | Low licence cost, but a server and queue mode at sustained load. **Licence:** the self-hosted licence targets internal business use; a vendor hosting n8n to run a service for a client may need a commercial licence. Verify before proposing | One small server; cost is our engineering time | Existing licence; capacity priced and shared with Halden's other flows |
| **Hand-over** | Workflow JSON; easy to read and to change without review | Code, tests, runbook | Native to Halden |
| **Reusable for the next client** | Per-client workflow | **Yes, if built as a configurable product feature** | No: lives in one client's middleware |

## Recommendation

1. **Pilot (3 weeks): the FastAPI worker, as a component of the Copilot itself.** It is already safe on the four failure cases measured on Days 5-6, and it is the code the product would keep.
2. **Add configuration, not a workflow tool, for what Halden wants to change often:** which priorities and statuses trigger a message, and the message templates (with the 60/1,024-character limits checked when a template is saved). Halden's team edits these without developers; every change is versioned and reviewable. This is the same idea as Week 6's configurable rule engine.
3. **Roll out to real customers of one distributor first** (one of 14), with the four checks live, instead of a staff-only shadow mode: it tests real delivery and real customer response at limited risk. Expand distributor by distributor.
4. **Track delivery, not just sending.** "Accepted by the BSP" is not "delivered to the customer": record every message attempt and the BSP's delivery receipt, and run a daily check for tickets whose status changed with no delivered message. ADR-003's reconciliation cannot see this; it checks ticket data, not messages.
5. **Day 90: messaging stays in the product,** configured by Halden. Halden IT's MuleSoft is involved only if their policy requires every integration to run through it, which discovery must establish rather than assume. If it does, the product exposes the message events and MuleSoft only transports them; the logic and the four checks stay in the product.
6. **n8n's role: prototyping with Halden's team.** Use it in discovery to agree what the flow should do, as on Day 6, then implement the agreed flow in the product.

## When to revisit mid-pilot

- **InfoSec will not allow our worker inside Halden's environment:** then the flow runs in Halden's MuleSoft, built against our spec and the Day 5-6 failure cases as acceptance tests.
- **Halden needs changes that configuration cannot express** (new data sources, new steps, branching logic) more than once a week: then the configuration is too narrow; extend the product, or reconsider a workflow layer with enforced review.

## Revision note (why this changed)

The first version recommended n8n for the pilot and Halden's MuleSoft by day 90. On review:

- **n8n's speed advantage disappears once it is made safe:** the four checks plus crash safety are code written in a less testable place, so it is no faster than extending receiver v2.
- **Two platforms in 90 days means building twice,** and n8n's error and retry behaviour does not transfer to MuleSoft.
- **Putting messaging in one client's middleware makes it a one-off,** the FDPM failure mode of building what no other customer can use.
- **"Halden wants to change rules weekly" argues for configuration in the product,** which gives editability without a second platform.
- **The first version's comparison was unfair:** it set an unhardened n8n against a hardened receiver v2, and it missed n8n's licence terms, its lack of enforced edit review and the difference between sending and delivery.
