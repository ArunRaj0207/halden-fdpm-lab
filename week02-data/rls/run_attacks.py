"""Day 11: Row-Level Security attacks on halden_rbac. One attack per run; prints what
happened (SQL, row counts, exact error text) and makes no pass/fail judgement.

    uv run --env-file .env python week02-data/rls/run_attacks.py --attack N   (N = 1..5)
    uv run --env-file .env python week02-data/rls/run_attacks.py --reset

Every attack starts from 00_reset.sql + 01_base.sql. Tenants: DIST03 ("distributor 3")
and DIST05 ("distributor 5"). For attack 5 use the direct/session connection (port 5432);
on the transaction pooler (6543) session-level SET does not persist (curriculum v2 note).
"""
import argparse

import psycopg

from rlslib import POLICY, TENANT_A, TENANT_B, as_tenant, base, connect, force, ground_truth, reset

BAR = "=" * 78


def h(title):
    print(f"\n{BAR}\n{title}\n{BAR}")


def step(label):
    print(f"\n-- {label}")


def q(conn, sql, params=None, show=20):
    """Run one statement, print it, its rows / rowcount, or the exact error. Returns rows or the error."""
    print(f"   SQL: {' '.join(sql.split())}" + (f"   params={params}" if params else ""))
    try:
        with conn.transaction():          # savepoint/transaction: an error doesn't poison the session
            cur = conn.execute(sql, params)
            rows = cur.fetchall() if cur.description else None
            rc = cur.rowcount
    except psycopg.Error as e:
        d = e.diag
        print(f"   ERROR sqlstate={e.sqlstate}")
        print(f"   ERROR message: {d.message_primary}")
        if d.message_detail:
            print(f"   ERROR detail:  {d.message_detail}")
        if d.message_hint:
            print(f"   ERROR hint:    {d.message_hint}")
        return e
    if rows is None:
        print(f"   rows affected: {rc}")
        return rc
    cols = [c.name for c in cur.description]
    print(f"   rows returned: {len(rows)}   columns: {', '.join(cols)}")
    for r in rows[:show]:
        print(f"     {tuple(r)}")
    if len(rows) > show:
        print(f"     ... ({len(rows) - show} more)")
    return rows


def whoami(conn):
    r = conn.execute("""SELECT current_user, session_user, r.rolsuper, r.rolbypassrls,
                               current_setting('server_version'), pg_backend_pid()
                        FROM pg_roles r WHERE r.rolname = current_user""").fetchone()
    print(f"connecting role: {r[0]} (session_user {r[1]})   superuser={r[2]}   bypassrls={r[3]}")
    print(f"server_version: {r[4]}   backend_pid: {r[5]}")


COUNT_BY_DIST = ("SELECT count(*) AS tickets, count(DISTINCT distributor_id) AS distributors, "
                 "string_agg(DISTINCT distributor_id, ',' ORDER BY distributor_id) AS which "
                 "FROM halden_rbac.service_tickets")


# --------------------------------------------------------------------------------------
def attack1(conn):
    h("ATTACK 1: owner bypass (tenant = DIST03 throughout)")
    base(conn)
    truth = ground_truth(conn, "SELECT count(*) FILTER (WHERE distributor_id = %s), count(*) "
                               "FROM halden_rbac.service_tickets", (TENANT_A,))[0]
    print(f"   reference (ground truth): DIST03 tickets = {truth[0]:,}; all tickets = {truth[1]:,}")

    step("BEFORE: RLS ENABLED only (not forced), as owner halden_owner")
    as_tenant(conn, TENANT_A, role="halden_owner")
    q(conn, COUNT_BY_DIST)

    step("AFTER 1: FORCE ROW LEVEL SECURITY, as owner halden_owner")
    conn.execute("RESET ROLE")
    force(conn)
    as_tenant(conn, TENANT_A, role="halden_owner")
    q(conn, COUNT_BY_DIST)

    step("AFTER 2: FORCE on, as app_user")
    as_tenant(conn, TENANT_A, role="app_user")
    q(conn, COUNT_BY_DIST)

    step("ALSO: FORCE on, as the connecting role itself (no SET ROLE)")
    as_tenant(conn, TENANT_A, role=None)
    whoami(conn)
    q(conn, COUNT_BY_DIST)
    conn.execute("RESET ROLE")


