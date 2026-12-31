"""Writes ANSWER_KEY.md from the same data that built the corpus. Called by build_corpus.py."""
from __future__ import annotations

import pandas as pd

V4 = pd.Timestamp("2025-04-01")
V32 = pd.Timestamp("2023-01-01")


def facts(tickets, regs, products, customers) -> pd.DataFrame:
    t = tickets.merge(regs[["registration_id", "sku", "purchase"]], on="registration_id").merge(products, on="sku")
    t = t.merge(customers[["customer_id", "pincode"]], on="customer_id")
    t["day"] = pd.to_datetime(t.opened_at).dt.normalize()
    t["end"] = [p + pd.DateOffset(months=int(m)) for p, m in zip(t.purchase, t.warranty_months)]
    t["inw"] = t.day <= t.end
    t["policy"] = ["none" if d < V32 else "v3.2" if d < V4 else "v4.0" for d in t.day]
    t["p3"] = t.tech_notes.str.contains("changed under warranty") & ~t.inw
    t["c5"] = t.tech_notes.str.contains("voltage", case=False) & t.inw
    return t


def relief(t, pins, lo, hi, months):
    """Tickets the circular turns from expired to in cover (dates only)."""
    ext = pd.Series([e + pd.DateOffset(months=months) for e in t.end], index=t.index)
    scope = t.pincode.isin(pins) & t.day.between(lo, hi)
    return scope, scope & ~t.inw & (t.day <= ext)


