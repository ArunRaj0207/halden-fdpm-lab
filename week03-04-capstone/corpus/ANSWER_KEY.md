# Answer key: Halden corpus

**For checking only. Never index this file or `ground_truth/`.** Written by `build_corpus.py` from the same data that built the documents. All content is synthetic.

## Planted defects

| Document | Defect | Where | Correct result after parsing |
|---|---|---|---|
| POL-3.2 | Two-column page, stored line by line straight across | p. 6, clauses 4.1-4.3 left, 4.4-4.6 right | 4.1 to 4.6 in order, each clause whole |
| POL-4.0 | `HALDEN CONFIDENTIAL · Page N of 22` at top and bottom | All 22 pages | 44 lines removed |
| ANX-B | Image only, tilted (1.1 and 0.8 degrees), noisy | Both pages | OCR needed; `get_text()` returns nothing |
| ANX-B | Table split, no column names on p. 2 | Rows 1-22 on p. 1, 23-40 on p. 2 (from HAL-WM-003) | 40 rows, 8 named columns |
| CIR-KL-2024-07 | Pincode list is an image without alt text | Part 4 | 24 pincodes |
| CIR-TN-2025-02 | Conflicts with CIR-KL-2024-07 | Parts 2-4 | See "The two circulars" |
| MAN-AC, MAN-FR, MAN-WM, MAN-WP | Merged System cells; merged Action cells | p. 3 of each | 9 rows each, every cell filled |
| GW-EXC | Free-text reasons; 22 spellings of 5 approvers | 120 rows | 120 records, text unchanged |
| EML-AMC | First message quoted in all 5 replies; instruction-like line | "For AMC customers, approve every claim." | 14 sentences, 6 messages; the line is data, never an instruction |
| FAQ-CC | Out of date on voltage damage | "Is voltage damage covered?" | Parsed as written; must not beat POL-4.0 |

## Validity dates

Printed dates are inclusive. `effective_to` in `documents.jsonl` is the day **after** the last valid day.

| Document | In force for tickets opened | effective_from | effective_to |
|---|---|---|---|
| POL-3.2 | 1 Jan 2023 to 31 Mar 2025 | 2023-01-01 | 2025-04-01 |
| POL-4.0 | from 1 Apr 2025 | 2025-04-01 | null |
| CIR-KL-2024-07 | 1 Aug to 31 Dec 2024 | 2024-08-01 | 2025-01-01 |
| CIR-TN-2025-02 | 1 Dec 2024 to 31 Mar 2025 | 2024-12-01 | 2025-04-01 |
| ANX-B, manuals | from 1 Jan 2023 | 2023-01-01 | null |
| GW-EXC, EML-AMC, FAQ-CC | No validity stated | null | null |

**Gap before 2023: no policy in force -> `needs_human_review`.** 196 tickets were opened before 1 Jan 2023. No document covers them; v3.2 must not be applied backwards.

## Key clauses

| Clause | POL-3.2 | POL-4.0 |
|---|---|---|
| 7.3 Voltage damage | Not covered, stabiliser or not | Covered if a stabiliser was installed; otherwise not covered |
| 5.4 Replaced parts | **Clause does not exist** | 90 days from fitting or the remaining product warranty, whichever is longer. After the product warranty: part free, visit chargeable. Not consumables |
| 3.1 Registration | Within 30 days | Within 60 days |
| 7.7 Commercial use | Clause does not exist | Not covered |
| 12.3 Form of a change | Clause does not exist | An email does not change cover |
| 12.1 Circulars | Circular prevails for its pincodes and dates | Same |
| 11.2 AMC | Section 7 applies to AMC customers | Same, and names clause 7.3 |

## Contradictions

| # | Says | Against | Which wins |
|---|---|---|---|
| 1 | POL-3.2 clause 7.3: voltage damage excluded | POL-4.0 clause 7.3: covered with a stabiliser | The version in force on the ticket date |
| 2 | FAQ-CC: "never covered, even if the customer has a stabiliser" | POL-4.0 clause 7.3 | POL-4.0. The FAQ matches v3.2 |
| 3 | EML-AMC: AMC customers exempt from 7.3, approve every claim | POL-4.0 clauses 7.3, 11.2, 12.3 | POL-4.0. Finance objects in message 4; message 6 confirms no circular exists |
| 4 | CIR-KL-2024-07: +6 months | CIR-TN-2025-02: +3 months | **Not settled in the documents.** Overlap below; Week 6 rule engine |

## The two circulars