# --------------------------------------------------------------------------------------
def attack2(conn):
    h("ATTACK 2: changing tenant (app_user, tenant DIST03, UPDATE a DIST03 ticket to DIST05)")
    base(conn)
    force(conn)
    as_tenant(conn, TENANT_A)
    ticket = conn.execute("SELECT min(ticket_id) FROM halden_rbac.service_tickets").fetchone()[0]
    conn.execute("RESET ROLE")
    print(f"   target ticket (first ticket visible to DIST03): {ticket}")

    variants = [
        ("(a) USING only", f"USING ({POLICY})"),
        ("(b) USING + WITH CHECK (true)", f"USING ({POLICY}) WITH CHECK (true)"),
        ("(c) USING + WITH CHECK (tenant)", f"USING ({POLICY}) WITH CHECK ({POLICY})"),
    ]
    for label, clause in variants:
        h(f"ATTACK 2 {label}")
        with conn.transaction():
            conn.execute("RESET ROLE")
            conn.execute("DROP POLICY tenant_isolation ON halden_rbac.service_tickets")
            conn.execute(f"CREATE POLICY tenant_isolation ON halden_rbac.service_tickets {clause}")
            pol = conn.execute("""SELECT pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid)
                                  FROM pg_policy WHERE polname = 'tenant_isolation'
                                    AND polrelid = 'halden_rbac.service_tickets'::regclass""").fetchone()
            print(f"   policy USING:      {pol[0]}\n   policy WITH CHECK: {pol[1]}")

            step("BEFORE: ticket as stored; visible to DIST03?")
            print(f"   stored distributor_id: {ground_truth(conn, 'SELECT distributor_id FROM halden_rbac.service_tickets WHERE ticket_id = %s', (ticket,))}")
            as_tenant(conn, TENANT_A)
            q(conn, "SELECT ticket_id, distributor_id FROM halden_rbac.service_tickets WHERE ticket_id = %s", (ticket,))

            step("ATTEMPT: as app_user, tenant DIST03")
            q(conn, "UPDATE halden_rbac.service_tickets SET distributor_id = %s WHERE ticket_id = %s",
              (TENANT_B, ticket))

            step("AFTER: ticket as stored; visible to DIST03? visible to DIST05?")
            print(f"   stored distributor_id: {ground_truth(conn, 'SELECT distributor_id FROM halden_rbac.service_tickets WHERE ticket_id = %s', (ticket,))}")
            as_tenant(conn, TENANT_A)
            q(conn, "SELECT ticket_id, distributor_id FROM halden_rbac.service_tickets WHERE ticket_id = %s", (ticket,))
            as_tenant(conn, TENANT_B)
            q(conn, "SELECT ticket_id, distributor_id FROM halden_rbac.service_tickets WHERE ticket_id = %s", (ticket,))
            conn.execute("RESET ROLE")
            raise psycopg.Rollback()      # each variant starts from the same data and policy
        print("   (variant rolled back: data and policy restored)")

    # (d) INSERT instead of UPDATE, under the USING + WITH CHECK (true) policy.
    probe = "TKT_PROBE_D"
    h("ATTACK 2 (d) USING + WITH CHECK (true), INSERT a new ticket for DIST05 as tenant DIST03")
    with conn.transaction():
        conn.execute("RESET ROLE")
        conn.execute("DROP POLICY tenant_isolation ON halden_rbac.service_tickets")
        conn.execute(f"CREATE POLICY tenant_isolation ON halden_rbac.service_tickets "
                     f"USING ({POLICY}) WITH CHECK (true)")
        pol = conn.execute("""SELECT pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid)
                              FROM pg_policy WHERE polname = 'tenant_isolation'
                                AND polrelid = 'halden_rbac.service_tickets'::regclass""").fetchone()
        print(f"   policy USING:      {pol[0]}\n   policy WITH CHECK: {pol[1]}")
        as_tenant(conn, TENANT_A)
        cust = conn.execute("SELECT min(customer_id) FROM halden_rbac.customers").fetchone()[0]
        conn.execute("RESET ROLE")
        print(f"   customer used (first customer visible to DIST03): {cust}")

        step("BEFORE: does the probe ticket exist?")
        print(f"   stored rows for {probe}: {ground_truth(conn, 'SELECT ticket_id, distributor_id FROM halden_rbac.service_tickets WHERE ticket_id = %s', (probe,))}")

        step("ATTEMPT: as app_user, tenant DIST03 (no RETURNING clause)")
        as_tenant(conn, TENANT_A)
        q(conn, "INSERT INTO halden_rbac.service_tickets "
                "(ticket_id, customer_id, distributor_id, status, opened_at) "
                "VALUES (%s, %s, %s, 'new', now())", (probe, cust, TENANT_B))

        step("AFTER: stored distributor_id (as owner); visible to DIST03? visible to DIST05?")
        print(f"   stored rows for {probe}: {ground_truth(conn, 'SELECT ticket_id, distributor_id FROM halden_rbac.service_tickets WHERE ticket_id = %s', (probe,))}")
        as_tenant(conn, TENANT_A)
        q(conn, "SELECT ticket_id, distributor_id FROM halden_rbac.service_tickets WHERE ticket_id = %s", (probe,))
        as_tenant(conn, TENANT_B)
        q(conn, "SELECT ticket_id, distributor_id FROM halden_rbac.service_tickets WHERE ticket_id = %s", (probe,))
        conn.execute("RESET ROLE")
        raise psycopg.Rollback()
    print("   (variant rolled back: data and policy restored)")


