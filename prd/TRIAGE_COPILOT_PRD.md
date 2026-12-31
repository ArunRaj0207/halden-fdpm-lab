# AI PRD: Halden Warranty Triage Copilot

Arun · 2026-12-31 · Day 14.6 · status: draft for the pilot (thresholds marked *provisional* are confirmed on Days 22 and 24)

## 1. Problem, in Halden's numbers
- About **40,000 service tickets a month**, 220 call-centre agents, ~1,100 technicians, 14 distributors.
- A coverage decision takes **2.6 days on average**: agents check two policy versions, regional circulars, a goodwill Excel and service manuals by hand.
- Identical cases get **different decisions by distributor**.
- Finance believes warranty leakage is large but cannot prove it. On our synthetic data the upper bound is ₹66.5 lakh (17.6% of serviced tickets out of warranty; Day 9), an upper bound, not a measured loss.
- "Where is my claim?" calls are the call centre's top contact driver.

## 2. Users and the decision moment
- **Primary user:** call-centre / warranty agents who approve coverage decisions. **Secondary:** Service Head (consistency), Finance (leakage), distributors (fewer escalations).
- **Decision moment:** after the technician's diagnosis is recorded, when the claim is raised. At that point the ticket, registration, product, warranty dates and technician notes exist (Day 14.6 audit: notes present on 98.8% of tickets that reach diagnosis).

## 3. What the Copilot does
For each claim it returns the Capstone output contract: `warranty_status` (computed in **code**), `coverage_decision` (covered / not_covered / partial / needs_human_review), a rationale of at most 300 characters, **citations to the exact policy clause**, likely fault code, escalation flag, and a draft WhatsApp message for the customer.

**Autonomy: suggest only.** Every decision is approved or overridden by an agent, with a reason code on override. Nothing in the pilot moves money.

## 4. Baseline the AI must beat
| Metric | Today | Pilot target |
|---|---|---|
| Time to coverage decision | 2.6 days average | **Within 24 hours, maximum** (report the share within 24 h and the slowest cases weekly) |
| Consistency across distributors | Identical cases decided differently | Same case, same decision (measured on golden-set cases replayed per distributor) |

## 5. How we will know it works (eval plan and release gate)
- **No historical labels exist** (Day 14.6 audit: no coverage-decision field). Every label is hand-made: a **60-ticket golden set** on Day 22, stratified (in-warranty, ambiguous policy cases, out-of-warranty, missing data, red-team).
- **Label-noise ceiling:** I agreed with myself on 86.7% of 30 tickets (kappa 0.75). A score above that against my labels is not believable; the gate is set below it.
- **Release gate (provisional, confirmed Day 22):** coverage-decision accuracy **≥ 85%** on the golden set **and zero hard-rule violations**. Ambiguous-policy stratum reported separately (curriculum target ≥ 80%).
- **Known hard cases** (where my own labels disagreed): replaced parts on out-of-warranty products (guide rule P3) and voltage damage with or without a stabiliser (C5). These are always in the golden set.
- **Hard rules enforced in code**, whatever the model says: out of warranty with no applied rule is never `covered`; estimated repair over ₹10,000 always escalates; missing registration always `needs_human_review`.

## 6. Failure UX: when the AI is unsure
The agent sees **"Needs review"**, **no suggested decision**, the **reason** (policy conflict, missing data, low confidence, schema failure) and the **clauses it found**, so they start from evidence, not from a guess they might rubber-stamp. Confidence shows as a band, not a precise number.

## 7. Guardrails
- **Quality guardrail paired with speed:** an **audited error rate**: someone re-checks a weekly random sample (e.g. 5%) of approved decisions. Faster decisions only count if the audited error rate holds.
- The **override rate** is tracked but is not a success metric on its own: it can fall because agents rubber-stamp. Very fast approvals (e.g. under 3 seconds) are flagged.
- No phone numbers, emails or URLs in customer messages; tenant isolation per distributor (Week 2).

## 8. Cost budget
**Up to ₹2 per ticket in LLM cost, provisional**, confirmed or replaced on Day 24 from measured tokens (Hinglish notes ≈ +30% tokens, Day 14.5). At 40,000 tickets a month that caps LLM spend at about ₹80,000 a month before Day 24's numbers.

## 9. Launch stages
1. **Offline:** golden-set evals until the release gate passes (Days 22-28).
2. **Shadow:** the Copilot runs on live claims; agents decide as today; we compare.
3. **Assisted pilot (3 weeks):** agents see suggestions and approve or override.
4. **Expand or stop** at the end, against the criteria below.

## 10. Kill criteria (stop the pilot if any happens)
- Live coverage accuracy **below 80% at the end of week 2** (measured by the weekly audit).
- **Any hard-rule violation that reaches a customer** (e.g. an out-of-warranty claim marked covered and sent).
- Agents **override more than 30%** of suggestions after week 1.
- LLM cost per ticket **over 2× the budget**.

## 11. Data risks found in discovery (Day 14.6 audit)
- Serial number missing on 4.1% of tickets that reach diagnosis.
- 31% of tickets passed through a drifted status label; 23% through an ambiguous one (`Resolved?`, `closed-pending-part`).
- Technician notes have no timestamp; notes are assumed final at the decision moment.
- The synthetic data has no missing registrations; real exports will. Ask for the true rate.

## 12. Open questions for discovery
- Do Halden's real decisions get recorded anywhere (email, Excel) that could become labels?
- Which policy version applies to tickets opened before 1 Apr 2025 but decided after?
- Who owns the weekly audit sample, and at what SLA?
