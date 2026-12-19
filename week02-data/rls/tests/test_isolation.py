"""Day 11 isolation regression tests: the FIXED state of all five RLS attacks.
FORCE RLS on customers and service_tickets; tenant policy with USING + WITH CHECK;
v_tickets is security_invoker; phone is unique per tenant; requests set the tenant with
set_config(..., true) inside a transaction. Counts towards the Day 14 isolation suite."""
import os

import psycopg
import pytest

from rlslib import TENANT_A, TENANT_B, ground_truth


def tenant(conn, dist, role="app_user"):
    """LOCAL tenant + role, as a request handler does it (inside the test's transaction)."""
    conn.execute("SELECT set_config('app.distributor_id', %s, true)", (dist,))
    if role:
        conn.execute(f"SET LOCAL ROLE {role}")


def dists(conn, table="halden_rbac.service_tickets"):
    return {r[0]: r[1] for r in conn.execute(f"SELECT distributor_id, count(*) FROM {table} GROUP BY 1")}


def truth_count(conn, table, dist):
    return ground_truth(conn, f"SELECT count(*) FROM {table} WHERE distributor_id = %s", (dist,))[0][0]


# --- configuration ---------------------------------------------------------------------
def test_rls_enabled_and_forced_on_tenant_tables(db):
    rows = db.execute("""SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class
                         WHERE oid IN ('halden_rbac.customers'::regclass,
                                       'halden_rbac.service_tickets'::regclass)""").fetchall()
    assert all(r[1] and r[2] for r in rows), f"RLS must be ENABLED and FORCED: {rows}"


def test_app_user_cannot_bypass_rls(db):
    r = db.execute("SELECT rolsuper, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname = 'app_user'").fetchone()
    assert r == (False, False, False), f"app_user must be NOLOGIN, not superuser, no BYPASSRLS: {r}"


# --- attack 1: owner bypass --------------------------------------------------------------
def test_owner_is_subject_to_rls_when_forced(db):
    expected = truth_count(db, "halden_rbac.service_tickets", TENANT_A)
    tenant(db, TENANT_A, role="halden_owner")
    assert dists(db) == {TENANT_A: expected}


def test_app_user_sees_only_own_tickets(db):
    expected = truth_count(db, "halden_rbac.service_tickets", TENANT_A)
    tenant(db, TENANT_A)
    assert dists(db) == {TENANT_A: expected}


def test_other_tenants_customers_return_zero_rows(db):
    tenant(db, TENANT_A)
    n = db.execute("SELECT count(*) FROM halden_rbac.customers WHERE distributor_id = %s", (TENANT_B,)).fetchone()[0]
    assert n == 0


def test_unset_tenant_sees_nothing(db):
    db.execute("SET LOCAL ROLE app_user")
    assert db.execute("SELECT count(*) FROM halden_rbac.service_tickets").fetchone()[0] == 0
    assert db.execute("SELECT count(*) FROM halden_rbac.customers").fetchone()[0] == 0


# --- attack 2: changing tenant -----------------------------------------------------------
def test_moving_own_ticket_to_other_tenant_is_rejected(db):
    tenant(db, TENANT_A)
    ticket = db.execute("SELECT min(ticket_id) FROM halden_rbac.service_tickets").fetchone()[0]
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
        db.execute("UPDATE halden_rbac.service_tickets SET distributor_id = %s WHERE ticket_id = %s",
                   (TENANT_B, ticket))


def test_inserting_row_for_other_tenant_is_rejected(db):
    tenant(db, TENANT_A)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
        db.execute("INSERT INTO halden_rbac.customers (customer_id, distributor_id, full_name, phone) "
                   "VALUES ('CUST_TEST_X', %s, 'X', '0000000009')", (TENANT_B,))


def test_updating_other_tenants_ticket_touches_nothing(db):
    tenant(db, TENANT_B)
    other = db.execute("SELECT min(ticket_id) FROM halden_rbac.service_tickets").fetchone()[0]
    db.execute("RESET ROLE")
    tenant(db, TENANT_A)
    cur = db.execute("UPDATE halden_rbac.service_tickets SET status = 'closed' WHERE ticket_id = %s", (other,))
    assert cur.rowcount == 0