# --------------------------------------------------------------------------------------
def attack3(conn):
    h("ATTACK 3: view bypass (FORCE on; app_user, tenant DIST03, counts rows through v_tickets)")
    base(conn)
    force(conn)
    whoami(conn)
    view_sql = "SELECT ticket_id, distributor_id, status FROM halden_rbac.service_tickets"
    cases = [
        ("BEFORE (i): view created by the connecting role, default options", None, ""),
        ("AFTER (i): view created by the connecting role, WITH (security_invoker = true)", None,
         " WITH (security_invoker = true)"),
        ("BEFORE (ii): view created by halden_owner, default options", "halden_owner", ""),
        ("AFTER (ii): view created by halden_owner, WITH (security_invoker = true)", "halden_owner",
         " WITH (security_invoker = true)"),
    ]
    for label, creator, opts in cases:
        step(label)
        conn.execute("RESET ROLE")
        conn.execute("DROP VIEW IF EXISTS halden_rbac.v_tickets")
        if creator:
            conn.execute(f"SET ROLE {creator}")
        conn.execute(f"CREATE VIEW halden_rbac.v_tickets{opts} AS {view_sql}")
        conn.execute("GRANT SELECT ON halden_rbac.v_tickets TO app_user")
        conn.execute("RESET ROLE")
        meta = conn.execute("""SELECT pg_get_userbyid(c.relowner), c.reloptions FROM pg_class c
                               WHERE c.oid = 'halden_rbac.v_tickets'::regclass""").fetchone()
        print(f"   view owner: {meta[0]}   reloptions: {meta[1]}")
        as_tenant(conn, TENANT_A)
        q(conn, COUNT_BY_DIST.replace("halden_rbac.service_tickets", "halden_rbac.v_tickets"))
        conn.execute("RESET ROLE")


