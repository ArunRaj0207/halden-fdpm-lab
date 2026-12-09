# Day 1: Halden data ownership matrix

2026-12-08 · Companion to `day01-context.png`

**System of record (SoR):** the system whose value wins when two systems disagree. Every other copy is a replica that must be corrected from it.

## Ownership matrix

| Entity | System of record | Who can write it | How often it changes | Who else claims it |
| --- | --- | --- | --- | --- |
| Customer | Legacy CRM | Call-centre agents (during calls), online self-registration, distributor DMS (via nightly file) | Created daily; contact details change rarely | **Distributor DMS** and **call centre** both create customers independently |
| Warranty registration | Legacy CRM | Online registration, call-centre agents; dealers via DMS | Created once per purchase; rarely edited after | **Distributor DMS** holds the original invoice; **Finance Excel** re-checks coverage |
| Ticket (status, notes, closure) | Split: CRM until assignment, then DMS for field-work fields (see proposed resolution) | Technicians and distributor staff in the DMS; call-centre agents in the CRM | Several times per ticket (~4.8 events on average) | **Legacy CRM**: agents update status, customers and WhatsApp see the CRM copy |
| Technician | Distributor DMS | Each distributor's admin | Monthly (joiners, leavers, transfers) | **Legacy CRM** assigns jobs to technicians it holds a copy of |

## Conflicts (two systems claim the same data)

1. **Customer creation happens in three places.** The CRM, the DMS and the call centre each create customers with no shared ID and no common phone format. This is the root cause of the 500 duplicate customers in the dataset (`DATA_CARD.md`). Decision needed: who merges duplicates, and at what match threshold (Day 8, ADR-004).
2. **Ticket status has two writers on different clocks.** The DMS (owner) updates in real time locally but reaches Halden only nightly; the CRM is updated live by agents. Result: what a customer hears on the phone or reads on WhatsApp can be up to a day behind the technician's real status, and a CRM update can be overwritten by the next night's file.
3. **Tickets created at the call centre do not start in the DMS.** If the DMS owns ticket status, a ticket opened in the CRM has to reach the DMS before its owner can update it. How, and how fast, is unknown.
4. **"Closed" means different things.** Service counts a ticket closed at technician sign-off; Finance counts it at parts reconciliation in Excel (Day 9 metric contract).
5. **Coverage is re-decided outside the system of record.** Finance re-checks registrations in Excel, and agents read goodwill exceptions from it, so a spreadsheet kept by hand influences warranty decisions.
6. **Technician copies drift.** The CRM assigns jobs from its copy of the technician list; if a distributor's leaver is not synced, jobs go to someone who no longer works there (see Day 10's stale-grant test).

## Proposed resolution for conflicts 2 and 3

Status: **proposal**, to validate with Halden IT and two distributors in Week 5 discovery. Not agreed with the client.

**One rule fixes both: ticket ownership is split by lifecycle stage and by field, not given to one system.**

1. **Ownership moves with the ticket (conflict 3).**
   - The CRM owns a ticket from creation until it is assigned to a distributor.
   - On assignment, the CRM dispatches the ticket to that distributor's DMS, using Halden's `ticket_id` as the shared key, and the DMS acknowledges receipt.
   - No acknowledgement within 4 hours raises an alert, so no ticket can sit unowned between systems.
   - Re-sent dispatches are safe because `ticket_id` is the idempotency key (Day 4).
2. **Each system owns different fields (conflict 2).**

   | Field group | Owner after assignment |
   | --- | --- |
   | Visit, parts, resolution, technician notes | Distributor DMS |
   | Complaint, agent notes, cancellation, customer contact | Legacy CRM |
   | Status | DMS, except CRM-side cancellation |

3. **Older data never overwrites newer data.** Every update carries a `version`; an update is applied only if its version is higher than the stored one, so tonight's file cannot erase an agent's afternoon change (Day 5 pattern).
4. **Show freshness until the sync is fast.** While distributors sync nightly, agents and WhatsApp messages show "status as of <last sync time>", so nobody presents stale data as current.

**What has to be true for this to work:**
- Each DMS can receive a dispatched ticket and store Halden's `ticket_id` (14 different systems: some may only accept a file or an email).
- Distributors agree to send a `version` or `updated_at` with every row.
- Halden accepts that status can be up to a day old until distributors move to an API or webhook.

**Long-term fix:** distributors send ticket updates in near real time (API or webhook), which removes the freshness gap entirely.

## Consequences of these choices

- **Easier:** one answer per entity when systems disagree; the DMS owning tickets and technicians matches where the work actually happens.
- **Harder:** the CRM is a lagging copy for field-work status until distributors sync faster; the AI pipeline must state how fresh its ticket data is. Split ownership also means two systems to integrate and a dispatch step to monitor.

## What would make us revisit this

- If distributors can send ticket updates in near real time (API or webhook instead of nightly SFTP), the CRM could become the ticket SoR.
- If Halden replaces the CRM ticketing module (wish-list item 8), ownership of tickets moves to the new system.

## Questions for Week 5 discovery

1. When a customer's phone differs between the CRM and the DMS, who fixes it today, and how does anyone find out?
2. Walk me through the last time a customer was told one status on the phone and a technician had a different one.
3. How does a ticket opened at the call centre reach the distributor? Show me the last one.
4. Who updates the finance Excel, and how often is it reconciled with the CRM?
5. How does Halden learn that a technician has left a distributor?