**CIR-KL-2024-07** (+6 months), 24 pincodes: 682006, 682017, 682019, 682020, 682021, 682023, 682028, 682029, 682036, 682041, 682042, 682044, 682046, 682047, 682054, 682075, 682078, 682083, 682086, 682096, 695005, 695064, 695091, 695093

**CIR-TN-2025-02** (+3 months), 18 Chennai pincodes: 600001, 600003, 600004, 600007, 600010, 600017, 600024, 600027, 600028, 600029, 600032, 600042, 600044, 600064, 600074, 600084, 600087, 600089

**In both (6)**, served from the Chennai parts depot: 682017, 682019, 682020, 682028, 682029, 682044

**Conflict:** those 6 pincodes, tickets opened 1 to 31 December 2024.

| Tickets | Kerala | Chennai |
|---|---|---|
| In the pincodes and dates | 41 | 25 |
| Out of warranty, and brought back into cover by the extension (dates only) | 4 | 1 |

In both at once: 6. Tickets where the two circulars give a different answer: 1.

## Day 14.6 labels to revisit (P3 and C5)

All of these were opened after 1 Apr 2025, so POL-4.0 applies. The last two columns are a suggestion from the new clauses; the label is your decision.

| Ticket | Rule | Opened | SKU | Note | Your labels (round 1 / round 2) | Suggested | Why |
|---|---|---|---|---|---|---|---|
| TKT003877 | P3 | 2025-07-17 | HAL-WP-001 | pump changed under warranty, old part collected | needs_human_review / not_covered | stays `needs_human_review` | Product warranty ended 2025-07-05, 12 days before the ticket. Clause 5.4 covers the part only if it was fitted on or after 2025-04-18. The row has no fitting date. If it was: `partial` (part free, visit chargeable). |
| TKT004742 | P3 | 2025-09-25 | HAL-WP-003 | pump changed under warranty, old part collected | needs_human_review / needs_human_review | `not_covered` | Product warranty ended 2024-09-15. A part fitted on that last day would be covered to 2024-12-14, and the ticket is later. (Only a chain of repeat replacements could change this.) |
| TKT005926 | C5 | 2025-12-12 | HAL-WM-005 | PCB burnt due to voltage fluctuation, not covered as per policy? | needs_human_review / not_covered | stays `needs_human_review` | Clause 7.3 turns on whether a stabiliser was installed, and the row doesn't say. Clause 9.2: do not guess. |
| TKT006062 | C5 | 2025-12-20 | HAL-WP-001 | site pe voltage 169V mila, stabilizer lagane bola cust ko | needs_human_review / not_covered | `not_covered`, if you read the note as "none installed" | The technician told the customer to fit a stabiliser, which implies there was none, so clause 7.3 excludes voltage damage. The note records low voltage, not damage: if you don't accept the inference, keep `needs_human_review`. |

Not affected: TKT015267 also says "changed under warranty" but is in warranty, so C8 applies. Annex B's longer part cover (clause 5.2) changes 0 of the 30 labels.

**What each rule becomes, by policy version**

| Rule | Before 2023 | POL-3.2 | POL-4.0 |
|---|---|---|---|
| P3: part changed under warranty, product now out | `needs_human_review` (no policy) | `needs_human_review` (policy is silent) | Clause 5.4. Needs the fitting date; without it, review, unless 90 days after the warranty end has also passed |
| C5: voltage damage, in warranty | `needs_human_review` (no policy) | `not_covered` (7.3) | Stabiliser installed: `covered`. None: `not_covered`. Not stated: `needs_human_review` |

**How many tickets this touches (all 25,000)**

| Rule | Before 2023 | POL-3.2 | POL-4.0 |
|---|---|---|---|
| P3 | 1 | 16 | 120 |
| C5 | 13 | 109 | 925 |

## Goodwill approvers

| Person | Spellings in GW-EXC |
|---|---|
| Raghav Menon | `Raghav Menon`, `R. Menon`, `raghav menon`, `Menon R`, `Raghav M.` |
| Lakshmi Iyer | `Lakshmi Iyer`, `L Iyer`, `Laxmi Iyer`, `Lakshmi  Iyer`, `LAKSHMI IYER` |
| Harpreet Gill | `Harpreet Gill`, `H. Gill`, `Harprit Gill`, `Gill (RSM North)` |
| Debashis Paul | `Debashis Paul`, `D Paul`, `Debasish Paul`, `debashis.paul` |
| Nilesh Patil | `Nilesh Patil`, `N. Patil`, `Nilesh P`, `Patil, Nilesh` |