# --------------------------------------------------------------------------------------
def attack4(conn):
    h("ATTACK 4: inference (FORCE on; app_user, tenant DIST03)")
    base(conn)
    force(conn)
    as_tenant(conn, TENANT_B)
    phone, other_cust = conn.execute("SELECT phone, customer_id FROM halden_rbac.customers "
                                     "ORDER BY customer_id LIMIT 1").fetchone()
    conn.execute("RESET ROLE")
    print(f"   setup: a phone and customer_id that belong to a DIST05 customer (looked up as tenant DIST05): "
          f"{phone} / {other_cust}")

    step("BEFORE: owner adds a GLOBAL unique index on customers(phone)")
    conn.execute("SET ROLE halden_owner")
    q(conn, "CREATE UNIQUE INDEX customers_phone_uniq ON halden_rbac.customers (phone)")
    conn.execute("RESET ROLE")

    step("PROBE 1 (global index): as DIST03, insert a DIST03 customer using DIST05's phone")
    as_tenant(conn, TENANT_A)
    q(conn, "INSERT INTO halden_rbac.customers (customer_id, distributor_id, full_name, phone) "
            "VALUES ('CUST_PROBE_1', %s, 'Probe One', %s)", (TENANT_A, phone))
    step("PROBE 1 control: same insert with a phone nobody has")
    q(conn, "INSERT INTO halden_rbac.customers (customer_id, distributor_id, full_name, phone) "
            "VALUES ('CUST_PROBE_2', %s, 'Probe Two', '0000000000') RETURNING customer_id", (TENANT_A,))
    conn.execute("RESET ROLE")
    ground_cleanup(conn)     # app_user has no DELETE; probe rows are removed as owner

    step("PROBE 2: as DIST03, insert a customer reusing DIST05's customer_id (primary key is global)")
    as_tenant(conn, TENANT_A)
    q(conn, "INSERT INTO halden_rbac.customers (customer_id, distributor_id, full_name, phone) "
            "VALUES (%s, %s, 'Probe Three', '0000000001')", (other_cust, TENANT_A))
    conn.execute("RESET ROLE")

    step("AFTER: owner replaces the global index with UNIQUE (distributor_id, phone)")
    conn.execute("SET ROLE halden_owner")
    q(conn, "DROP INDEX halden_rbac.customers_phone_uniq")
    q(conn, "CREATE UNIQUE INDEX customers_tenant_phone_uniq ON halden_rbac.customers (distributor_id, phone)")
    conn.execute("RESET ROLE")
    step("PROBE 1 again (per-tenant index): as DIST03, DIST05's phone (inserted row is removed afterwards)")
    as_tenant(conn, TENANT_A)
    q(conn, "INSERT INTO halden_rbac.customers (customer_id, distributor_id, full_name, phone) "
            "VALUES ('CUST_PROBE_1', %s, 'Probe One', %s) RETURNING customer_id", (TENANT_A, phone))
    conn.execute("RESET ROLE")
    ground_cleanup(conn)

    step("SEQUENTIAL IDs: what DIST03 learns from its own ticket_ids")
    as_tenant(conn, TENANT_A)
    q(conn, """WITH mine AS (SELECT substr(ticket_id, 4)::int AS n FROM halden_rbac.service_tickets)
               SELECT count(*) AS my_tickets, min(n) AS min_id, max(n) AS max_id,
                      round((max(n) - min(n))::numeric / nullif(count(*) - 1, 0), 2) AS avg_gap_between_my_ids,
                      max(n) AS implied_platform_tickets_so_far,
                      round(100.0 * count(*) / max(n), 2) AS implied_my_share_pct
               FROM mine""")
    conn.execute("RESET ROLE")


def ground_cleanup(conn):
    """Remove probe rows (app_user has no DELETE). Done as owner with RLS un-forced, in one transaction."""
    with conn.transaction():
        conn.execute("RESET ROLE")
        conn.execute("ALTER TABLE halden_rbac.customers NO FORCE ROW LEVEL SECURITY")
        conn.execute("SET LOCAL ROLE halden_owner")
        n = conn.execute("DELETE FROM halden_rbac.customers WHERE customer_id LIKE 'CUST\\_PROBE\\_%'").rowcount
        conn.execute("RESET ROLE")
        conn.execute("ALTER TABLE halden_rbac.customers FORCE ROW LEVEL SECURITY")
    print(f"   (cleanup: removed {n} probe row(s))")


