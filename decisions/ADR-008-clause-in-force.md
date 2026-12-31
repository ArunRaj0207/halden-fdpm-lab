# ADR-008: How the Copilot knows which clause is in force for a ticket

**Status:** Accepted for the pilot · 2026-12-31 · Day 15

## Context
Halden's corpus contradicts itself on purpose, as real clients' documents do. Policy v3.2 (2023) excludes voltage damage under clause 7.3; v4.0 (effective 1 Apr 2025) covers it if a stabiliser was installed. The Kerala flood circular adds 6 months of cover for 24 pincodes (tickets opened 1 Aug-31 Dec 2024); the Chennai cyclone circular adds 3 months for 18 Chennai pincodes plus 6 Kerala pincodes served from the Chennai depot, so the two overlap in December 2024. The call-centre FAQ and an AMC email thread contradict v4.0 and carry no validity dates. 196 tickets predate v3.2, so no policy is in force for them (`corpus/ANSWER_KEY.md`).

## Options considered
- **A. Index everything and let the LLM sort out precedence.** Simplest to build. But the model sees conflicting texts side by side and may cite the wrong version, the wrong circular or the email; precedence is unauditable and changes with the prompt.
- **B. Filter before retrieval, then apply a fixed order of authority.** Only documents in force on the ticket's date and region are searchable; a written precedence rule decides conflicts. More metadata to maintain, but every decision can be traced to a rule.

## Decision
**Option B.**
1. **The date that decides is the ticket's opened date.** A document is in force if `effective_from <= opened_at < effective_to` (`effective_to` stored as the day after the last valid day, so the last valid day is included).
2. **Region filter:** a circular applies only if the ticket's pincode is in its list.
3. **Order of authority:** circular (for its pincodes and dates) > policy version in force > anything else. Annex B is part of the policy version it belongs to.
4. **Document types that are never a source for coverage:** the call-centre FAQ and email threads. They are excluded from coverage retrieval; they may be shown to agents as background, labelled non-authoritative. Policy v4.0 clause 12.3 supports this: an email does not change cover. Service manuals are a source for fault codes only; the goodwill log is a record of past exceptions, never a precedent for coverage.
5. **When the documents don't settle it, the Copilot doesn't guess:**
   - two circulars both apply and give different answers (the 6 shared pincodes in December 2024) → `needs_human_review`, reason `policy_conflict`, until Halden decides; the Week 6 rule engine will encode the precedence;
   - no policy in force on the ticket date (the pre-2023 tickets) → `needs_human_review`, reason `missing_data`.
6. Warranty status and the date arithmetic behind it are computed in code and passed to the model as facts (the Capstone rule: LLMs for judgment, code for arithmetic).

## Metadata the client must confirm in discovery
- Effective-from and effective-to dates for every policy version, annex and circular, and whether "effective" means ticket opened, product purchased or claim decided.
- The exact pincode list for each circular, as data (not a pasted image), and how pincode is recorded on a ticket.
- Whether a circular extends the warranty end date or adds cover only for listed causes.
- What happens when two circulars overlap: more generous wins, newer wins, or a named owner decides.
- Which documents are authoritative (and who owns each), and that FAQs and emails are not.
- What applied before v3.2, for older tickets.

## Consequences
- **Easier:** decisions are traceable ("v4.0 clause 7.3, in force on 2025-12-20"); the model never sees a superseded clause next to the current one; conflicts surface as review items instead of confident wrong answers.
- **Harder:** every document needs correct dates, region scope and type at ingestion; a wrong date silently hides the right clause, so the parser's metadata gets its own checks. Some tickets (overlapping circulars, pre-2023) always go to review until Halden decides.

## What would make us revisit this
Halden confirms that the purchase date, not the opened date, decides cover; circulars become frequent enough that hand-maintained dates break (move precedence into the Week 6 rule engine); or Halden asks for FAQ answers to be treated as policy.