# --- attack 3: views ----------------------------------------------------------------------
def test_v_tickets_is_security_invoker(db):
    opts = db.execute("SELECT reloptions FROM pg_class WHERE oid = 'halden_rbac.v_tickets'::regclass").fetchone()[0]
    assert opts and "security_invoker=true" in opts, f"reloptions={opts}"


def test_view_returns_only_own_tenant(db):
    expected = truth_count(db, "halden_rbac.service_tickets", TENANT_A)
    tenant(db, TENANT_A)
    assert dists(db, "halden_rbac.v_tickets") == {TENANT_A: expected}


# --- attack 4: inference ------------------------------------------------------------------
def test_no_global_unique_index_on_phone(db):
    defs = [r[0] for r in db.execute("SELECT indexdef FROM pg_indexes WHERE schemaname = 'halden_rbac' "
                                     "AND tablename = 'customers' AND indexdef LIKE 'CREATE UNIQUE%'")]
    assert not any(d.endswith("(phone)") for d in defs), defs
    assert any(d.endswith("(distributor_id, phone)") for d in defs), defs


def test_other_tenants_phone_gives_no_signal(db):
    tenant(db, TENANT_B)
    phone = db.execute("SELECT phone FROM halden_rbac.customers ORDER BY customer_id LIMIT 1").fetchone()[0]
    db.execute("RESET ROLE")
    tenant(db, TENANT_A)
    db.execute("INSERT INTO halden_rbac.customers (customer_id, distributor_id, full_name, phone) "
               "VALUES ('CUST_TEST_P', %s, 'P', %s)", (TENANT_A, phone))   # must not error


def test_same_tenant_duplicate_phone_still_rejected(db):
    tenant(db, TENANT_A)
    phone = db.execute("SELECT phone FROM halden_rbac.customers ORDER BY customer_id LIMIT 1").fetchone()[0]
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute("INSERT INTO halden_rbac.customers (customer_id, distributor_id, full_name, phone) "
                   "VALUES ('CUST_TEST_D', %s, 'D', %s)", (TENANT_A, phone))


# --- attack 5: pool bleed (one reused connection) ------------------------------------------
@pytest.fixture
def pool():
    from psycopg_pool import ConnectionPool
    p = ConnectionPool(os.environ["SUPABASE_DB_URL"], min_size=1, max_size=1, open=False,
                       kwargs={"autocommit": True, "prepare_threshold": None})
    p.open(wait=True, timeout=15)
    yield p
    p.close()


def request(pool, dist, role="app_user"):
    """One request, the FIXED way. Returns (backend_pid, {distributor: count}, current_user after)."""
    with pool.connection() as c:
        with c.transaction():
            if dist:
                c.execute("SELECT set_config('app.distributor_id', %s, true)", (dist,))
            c.execute(f"SET LOCAL ROLE {role}")
            pid = c.execute("SELECT pg_backend_pid()").fetchone()[0]
            seen = {r[0]: r[1] for r in c.execute(
                "SELECT distributor_id, count(*) FROM halden_rbac.service_tickets GROUP BY 1")}
        after = c.execute("SELECT current_user, current_setting('app.distributor_id', true)").fetchone()
    return pid, seen, after


def test_pool_reused_connection_does_not_bleed_tenant(pool):
    pid_b, seen_b, _ = request(pool, TENANT_B)
    pid_a, seen_a, _ = request(pool, TENANT_A)
    assert pid_a == pid_b, "connection was not reused (transaction pooler on 6543? use 5432)"
    assert set(seen_b) == {TENANT_B}
    assert set(seen_a) == {TENANT_A}


def test_pool_request_that_forgets_tenant_sees_nothing(pool):
    pid_b, _, _ = request(pool, TENANT_B)
    pid_x, seen_x, _ = request(pool, None)
    assert pid_x == pid_b, "connection was not reused (transaction pooler on 6543? use 5432)"
    assert seen_x == {}, f"a request without a tenant saw rows: {seen_x}"


def test_pool_returned_connection_carries_no_role_or_tenant(pool):
    _, _, (user_after, tenant_after) = request(pool, TENANT_B)
    with pool.connection() as c:
        login_user = c.execute("SELECT session_user").fetchone()[0]
    assert user_after == login_user, f"role leaked past the request: {user_after}"
    assert tenant_after in (None, ""), f"tenant leaked past the request: {tenant_after!r}"
