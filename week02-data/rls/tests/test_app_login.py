"""Day 14: close the Day 11 open finding. The app must log in as a role that cannot bypass
RLS, so a request that forgets SET LOCAL ROLE (or its tenant) fails closed.

Runs inside the Day 11 suite (rls/tests/conftest.py builds the FIXED state first).
Tests that log in as halden_app need APP_DB_PASSWORD in the environment; without it they
are skipped, not failed.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import applogin as A  # noqa: E402
from rlslib import TENANT_A, TENANT_B, connect  # noqa: E402

needs_password = pytest.mark.skipif(not A.has_password(),
                                    reason="APP_DB_PASSWORD not set: halden_app login not tested")
POOL_KW = {"autocommit": True, "prepare_threshold": None}


@pytest.fixture(scope="module", autouse=True)
def app_role():
    """(Re)create halden_app after the Day 11 FIXED state exists (app_user is recreated by it)."""
    if A.has_password():
        conn = connect(autocommit=True)
        A.ensure_app_role(conn)
        conn.close()
    yield


def make_pool(conninfo):
    from psycopg_pool import ConnectionPool
    p = ConnectionPool(conninfo, min_size=1, max_size=1, open=False, kwargs=POOL_KW)
    p.open(wait=True, timeout=15)
    return p


@pytest.fixture
def app_pool():
    p = make_pool(A.app_conninfo())
    yield p
    p.close()


@pytest.fixture
def admin_pool():
    p = make_pool(os.environ["SUPABASE_DB_URL"])
    yield p
    p.close()


def request(pool, tenant=None, set_role=False):
    """One request. Returns (backend_pid, {distributor: tickets}, current_user inside)."""
    with pool.connection() as c:
        with c.transaction():
            if tenant:
                c.execute("SELECT set_config('app.distributor_id', %s, true)", (tenant,))
            if set_role:
                c.execute("SET LOCAL ROLE app_user")
            pid = c.execute("SELECT pg_backend_pid()").fetchone()[0]
            seen = {r[0]: r[1] for r in c.execute(
                "SELECT distributor_id, count(*) FROM halden_rbac.service_tickets GROUP BY 1")}
            who = c.execute("SELECT current_user").fetchone()[0]
    return pid, seen, who


@needs_password
def test_app_login_role_cannot_bypass_rls(db):
    row = db.execute("SELECT rolcanlogin, rolbypassrls, rolsuper, rolcreaterole "
                     "FROM pg_roles WHERE rolname = %s", (A.APP_ROLE,)).fetchone()
    assert row == (True, False, False, False)
    assert db.execute("SELECT pg_has_role(%s, 'app_user', 'MEMBER')", (A.APP_ROLE,)).fetchone()[0]
    assert db.execute("SELECT count(*) FROM pg_class WHERE relowner = %s::regrole",
                      (A.APP_ROLE,)).fetchone()[0] == 0


@pytest.mark.xfail(strict=True, reason="Day 11 gap, kept as evidence: the admin login has BYPASSRLS, "
                                       "so a request that forgets SET LOCAL ROLE sees every distributor. "
                                       "The app must log in as halden_app.")
def test_admin_login_forgetting_role_stays_in_tenant(admin_pool):
    _, seen, _ = request(admin_pool, TENANT_A, set_role=False)
    assert set(seen) == {TENANT_A}


@needs_password
def test_app_login_forgetting_role_stays_in_tenant(app_pool):
    _, seen, who = request(app_pool, TENANT_A, set_role=False)
    assert who == A.APP_ROLE
    assert set(seen) == {TENANT_A}


@needs_password
def test_app_login_forgetting_role_and_tenant_sees_nothing(app_pool):
    pid_b, seen_b, _ = request(app_pool, TENANT_B, set_role=True)
    pid_x, seen_x, _ = request(app_pool, None, set_role=False)
    assert pid_x == pid_b, "connection was not reused (transaction pooler on 6543? use 5432)"
    assert set(seen_b) == {TENANT_B}
    assert seen_x == {}, f"a request with no role and no tenant saw rows: {seen_x}"


@needs_password
def test_app_login_cannot_become_owner_or_admin(app_pool):
    import psycopg
    with app_pool.connection() as c:
        admin = conn_admin_name()
        for role in ("halden_owner", admin):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with c.transaction():
                    c.execute(f'SET LOCAL ROLE "{role}"')


@needs_password
def test_app_login_cannot_switch_rls_off(app_pool):
    import psycopg
    with app_pool.connection() as c:
        for stmt in ("ALTER TABLE halden_rbac.service_tickets NO FORCE ROW LEVEL SECURITY",
                     "ALTER TABLE halden_rbac.service_tickets DISABLE ROW LEVEL SECURITY",
                     "DROP POLICY tenant_isolation ON halden_rbac.service_tickets"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with c.transaction():
                    c.execute(stmt)


def conn_admin_name():
    c = connect(autocommit=True)
    try:
        return c.execute("SELECT session_user").fetchone()[0]
    finally:
        c.close()
