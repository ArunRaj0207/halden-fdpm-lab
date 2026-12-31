# AI PRD: Halden Triage Copilot

2026-12-23 · Day 14.6 · Arun · **Status: draft**

Each choice is marked **Decided** (Arun, 23 Dec) or **Proposed** (needs Arun's confirmation). Thresholds are finalised on Day 22.

## 1. Problem

When a technician has diagnosed a fault, a Halden agent decides whether the warranty pays. They check two policy versions, regional circulars, a goodwill spreadsheet and service manuals by hand.

| What we know | Number | How sure |
|---|---|---|
| Time per coverage decision | 2.6 days on average | **Halden's claim.** Our data has no decision time |
| Volume | About 40,000 tickets a month | Halden's claim |
| Repaired tickets that were out of warranty | 2,552 of 14,520 (17.6%) | Measured, synthetic data |
| Most Halden could have lost on those | ₹66.5 lakh | Upper bound: assumes every one was repaired free |
| Past coverage decisions on record | 0 | Measured: no such field exists |

Halden also says distributors decide identical cases differently. We cannot test that until decisions are recorded.

## 2. Users

| User | Needs |
|---|---|
| **Call-centre agent** (main user) | A suggested decision, the reason, and the policy clause, in one place |
| Service Head | Faster decisions without being blamed for AI mistakes |
| Finance Controller | Proof of leakage, and nothing that pays money automatically |

## 3. What it does

For each diagnosed ticket it suggests `covered`, `not_covered`, `partial` or `needs_human_review`, with a short reason and the policy text it relied on.

- **Code** computes warranty dates and enforces the hard rules.
- **The model** reads the technician's notes and policy text, and suggests the decision.
- **The agent** decides, in the existing CRM.

**Autonomy: suggest only. Decided.** An agent approves every decision, including refusals.

**Not in this pilot:** automatic approvals, refusals or payments; writing to the CRM; goodwill decisions; voice notes.

## 4. How we will know it works

**Baseline to beat:** 2.6 days per decision. Before the pilot, Halden must record when each claim is raised and decided, or we cannot show an improvement.

**Test set:** 60 hand-labelled tickets (Day 22), using `discovery/LABELLING_GUIDE.md`.

**Ceiling:** Arun's agreement with himself on 30 tickets, a day apart, is **86.7%** (26 of 30, kappa 0.75; the true rate could be 70-95%). No model can meaningfully beat it. It only just clears the 85% gate (25 of 30 would have missed it), so the guide needs work before Day 22.

### Release gate: all must pass before agents see it

| Check | Threshold | Status |
|---|---|---|
| Correct coverage decisions | At least 85% (51 of 60) | Decided |
| Hard rules broken | 0 | Proposed |
| Suggests `covered` when it should not be | At most 3 of 60 | Proposed |
| Suggests `not_covered` when it should be paid | At most 3 of 60 | Proposed |
| Invented policy quotes shown to an agent | 0 | Proposed |

The two error limits are the same because **wrongly paying and wrongly refusing are equally bad (Decided)**. Report them separately, never only as one accuracy figure.

**60 tickets give a rough answer.** A score of 51 out of 60 could mean true accuracy anywhere from about 74% to 92%. Passing the gate earns a shadow run, not trust.

### Hard rules (in code; the model cannot override them)

1. Out of warranty, with no rule that extends cover: never `covered`.
2. Registration missing: always `needs_human_review`.
3. Estimated repair above ₹10,000: always escalated.

## 5. When it is unsure or fails

| Situation | What the agent sees |
|---|---|
| Low confidence, or facts conflict | "Needs your review", what is missing or conflicting, and no suggested decision |
| No policy clause supports the decision | "Needs your review: no matching clause found" |
| The model is down or returns nonsense | Warranty dates and ticket facts only; the agent decides as today |
| The agent disagrees | Override with a reason code, which becomes a new test case |

## 6. Launch stages (Proposed)

| Stage | What happens | Move on when |
|---|---|---|
| 0. Offline | Scored on the 60 tickets | The release gate passes |
| 1. Shadow, week 1 | Runs on live tickets, agents don't see it, we compare with their decisions | At least 80% match and 0 hard rules broken |
| 2. Suggest, weeks 2-3 | Three named agents see suggestions and approve or override | Steering committee reviews at day 21 |

Shadow comes first because agents who see a suggestion tend to accept it. Week 1 is our one unbiased comparison.

## 7. Kill criteria

Any one of these stops the pilot. **The three triggers are Decided; the exact measures are Proposed.**

| Trigger | Measured as |
|---|---|
| **Live accuracy below 80%** | End of week 2. Agent decisions, plus a 5% sample re-decided by someone who cannot see the suggestion |
| **Any hard rule broken** | A suggestion that breaks a rule reaches an agent. One that the code blocks is logged, not a kill |
| **Agents ignore it** | More than half of suggestions skipped or overridden in week 2 |

Being no faster than today is **not** a kill criterion. It is still a success measure, so a pilot could survive without saving any time. The day 21 review should decide what that means.

**Who stops it:** to be named (Proposed: the Service Head, on the pilot team's weekly report).

## 8. Guardrails: watch weekly

| Metric | Why |
|---|---|
| Wrongly `covered` and wrongly `not_covered`, separately | One can hide behind the other |
| Share sent to `needs_human_review` | A copilot that sends everything to review is safe and useless |
| Approvals made in under 3 seconds | Sign of rubber-stamping |
| Results by distributor | Halden's complaint is inconsistency |
| Personal data in model inputs | Redaction missed 65% of contact details in our hard test cases (Day 12) |

## 9. Cost budget

Not set until Day 24, when we measure tokens per ticket. Two inputs so far: Hindi-English notes use about 30% more tokens than English ones, and the budget must cover retries and the checking model. **Rule (Proposed):** cost per ticket must be below the value of the agent minutes it saves.

## 10. Risks and open questions

| Question | Who answers | By |
|---|---|---|
| **Gate conflict:** this PRD says 85%; the Day 28 acceptance test (AT-2) says 90% overall and 80% on ambiguous tickets. Arun's own agreement is 86.7%, so 90% is above the measured ceiling. Which one holds? | Arun | Day 22 |
| **Review is the weak label:** all 4 self-disagreements were tickets the guide sends to `needs_human_review` (voltage C5, "changed under warranty" P3); round 2 never used it. Both rules stay as review (Decided, 24 Dec). How do we make them harder to miss? Proposed: a "send to review first" check at the top of the guide | Arun | Day 22 |
| **Missing serial:** the guide refuses when the sticker is missing (C2b); the Day 19 tests expect review when the serial is null in the record. Are these two different cases? | Arun | Day 19 |
| Technician notes have no timestamp. Can Halden show when they were written? | Service Head | Before shadow |
| Which AMCs are active, and which parts have their own warranty? | Service Head | Before shadow |
| Which repairs were actually charged? Needed to turn "most possible" leakage into real leakage | Finance | Before the pilot |
| `partial` is untested: neither round has one | Arun | Day 22, add cases |

## Evidence

`discovery/DATA_AUDIT.md` · `discovery/AI_FIT.md` · `discovery/LABELLING_GUIDE.md` · `decisions/day09-metric-contract.md` · `decisions/day12-data-handling.md` · `fluency/SHOULD_THIS_BE_ML.md`
