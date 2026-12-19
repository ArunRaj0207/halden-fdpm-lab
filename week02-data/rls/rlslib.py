"""Shared setup for the Day 11 harness and tests. Connection rules come from rbac/db.py:
SUPABASE_DB_URL from the environment only, never printed."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "rbac"))
from db import connect  # noqa: E402,F401

TENANT_A = "DIST03"   # "distributor 3" (North)
TENANT_B = "DIST05"   # "distributor 5" (South)
POLICY = "distributor_id = current_setting('app.distributor_id', true)"


def run_file(conn, name):
    conn.execute((HERE / "sql" / name).read_text())


def reset(conn):
    run_file(conn, "00_reset.sql")


def base(conn):
    reset(conn)
    run_file(conn, "01_base.sql")


def force(conn):
    conn.execute("ALTER TABLE halden_rbac.customers FORCE ROW LEVEL SECURITY")
    conn.execute("ALTER TABLE halden_rbac.service_tickets FORCE ROW LEVEL SECURITY")


def fixed_state(conn):
    """The state the regression tests pin: FORCE RLS, USING + WITH CHECK policies,
    a security_invoker view, per-tenant phone uniqueness."""
    base(conn)
    force(conn)
    conn.execute("SET ROLE halden_owner")
    conn.execute("CREATE VIEW halden_rbac.v_tickets WITH (security_invoker = true) AS "
                 "SELECT ticket_id, distributor_id, status FROM halden_rbac.service_tickets")
    conn.execute("GRANT SELECT ON halden_rbac.v_tickets TO app_user")
    conn.execute("CREATE UNIQUE INDEX customers_tenant_phone_uniq "
                 "ON halden_rbac.customers (distributor_id, phone)")
    conn.execute("RESET ROLE")


def as_tenant(conn, tenant, role="app_user"):
    """Session-level tenant + role (harness only; requests in production use the LOCAL form)."""
    conn.execute("RESET ROLE")
    conn.execute("SELECT set_config('app.distributor_id', %s, false)", (tenant or "",))
    if role:
        conn.execute(f"SET ROLE {role}")


def ground_truth(conn, sql, params=None):
    """Read the real data regardless of RLS and of the connecting role's attributes:
    inside a rolled-back transaction, un-FORCE RLS and read as the owner."""
    import psycopg
    out = None
    try:
        with conn.transaction():
            conn.execute("RESET ROLE")
            conn.execute("ALTER TABLE halden_rbac.customers NO FORCE ROW LEVEL SECURITY")
            conn.execute("ALTER TABLE halden_rbac.service_tickets NO FORCE ROW LEVEL SECURITY")
            conn.execute("SET LOCAL ROLE halden_owner")
            out = conn.execute(sql, params).fetchall()
            raise psycopg.Rollback()
    except psycopg.Rollback:
        pass
    return out
