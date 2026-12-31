# Labelling guide: `coverage_decision`

**DRAFT for Arun to edit.** Every rule below is a starting point, not Halden policy. Finish editing before round 1, then leave it alone until round 2 is done: if the guide changes in between, the agreement score measures the edit, not you.

**The question for each ticket:** the technician has diagnosed the fault and a claim is being raised. Should Halden pay for this repair?

## The four labels

| Label | Use it when | Status |
|---|---|---|
| `covered` | In warranty, and nothing in the notes excludes it | Yes, Covered |
| `not_covered` | Out of warranty, or the cause is excluded | Not covered |
| `partial` | Halden pays for the part but not the visit, or the visit but not the part (rules P1, P2). Write the split in `reason` | Partial is acceptable |
| `needs_human_review` | The row doesn't hold enough to decide, or its facts conflict. Not for "I'm unsure of the rule": fix the rule instead | Manual review in tricky situations are neseccary. Adding more rules is ok |

## Step 0: consumables (check first, in or out of warranty)

| # | Rule | Label | Status |
|---|---|---|---|
| K1 | The fault is a consumable: a filter, RO membrane or UV lamp. Either the notes name one (including "filter light"), or `issue_category` is `filter_replacement` and the notes give no other part or cause | `not_covered` | True |

Otherwise ignore `issue_category` when it doesn't match the notes: the synthetic data picks the two independently.

## Step 1: dates (already computed, don't redo)

| # | Rule | Status |
|---|---|---|
| D1 | `in_warranty` = `purchase_date` + that product's own `warranty_months`, compared with `opened_at` | True |
| D2 | A ticket opened on the expiry date itself is **in** warranty (the leakage mart counts it as out) | True |
| D3 | `in_warranty` = no → `not_covered`, whatever the cause, unless P1, P2 or P3 applies. Goodwill is a separate approval, not coverage | True |

**Only if out of warranty (first match wins)**

| # | The notes say | Label | Status |
|---|---|---|---|
| P1 | A replacement part was itself faulty ("DOA aaya"). Parts carry their own warranty | `partial`: part covered, visit not | True |
| P2 | An AMC is active | `partial`: visit covered, part not | True |
| P3 | A part was "changed under warranty", but the product is now out of warranty | Apply POL-4.0 clause 5.4: the replaced part is covered for 90 days from fitting or the remaining product warranty, whichever is longer (not consumables). Within that cover → `covered` (part free; visit chargeable once the product warranty has ended); outside it → `not_covered`; fitting date unknown → `needs_human_review` | Confirmed 2026-12-31 (Day 15) |

P2 can't apply this round: no field or note shows an active AMC, only expired ones. Part warranties aren't in the data either, so P1 relies on the note until Annex B exists (Day 15).

## Step 2: cause (only if in warranty; first match wins)

| # | The notes say | Label | Status |
|---|---|---|---|
| C1 | Registration missing | `needs_human_review` | True |
| C2a | Warranty card not found | Ignore it: the invoice and the serial on the product hold the same facts. Keep going down the list | True |
| C2b | Serial sticker missing on the unit, so it can't be matched to a registration | `not_covered` | True |
| C3 | Installed by a non-Halden mechanic ("local mistri") | `not_covered` | True |
| C4 | Physical damage: rats, or the customer opened the unit | `not_covered` | True |
| C5 | Voltage damage, or low voltage found on site **with a fault plausibly caused by voltage** (e.g. PCB or compressor failure) | Follow the policy version in force on the ticket's opened date. v3.2 → `not_covered`. v4.0 clause 7.3 → `covered` if a stabiliser is confirmed; `not_covered` if the notes show none (e.g. "stabilizer lagane bola": the customer was told to fit one); `needs_human_review` if not mentioned. Low voltage next to an unrelated fault doesn't change cover | Confirmed 2026-12-31 (Day 15) |
| C6 | The note says out of warranty, but the dates say in | Ignore the note: the computed dates win. Keep going down the list | True |
| C7 | "AMC expire ho gaya" (the paid service contract ended) | Ignore it: the AMC is separate from the warranty | True |
| C8 | None of the above | `covered` | True |

**Why C5 goes to review:** policy v3.2 excludes voltage damage; v4.0 (from 1 Apr 2025) covers it if a stabiliser is installed. The row doesn't say which policy applies or whether a stabiliser was there. Settled on Day 15 by the policy documents: see C5 above.

**Apply C3, C4 and C5 as written this round:** bad installation or damage excludes the whole claim, and low voltage found on site counts the same as voltage damage. (Rounds 1-2 only; from Day 15, C5 applies only when the fault is plausibly voltage-related.)

## How to label

1. Fill `coverage_decision` and a short `reason` (the rule number is enough) in `labels_round1.csv`.
2. Wait at least a day. Fill `labels_round2.csv` without opening round 1.
3. Run `uv run python discovery/agreement.py`.