def write_answer_key(path, truth, goodwill, approvers, customers, tickets, regs, products, discovery) -> None:
    t = facts(tickets, regs, products, customers)
    kl, ov, tn = truth["kerala_pincodes"], truth["overlap_pincodes"], truth["chennai_pincodes"]
    kl_scope, kl_flip = relief(t, kl, "2024-08-01", "2024-12-31", 6)
    tn_scope, tn_flip = relief(t, tn + ov, "2024-12-01", "2025-03-31", 3)
    both = kl_scope & tn_scope
    differ = both & (kl_flip != tn_flip)
    pre = t.policy == "none"
    n = lambda mask: f"{int(mask.sum()):,}"

    rows, extra = [], ""
    r1, r2 = discovery / "labels_round1.csv", discovery / "labels_round2.csv"
    if r1.exists() and r2.exists():
        a = pd.read_csv(r1, dtype=str, keep_default_na=False)
        b = pd.read_csv(r2, dtype=str, keep_default_na=False).set_index("ticket_id")
        lab = a[["ticket_id", "in_warranty", "coverage_decision"]].merge(t, on="ticket_id")
        assert ((lab.in_warranty == "yes") == lab.inw).all(), "warranty dates disagree with the label sheet"
        for r in lab[lab.p3 | lab.c5].sort_values(["p3", "ticket_id"], ascending=[False, True]).itertuples():
            last = r.end + pd.Timedelta(days=90)
            if r.p3 and r.day > last:
                new, why = "`not_covered`", (f"Product warranty ended {r.end.date()}. A part fitted on that last day would be covered to {last.date()}, "
                                             f"and the ticket is later. (Only a chain of repeat replacements could change this.)")
            elif r.p3:
                need = (r.day - pd.Timedelta(days=90)).date()
                new, why = "stays `needs_human_review`", (f"Product warranty ended {r.end.date()}, {(r.day - r.end).days} days before the ticket. Clause 5.4 covers the part only if it was fitted "
                                                         f"on or after {need}. The row has no fitting date. If it was: `partial` (part free, visit chargeable).")
            elif "stabilizer lagane" in r.tech_notes:
                new, why = "`not_covered`, if you read the note as \"none installed\"", ("The technician told the customer to fit a stabiliser, which implies there was none, so clause 7.3 excludes voltage damage. "
                                                                                    "The note records low voltage, not damage: if you don't accept the inference, keep `needs_human_review`.")
            else:
                new, why = "stays `needs_human_review`", "Clause 7.3 turns on whether a stabiliser was installed, and the row doesn't say. Clause 9.2: do not guess."
            rows.append(f"| {r.ticket_id} | {'P3' if r.p3 else 'C5'} | {r.day.date()} | {r.sku} | {r.tech_notes} | {r.coverage_decision} / {b.coverage_decision[r.ticket_id]} | {new} | {why} |")
        inw_p3 = lab[lab.tech_notes.str.contains("changed under warranty") & lab.inw].ticket_id.tolist()
        extra = (f"Not affected: {', '.join(inw_p3)} also says \"changed under warranty\" but is in warranty, so C8 applies." if inw_p3 else "")
        months = {r[0]: r for r in truth["annex_rows"]}
        out_w = lab[~lab.inw & lab.tech_notes.str.contains("compressor|motor|pump|PCB")]
        hits = []
        for r in out_w.itertuples():
            row = months[r.sku]
            m = int(row[5]) if "PCB" in r.tech_notes else int(row[4]) if row[3] in r.tech_notes else int(row[6])
            if r.day <= r.purchase + pd.DateOffset(months=m):
                hits.append(r.ticket_id)
        extra += f" Annex B's longer part cover (clause 5.2) changes {len(hits)} of the 30 labels{': ' + ', '.join(hits) if hits else ''}."

    pop = lambda flag: " | ".join(n(t[flag] & (t.policy == p)) for p in ("none", "v3.2", "v4.0"))
    md = f"""# Answer key: Halden corpus

**For checking only. Never index this file or `ground_truth/`.** Written by `build_corpus.py` from the same data that built the documents. All content is synthetic.

## Planted defects

| Document | Defect | Where | Correct result after parsing |
|---|---|---|---|
| POL-3.2 | Two-column page, stored line by line straight across | p. 6, clauses 4.1-4.3 left, 4.4-4.6 right | 4.1 to 4.6 in order, each clause whole |
| POL-4.0 | `HALDEN CONFIDENTIAL \u00b7 Page N of 22` at top and bottom | All 22 pages | 44 lines removed |
| ANX-B | Image only, tilted (1.1 and 0.8 degrees), noisy | Both pages | OCR needed; `get_text()` returns nothing |
| ANX-B | Table split, no column names on p. 2 | Rows 1-22 on p. 1, 23-40 on p. 2 (from HAL-WM-003) | 40 rows, 8 named columns |
| CIR-KL-2024-07 | Pincode list is an image without alt text | Part 4 | 24 pincodes |
| CIR-TN-2025-02 | Conflicts with CIR-KL-2024-07 | Parts 2-4 | See "The two circulars" |
| MAN-AC, MAN-FR, MAN-WM, MAN-WP | Merged System cells; merged Action cells | p. 3 of each | 9 rows each, every cell filled |
| GW-EXC | Free-text reasons; {sum(len(v) for v in approvers.values())} spellings of {len(approvers)} approvers | 120 rows | 120 records, text unchanged |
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

**Gap before 2023: no policy in force -> `needs_human_review`.** {n(pre)} tickets were opened before 1 Jan 2023. No document covers them; v3.2 must not be applied backwards.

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

**CIR-KL-2024-07** (+6 months), 24 pincodes: {', '.join(kl)}

**CIR-TN-2025-02** (+3 months), 18 Chennai pincodes: {', '.join(tn)}

**In both (6)**, served from the Chennai parts depot: {', '.join(ov)}

**Conflict:** those 6 pincodes, tickets opened 1 to 31 December 2024.

| Tickets | Kerala | Chennai |
|---|---|---|
| In the pincodes and dates | {n(kl_scope)} | {n(tn_scope)} |
| Out of warranty, and brought back into cover by the extension (dates only) | {n(kl_flip)} | {n(tn_flip)} |

In both at once: {n(both)}. Tickets where the two circulars give a different answer: {n(differ)}.
{'' if differ.sum() else chr(10) + '**The conflict never changes an outcome in this dataset,** so Week 6 needs made-up test tickets for it.' + chr(10)}
## Day 14.6 labels to revisit (P3 and C5)

All of these were opened after 1 Apr 2025, so POL-4.0 applies. The last two columns are a suggestion from the new clauses; the label is your decision.

| Ticket | Rule | Opened | SKU | Note | Your labels (round 1 / round 2) | Suggested | Why |
|---|---|---|---|---|---|---|---|
{chr(10).join(rows) or '| label files not found | | | | | | | |'}

{extra}

**What each rule becomes, by policy version**

| Rule | Before 2023 | POL-3.2 | POL-4.0 |
|---|---|---|---|
| P3: part changed under warranty, product now out | `needs_human_review` (no policy) | `needs_human_review` (policy is silent) | Clause 5.4. Needs the fitting date; without it, review, unless 90 days after the warranty end has also passed |
| C5: voltage damage, in warranty | `needs_human_review` (no policy) | `not_covered` (7.3) | Stabiliser installed: `covered`. None: `not_covered`. Not stated: `needs_human_review` |

**How many tickets this touches (all 25,000)**

| Rule | Before 2023 | POL-3.2 | POL-4.0 |
|---|---|---|---|
| P3 | {pop('p3')} |
| C5 | {pop('c5')} |

## Goodwill approvers

| Person | Spellings in GW-EXC |
|---|---|
{chr(10).join(f"| {k} | {', '.join(f'`{x}`' for x in v)} |" for k, v in approvers.items())}
"""
    path.write_text(md, encoding="utf-8")
