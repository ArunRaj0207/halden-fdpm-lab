# ADR-005: Access model for Halden (RBAC vs ABAC vs ReBAC)

**Status:** Accepted for the pilot · 2026-12-19 · Day 10

## Context
Halden has 14 distributors (tenants), regional managers, about 1,100 technicians and a finance team. Day 10's `can()` is role-based with scopes (global, region, distributor, self), and two planted bugs (a stale region grant and a stale cached assignment) showed that the dangerous rules are the ones that depend on **relationships that change**. The test rule for this decision: *a technician can see a customer's history only while they hold an open ticket for that customer.*

## Options considered
| Option | The test rule expressed in it | Cost |
|---|---|---|
| **A. RBAC with scopes** (today) | Cannot be expressed by roles alone. Needs custom code, like the `self` scope and the 7-day PII window. | Every new relationship or time rule is another special case inside `can()`. |
| **B. ABAC** (rules over attributes) | `allow if user.role = technician AND exists ticket where assignee = user AND customer = resource AND status ≠ closed` | Expressible with no special case, but policies multiply and are hard to audit ("why can this person see this?"). |
| **C. ReBAC in a dedicated store** (Zanzibar / OpenFGA) | `can_view_history = assignee of an open ticket for this customer`; access disappears when the relationship does | Fewest special cases, and it can list who has access. But relationships live in a **second copy** that must be written alongside Postgres on every reassignment; a failed write recreates the stale-assignment bug. |
| **D. ReBAC rules computed from live tables** | Same rule as C, written in `can()` as a query over current `service_tickets` | No second copy to keep in sync; checks always use the system of record. Listing "who can see X" means a reverse query per rule. |

## Decision
**Option D for the pilot.** Keep roles and scopes for the coarse grants (admin, regional manager, distributor admin, finance), and express relationship rules (assignee, open ticket, PII window) as queries over the live tables inside `can()`. This keeps ReBAC's main benefit, access that follows the relationship and ends with it, without a second store to keep in sync.

## Consequences
- **Easier:** reassignments and ticket closures revoke access immediately (Day 10 bug B cannot recur); one place (`can()`) to test with the truth table; no new service for client InfoSec to review.
- **Harder:** each new relationship rule is SQL in `can()`, so it must come with "after X changes, Y can no longer…" tests; answering "who can see customer X?" needs a reverse query per rule rather than a built-in listing; `can()` cost grows with the rules and needs indexing (Day 13).
- **Process, not model:** region moves use `transfer_region`, promotions use `add_region`; grants should carry review dates against access creep.

## What would make us revisit this
- **Auditors need "who can see X?"** as a routine, listable answer, not a check one user at a time. Dedicated ReBAC stores answer this natively.
- **Cross-company sharing**, e.g. a distributor subcontracting jobs to another firm, so access spans organisations and chains of relationships get longer.

## Mapping to my Zoho experience
The hardest permission case I worked on was a **suite**: each product had its own roles, and the suite had its own rules on top. When an admin wanted to give someone a suite-wide (global) permission but limit them to certain workspaces, the request fell between the rigid RBAC of each product and the suite's rules, so every product needed its own exception. **ReBAC would have made this easier:** user → member of → workspace → part of → suite becomes one chain, permissions inherit along it, and "global except these workspaces" is expressed as relationships (or an explicit exclusion) in one model, instead of an override in each product's role system.
