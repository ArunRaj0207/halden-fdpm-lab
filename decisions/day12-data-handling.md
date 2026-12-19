# Pre-pilot data handling: Halden service-ticket triage pilot

**To:** Halden InfoSec · **From:** FDPM, pilot team · **Status:** Draft for review · 2026-12-20 · Day 12
**Pilot:** 3 weeks. Reads service tickets and suggests a warranty-coverage decision and a customer message. Agents act in the CRM; the pilot never writes back to it.

## 1. What leaves Halden's boundary
Redaction and tokenising run **inside Halden's network**, in the extract job, before anything is copied out.

| Data | Leaves? | In what form |
|---|---|---|
| Ticket ID, distributor, status, dates, issue category, SKU, warranty months | Yes | As is (no personal data) |
| `tech_notes` | Yes | **Redacted:** phones, emails and 12-digit IDs replaced by `[PHONE]`, `[EMAIL]`, `[ID]` |
| Customer ID | Yes | Keyed token (HMAC-SHA256); the key stays in the pilot database and is destroyed at the end |
| Pincode | Yes | Needed for the flood-circular warranty rule; no street address |
| Customer name, phone, email, street address | **No** | Not extracted |

## 2. Who sees what
| Where | Sees | Kept for |
|---|---|---|
| Pilot database (hosted Postgres, India region) | Section 1 data, the pilot's outputs, an audit log | Pilot + 30 days |
| LLM provider | Per ticket: redacted notes, SKU, category, warranty status computed in code, retrieved policy text. Never raw notes or contact details | Provider's contracted retention (target: none, at most 30 days); no training on our inputs |
| Evaluation set (60 tickets) | Redacted notes, reviewed by hand for missed PII | Pilot + 30 days |
| Laptops, email, chat | Nothing: no extracts outside the pilot database | n/a |

**Provider:** a paid API under a data processing agreement with no-training and short-retention terms. Free tiers are used only on synthetic data.

## 3. Access
- Named people only: FDPM, one engineer, Halden's pilot owner and three named agents. Individual logins with MFA, no shared accounts. List reviewed weekly; access removed on the last day.
- The app connects as a role that cannot bypass Row-Level Security. Each distributor's users see only their own tickets (tested: 49 isolation tests).
- Finance sees a masked view only: phone as the last 4 digits, email as a keyed token, no notes.
- Every insert, update and delete of a ticket is logged with the user, before and after values, and notes redacted. App users cannot change or delete the log.

## 4. Deletion at pilot end (day 21 + 30)
1. Delete the pilot database project, including its backups. Destroy the token key first: tokens can no longer be linked back to anyone, even from a copy we missed.
2. Request deletion from the LLM provider and keep its confirmation.
3. Delete evaluation sets and logs; the code repository holds synthetic data only.
4. Send Halden a signed deletion certificate listing each store and the date it was cleared.

## 5. Known limits (what we are not claiming)
- **Redaction is not complete.** On our 25 hard test cases it caught 35% of contact details. It misses spaced or dashed numbers, numbers written in words and landlines. It also wrongly hides some serial and invoice numbers. Hence the no-training contract and hand review of the evaluation set; redaction is one layer, not the guarantee.
- **The audit log records changes, not reads.** Who viewed a customer's data needs database-level read logging (pgaudit) or server logs, proposed for production.
- **An administrator can switch the audit trigger off.** The database owner role is kept unused day to day; schema changes are logged at server level.

## 6. DPDP Act, 2023: high-level framing
- **Roles:** Halden is the data fiduciary. The pilot team processes data on Halden's behalf, under a contract, as a data processor.
- **Purpose limitation:** data is used only to test ticket triage, then erased (section 4).
- **Consent or legitimate use:** whether customers' existing consent covers this processing is for **Halden's counsel to decide, not the pilot team**.
- **Processor obligations we accept:** reasonable security safeguards (sections 3 and 5), telling Halden without delay about any breach so Halden can notify, and erasure at the end of the purpose.
- **Transfer abroad:** if the LLM provider processes outside India, counsel to confirm that the destination is allowed.
- **Not legal advice:** the DPDP Rules' commencement dates and details are for counsel to confirm.

## 7. What we need from Halden
1. Approval of the field list in section 1.
2. A named pilot owner and the three agents.
3. Counsel's view on consent and transfer abroad.
4. Sign-off on the LLM provider and its data processing agreement before real data is extracted.
