# Should this be ML? Five items from Halden's wish list

Day 14.5 · Arun · 2026-12-22

**The test, per item:** (1) Is there a clear label, a right answer we can check? (2) Is there enough data? (3) Is the error rate tolerable, given what an error costs? (4) Does a cheaper rule or process already do the job? A "no" on (1)-(3) or a "yes" on (4) means: not ML, or not yet.

**Today's evidence for question 4:** on our repeat-visit data, the honest model scored at chance (ROC AUC 0.48), and the cheapest policy was a ₹25 follow-up on *every* signed-off ticket (₹23.02 per ticket vs ₹31.75 for doing nothing), with no model at all. A model has to beat the simplest process, not just exist.

| # | Item | Label? | Data? | Error tolerable? | Cheaper rule? | Verdict |
|---|---|---|---|---|---|---|
| — | Warranty-window check (worked example) | Yes | Yes | No errors acceptable | **Yes: date arithmetic** | **Code, never a model.** LLMs for judgment, code for arithmetic. |
| 1 | AI triage of every warranty claim | Partly: coverage decisions must be hand-labelled (Day 22) | Notes, policies, circulars | Yes, **if a human approves** each decision | No: reading messy notes and conflicting policy versions is judgment | **LLM + code, human approves.** Code computes warranty status and dates; the LLM reads notes and policy text and cites the clause; an agent approves. |
| 2 | Auto-approve claims under ₹2,000 | Yes (approved / rejected) | Not yet: no measured accuracy | **No, not yet**: it moves money with no human check | Partly: in-warranty + under ₹2,000 is a rule, but the coverage judgment behind it isn't | **Not yet.** Needs months of live accuracy evidence from item 1 and a Finance-agreed error budget first. |
| 5 | Predict parts demand per distributor | Yes (parts used) | Probably, but our data has no parts-consumption table: check in discovery | Yes: a forecast error means some extra stock or a short delay | **Maybe**: an 8-week average per part may be good enough | **Forecasting, but only if it beats a simple average.** Build the average first as the baseline; it is also the fallback. |
| 16 | Real-time SLA breach alerts | Yes | Yes (timestamps) | Errors would be bugs, not model mistakes | **Yes: open time > SLA → alert** | **Rules / code.** Predicting breaches *before* they happen could be ML later, only if the rule's alerts come too late to act on. |

## My challenge to my own item-5 answer
I chose classic ML for parts demand. The Day 14.5 result says to set a baseline first: a model that can't beat "last 8 weeks' average" adds cost and explanation burden for nothing. So the verdict is "forecasting, conditional on beating the average", and the first discovery question is whether Halden records parts consumed per ticket at all.
