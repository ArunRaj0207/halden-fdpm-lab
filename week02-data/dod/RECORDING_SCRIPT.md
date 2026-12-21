# Talk track: 3 minutes for Halden's InfoSec head

**Title:** How Distributor A can never see Distributor B's customers, and how we would know if it happened.
About 370 words: under 3 minutes at a steady 140 a minute. Numbers come from `DOD_REPORT.md` (Supabase run, 2026-12-20: 54 isolation tests passed, 0 failed). Show the report on screen; each claim names the test that proves it.

---

**0:00–0:25: The promise (say it plainly)**
"Halden's fourteen distributors share one database. Each one sees only its own customers and tickets. I'm not going to ask you to trust that. I'll show you the tests that try to break it, and what we would see if it ever broke."

**0:25–1:15: How the separation works**
"Every customer and ticket row carries a distributor ID. The database itself, not our application code, filters every query by row-level security. Three things make that hold:
- The policy applies to the table owner too: *test_owner_is_subject_to_rls_when_forced*.
- The application logs in as a role that cannot bypass the policy. If a request forgets to say which distributor it is, it gets nothing, not everything: *test_app_login_forgetting_role_and_tenant_sees_nothing*.
- Pooled connections are reused safely: one distributor's setting never carries over to the next request: *test_pool_reused_connection_does_not_bleed_tenant*."

**1:15–2:00: How we attacked it**
"We attacked our own setup: reading another distributor's customers, moving a ticket into their data, going through a report view, guessing their data from error messages, and reusing a connection. Each attack is now a test: 54 isolation tests pass today, on the hosted database. We run them before every release, and a failure blocks it. One test is kept failing on purpose: it shows that our admin login could bypass the policy, which is why the application never uses it."

**2:00–2:40: How we would know**
"Every change to a ticket is written to an audit log with who made it, and the application cannot edit or delete that log. Finance sees a masked view: phone as the last four digits, email as a code no one can reverse without a key they don't hold.

What the audit log does not cover, today: who *read* a customer's data, and an administrator switching the log off. For production we propose read logging and shipping the logs outside the database."

**2:40–3:00: The ask**
"The full report and every test are in the repository. I'd like you to try to break it: give us one attack we haven't tried, and we'll add it as a test before the pilot."

---

**Before you record**
- If you re-run `run_dod.py`, check the 54 still matches the report.
- Keep the two "not covered" sentences in. An InfoSec head trusts the limits you volunteer more than the guarantees you claim.
