# ADR-004: Entity-resolution policy for Halden customers

2026-12-18 · Status: proposal (thresholds to re-measure on real data in discovery)

## Context

Halden creates customers in three places (CRM, distributor DMS, call centre; see `day01-data-ownership.md`), so the same person often exists twice with a differently written phone and name. Day 8 built entity resolution in `week02-data/sql/er/`: candidate pairs share a normalised phone (last 10 digits), and names are compared with Jaro-Winkler similarity.

**The asymmetry that drives this policy:**
- **A false merge** (two real people become one) shows one customer's warranty history, address and phone to another person. It is a **privacy incident**, and hard to undo once agents have acted on the merged record.
- **A false split** (one person stays as two records) costs a **duplicate WhatsApp message** and a slightly wrong customer count.

So the policy accepts some missed duplicates to avoid false merges.

**Measured on Day 8** (500 known duplicate pairs + 20 hand-made "hard negatives": different family members sharing a phone):

| Rule | Auto-merged | Recall (auto) | Recall (auto + review) | Hard negatives auto-merged |
| --- | --- | --- | --- | --- |
| Raw names, auto ≥ 0.92 | 228 | 45.6% | 57.6% | 9 of 20 |
| Normalised names (lowercase, no dots, single spaces), auto ≥ 0.92 | 349 | 69.8% | 85.8% | 9 of 20 |

- Phone blocking found all 500 true pairs; every miss came from name scoring.
- Normalising was a free win: +24 points of recall, no new false merges.
- What remains is a trade-off. **71 duplicates are missed, nearly all initials** ("Yutika Goel" vs "Y. Goel", 0.42). **9 of 20 different people would be merged**, including brothers "Arjun Reddy" / "Arun Reddy" (0.976) and a father and son both named "Prakash Nair" (1.000). No name threshold separates these: lowering it to rescue initials merges more family members.
- Limitation: the generated data has no shared-phone families, so precision on it is 100% by construction. The hard negatives are a hand-picked stress set (a 45% false-merge rate on hard cases), not a production estimate.

## Decision

1. **Normalise names before scoring** (lowercase, strip dots, collapse spaces), always.
2. **Auto-merge only with two pieces of evidence:** same normalised phone **and** name score ≥ 0.92 **and** at least one more matching field: the same email (both non-empty), or a shared product serial number on their warranty registrations. Family members often share a phone; they rarely share both a phone and an email or a product.
3. **Review queue** for everything else that might be the same person:
   - same phone and name score between 0.80 and 0.92, or ≥ 0.92 without a second match;
   - **initials:** same phone, same surname, and the first-name initial matches the full first name ("Y. Goel" / "Yutika Goel"). These go to review, never auto-merge: brothers and fathers share initials too (K. Ramachandran / K. Ravichandran).
4. **Below 0.80 with no initial match: keep as separate customers.** A false split costs a duplicate message, which is acceptable.
5. **Merges are reversible.** Never delete or overwrite a customer record: each record keeps its own data and points to a `master_id`, with an audit row for every merge and unmerge. Undoing a wrong merge is then one update, not a data recovery.
6. **Who reviews:** the call-centre team lead, within **5 working days**. They talk to customers daily and can confirm by calling. A duplicate costs little while it waits, so a fast SLA is not worth a less informed reviewer.

## Metrics reported weekly

| Metric | How | Target (pilot, to confirm) |
| --- | --- | --- |
| **Precision of auto-merges** | Hand-label 100 random auto-merged pairs from the week | ≥ 99% (at most 1 wrong merge in 100) |
| **Review queue size and age** | Count of open pairs; oldest pair's age | Oldest < 5 working days |
| **Recall on known duplicates** | Share of reviewer-confirmed duplicates that rule 2 had already auto-merged, plus a periodic re-run of the Day 8 answer-key test | Rising over time |

Any confirmed false merge in the sample is reported as a data incident, not just a metric.

## Consequences

- **Easier:** false merges become rare (they need a shared phone, a near-identical name and a shared email or product); every merge can be undone.
- **Harder:** fewer automatic merges and a larger review queue. Expect many of the ~349 pairs that auto-merge today to move to review, since only about half the generated duplicates kept the same email; re-measure before the pilot. The queue needs a named owner and time in their week.
- **Residual risk:** two people with the same name, phone and email (a father and son sharing one family email) would still auto-merge. The audit trail and reversibility cover this case.

## Questions for discovery

1. Do families commonly register with one shared phone number? One shared email?
2. Does the call centre capture email reliably, or is it often blank?
3. When a customer's details differ between systems today, who fixes them, and how?
4. Has a customer ever seen another person's warranty or service history? How was it found?

## What would make us revisit this

- Weekly precision drops below 99%: tighten rule 2 (require both email and serial, or send everything to review).
- The review queue grows faster than the team lead can clear it: measure which rule feeds it and consider auto-merging the safest band (for example, phone + identical normalised name + same email).
- Halden adopts a national customer identifier or verified login: use that as the match key and retire name scoring.
