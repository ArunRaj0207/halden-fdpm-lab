"""Apply week02-data/rbac/sql/NN_*.sql in order to the database at SUPABASE_DB_URL.

    python week02-data/rbac/migrate.py              # apply everything pending
    python week02-data/rbac/migrate.py --to 04      # stop after migration 04
    python week02-data/rbac/migrate.py --reset ...  # DROP SCHEMA halden_rbac CASCADE first

Each step runs in its own transaction and is recorded in halden_rbac.schema_migrations
with a checksum; editing an applied migration is refused. Step 01a is Python: it loads
cln_distributors / cln_customers / cln_service_tickets from week02-data/halden.duckdb.
"""
import argparse
import hashlib
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import connect  # noqa: E402

HERE = Path(__file__).resolve().parent
SQL = HERE / "sql"
DUCKDB = HERE.parent / "halden.duckdb"
LOAD_STEP = "01a_load_halden_duckdb"


def load_from_duckdb(cur):
    src = duckdb.connect(str(DUCKDB), read_only=True)
    cur.execute("SET LOCAL TimeZone = 'UTC'")  # cln timestamps are naive; store as UTC
    loads = {
        "distributors": ("SELECT distributor_id, name, region FROM cln_distributors",
                         "distributor_id, name, region"),
        "customers": ("SELECT customer_id, distributor_id, full_name, phone_raw, email, city, pincode "
                      "FROM cln_customers",
                      "customer_id, distributor_id, full_name, phone, email, city, pincode"),
        "service_tickets": ("SELECT ticket_id, customer_id, distributor_id, technician_id, status, "
                            "opened_at, closed_at, close_reason, tech_notes FROM cln_service_tickets",
                            "ticket_id, customer_id, distributor_id, technician_id, status, "
                            "opened_at, closed_at, close_reason, tech_notes"),
    }
    cur.execute("TRUNCATE halden_rbac.service_tickets, halden_rbac.customers, halden_rbac.distributors")
    for table, (query, cols) in loads.items():
        rows = src.execute(query).fetchall()
        with cur.copy(f"COPY halden_rbac.{table} ({cols}) FROM STDIN") as cp:
            for r in rows:
                cp.write_row(r)
        n = cur.execute(f"SELECT count(*) FROM halden_rbac.{table}").fetchone()[0]
        if n != len(rows):
            raise RuntimeError(f"load {table}: duckdb {len(rows)} rows, postgres {n}")
        print(f"      loaded {table}: {n:,} rows")
    src.close()


def steps():
    out = [(p.stem, p) for p in sorted(SQL.glob("*.sql"))]
    out.append((LOAD_STEP, None))
    return sorted(out, key=lambda s: s[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", help="apply migrations up to and including this number, e.g. 04")
    ap.add_argument("--reset", action="store_true", help="DROP SCHEMA halden_rbac CASCADE first")
    args = ap.parse_args()

    conn = connect()
    with conn.transaction():
        if args.reset:
            conn.execute("DROP SCHEMA IF EXISTS halden_rbac CASCADE")
            print("   reset: dropped schema halden_rbac")
        conn.execute("CREATE SCHEMA IF NOT EXISTS halden_rbac")
        conn.execute("""CREATE TABLE IF NOT EXISTS halden_rbac.schema_migrations (
                            name text PRIMARY KEY, checksum text NOT NULL,
                            applied_at timestamptz NOT NULL DEFAULT now())""")
    applied = dict(conn.execute("SELECT name, checksum FROM halden_rbac.schema_migrations").fetchall())
    conn.commit()  # end the implicit read transaction before per-step transactions

    for name, path in steps():
        if args.to and int(name[:2]) > int(args.to):
            break
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path else "python-step"
        if name in applied:
            if applied[name] != checksum:
                sys.exit(f"REFUSED: {name} was edited after being applied (checksum changed)")
            continue
        try:
            with conn.transaction():
                cur = conn.cursor()
                if path:
                    cur.execute(path.read_text())
                else:
                    load_from_duckdb(cur)
                cur.execute("INSERT INTO halden_rbac.schema_migrations (name, checksum) VALUES (%s, %s)",
                            (name, checksum))
        except Exception as e:
            sys.exit(f"FAILED {name}: {type(e).__name__}: {str(e).splitlines()[0]}")
        print(f"   applied {name}")
    conn.close()


if __name__ == "__main__":
    main()
