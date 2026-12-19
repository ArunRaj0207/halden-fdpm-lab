# ADR-006: Tenant isolation model for Halden's distributors

**Status:** Accepted for the pilot · 2026-12-19 · Day 11

## Context
Halden's 14 distributors are tenants of one Postgres database, separated by Row-Level Security (RLS) on `distributor_id`. Day 11's five attacks showed RLS holds when it is set up correctly (FORCE, a non-owner app role, `WITH CHECK`, `security_invoker` views, transaction-local tenant settings) and fails silently when it is not. One distributor, **Kerala Cool Air**, now demands its data be "physically separate".

## Options considered
| | **Pool:** shared tables + RLS | **Bridge:** schema per tenant | **Silo:** database per tenant |
|---|---|---|---|
| Isolation strength | Depends on every policy and the app's login being right | A missing filter can't cross schemas; same server and admin logins | Strongest: separate server, logins, backups |
| Cost at 14 tenants | Lowest | Low | ~14 databases, manageable |
| Cost at 400 tenants | Still one database | 400 schemas; migrations slow | 400 databases; high cost and ops load |
| Migration effort per change | Once | 14× | Deploy to 14 databases |
| Cross-tenant analytics for HQ | One query | Joins across schemas | Needs a pipeline into a central store |
| Blast radius of a bad deploy | All tenants | All tenants (same server) | One tenant |

## Decision
1. **Pool (shared tables + RLS) is the default for all distributors.**
2. **For Kerala Cool Air: evidence first, a paid silo only if the concern remains.** "Physically separate" is a proposed solution, not a need. Discovery tests three likely concerns, each with a question about a real past event:
   - *Competitors seeing their customers:* "Which distributor are you worried about, and what would they do with the data?" Answer with evidence: the isolation test suite (Day 14), the attack log (Day 11), and an audit trail showing who read their data (Day 12).
   - *A contract or legal requirement:* "Can we see the clause?" If it names physical separation, evidence is not enough: go to the silo.
   - *A past incident:* "Walk me through what happened." Show which Day 11 attack covers that failure.
3. **If the silo is still required**, Halden offers it as a **paid option**, priced to cover the costs below, and Kerala Cool Air becomes the one silo in a hybrid (pool for 13, silo for 1).

## Consequences
- **Easier:** one schema and one migration path for 13 tenants; HQ reporting stays one query; the per-tenant tests from Day 11 apply to everyone.
- **Harder (pool):** isolation rests on configuration being right everywhere, so the Day 14 isolation suite becomes a release gate. Open finding from Day 11: the app must log in as a role without BYPASSRLS, not `postgres`.
- **Harder (if the hybrid happens), the release process must plan for:**
  - every change deployed twice (pool and silo), in a fixed order, silo second;
  - the silo falling behind on versions; a rule that it may lag by at most one release, with a check in the deploy script;
  - HQ reports needing a pipeline that copies the silo's data into the central warehouse, so Kerala Cool Air's "separation" ends at HQ analytics, and they must agree to that in writing;
  - separate backups, monitoring and restore drills for the silo.
- **Not fixed by any model here:** sequential ticket and customer IDs leak platform volume (Day 11 attack 4). Recorded as an accepted leak; random IDs would fix it at a migration cost.

## What would make us revisit this
- A second distributor demands a silo: two exceptions start to look like a tier, so design a proper "dedicated" edition.
- A regulation or contract requires data residency or physical separation for all tenants.
- Tenant count heads towards hundreds: re-check pool performance (Day 13) rather than adding schemas or databases.