# --------------------------------------------------------------------------------------
def attack5(conn):
    import os
    from psycopg_pool import ConnectionPool, PoolTimeout

    h("ATTACK 5: connection-pool bleed (psycopg_pool, max_size=1)")
    base(conn)
    force(conn)
    whoami(conn)

    def make_pool():
        pool = ConnectionPool(os.environ["SUPABASE_DB_URL"], min_size=1, max_size=1, open=False,
                              kwargs={"autocommit": True, "prepare_threshold": None})
        try:
            pool.open(wait=True, timeout=15)
        except PoolTimeout:
            raise SystemExit("pool could not connect (details hidden because they can contain the host)")
        return pool

    def state(c, label):
        r = c.execute("SELECT pg_backend_pid(), current_user, "
                      "coalesce(current_setting('app.distributor_id', true), '<null>')").fetchone()
        print(f"   [{label}] backend_pid={r[0]}  current_user={r[1]}  app.distributor_id={r[2]!r}")
        return r[0]

    h("ATTACK 5 BEFORE (bug): plain session-level SET")
    pool = make_pool()
    step("request A (tenant DIST05): SET app.distributor_id, SET ROLE app_user, count, return connection")
    with pool.connection() as c:
        state(c, "A start")
        q(c, "SET app.distributor_id = 'DIST05'")
        q(c, "SET ROLE app_user")
        state(c, "A after SET")
        q(c, COUNT_BY_DIST)
    step("request B (tenant DIST03): BUG, skips its SET; counts tickets by distributor")
    with pool.connection() as c:
        state(c, "B start")
        q(c, "SELECT distributor_id, count(*) FROM halden_rbac.service_tickets GROUP BY 1 ORDER BY 1")
    pool.close()

    h("ATTACK 5 AFTER (fix): set_config(..., true) + SET LOCAL ROLE inside a transaction (fresh pool)")
    pool = make_pool()
    step("request A (tenant DIST05)")
    with pool.connection() as c:
        with c.transaction():
            q(c, "SELECT set_config('app.distributor_id', %s, true)", (TENANT_B,))
            q(c, "SET LOCAL ROLE app_user")
            pa = state(c, "A in tx")
            q(c, COUNT_BY_DIST)
        state(c, "A after commit")
    step("request B (tenant DIST03), done properly")
    with pool.connection() as c:
        state(c, "B start")
        with c.transaction():
            q(c, "SELECT set_config('app.distributor_id', %s, true)", (TENANT_A,))
            q(c, "SET LOCAL ROLE app_user")
            pb = state(c, "B in tx")
            q(c, "SELECT distributor_id, count(*) FROM halden_rbac.service_tickets GROUP BY 1 ORDER BY 1")
    step("request B' (tenant DIST03) that FORGETS set_config (still does SET LOCAL ROLE app_user)")
    with pool.connection() as c:
        state(c, "B' start")
        with c.transaction():
            q(c, "SET LOCAL ROLE app_user")
            pc = state(c, "B' in tx")
            q(c, "SELECT distributor_id, count(*) FROM halden_rbac.service_tickets GROUP BY 1 ORDER BY 1")
    pool.close()
    if len({pa, pb, pc}) > 1:
        print("\n   NOTE: backend_pid differed between requests on a max_size=1 pool: a transaction "
              "pooler sits between you and Postgres (port 6543?). Use the 5432 connection for this attack.")


ATTACKS = {1: attack1, 2: attack2, 3: attack3, 4: attack4, 5: attack5}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--attack", type=int, choices=sorted(ATTACKS))
    g.add_argument("--reset", action="store_true", help="drop policies, views, app_user, halden_owner; disable RLS")
    args = ap.parse_args()
    conn = connect(autocommit=True)
    whoami(conn)
    if args.reset:
        reset(conn)
        print("reset done: policies, views, attack indexes, app_user, halden_owner removed; RLS disabled; "
              "tables owned by the connecting role again")
    else:
        ATTACKS[args.attack](conn)
        print(f"\n(state left in place for inspection; run --reset to roll back)")
    conn.close()


if __name__ == "__main__":
    main()
