"""Shared helpers for Day 13 (performance at realistic scale).

DuckDB side: the Day 8 layers (sql/stg -> sql/cln -> sql/er) run unchanged against
data/raw_2m instead of data/raw, into week02-data/halden_2m.duckdb. The 300k slice is
every 7th ticket (ticket number divisible by 7: exactly 300,000 of 2,100,000, spread over
all dates and distributors) plus its events and the customers, registrations, products
and distributors it references. It lives in halden_300k.duckdb and in Postgres schema
halden_perf, so DuckDB and Postgres are timed on the same rows.

Postgres side: SUPABASE_DB_URL from the environment only, via rbac/db.py; never printed.
"""
import os
import statistics
import sys
import time
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
W2 = HERE.parent
REPO = W2.parent
RAW_2M = REPO / "data" / "raw_2m"
DB_2M = W2 / "halden_2m.duckdb"
DB_300K = W2 / "halden_300k.duckdb"
MARTS_DUCK = W2 / "marts"
MARTS_PG = HERE / "pg_marts"
RESULTS = HERE / "results"
MARTS = ["01_close_hours", "02_first_time_fix", "03_repeat_failures",
         "04_tech_leaderboard", "05_episodes", "06_leakage"]
SLICE_TABLES = ["cln_distributors", "cln_products", "cln_customers", "cln_warranty_registrations",
                "cln_service_tickets", "cln_ticket_events"]

sys.path.insert(0, str(W2))
sys.path.insert(0, str(W2 / "rbac"))
import run as day8  # noqa: E402  (parse_mart, assert_rowcount, print_table, LAYERS)


def pg_connect(autocommit=True):
    from db import connect
    return connect(autocommit=autocommit)


def build_duckdb_2m(con):
    """Run every Day 8 layer file with data/raw/ swapped for data/raw_2m/."""
    os.chdir(REPO)
    for layer in day8.LAYERS:
        for f in sorted((W2 / "sql" / layer).glob("*.sql")):
            sql = f.read_text().replace("data/raw/", "data/raw_2m/")
            t0 = time.perf_counter()
            con.execute(sql)
            print(f"   ok  {f.relative_to(W2)}  ({time.perf_counter() - t0:.1f}s)", flush=True)


def build_slice(src_path, dst_path):
    """Copy the 1-in-7 ticket slice and everything it references into a fresh DuckDB file."""
    if dst_path.exists():
        dst_path.unlink()
    con = duckdb.connect(str(dst_path))
    con.execute(f"ATTACH '{src_path}' AS src (READ_ONLY)")
    con.execute("""CREATE TABLE cln_service_tickets AS
                   SELECT * FROM src.cln_service_tickets
                   WHERE CAST(substr(ticket_id, 4) AS INTEGER) % 7 = 0 ORDER BY ticket_id""")
    con.execute("""CREATE TABLE cln_ticket_events AS
                   SELECT e.* FROM src.cln_ticket_events e
                   SEMI JOIN cln_service_tickets t USING (ticket_id) ORDER BY e.event_id""")
    con.execute("""CREATE TABLE cln_warranty_registrations AS
                   SELECT r.* FROM src.cln_warranty_registrations r
                   WHERE registration_id IN (SELECT registration_id FROM cln_service_tickets)""")
    con.execute("""CREATE TABLE cln_customers AS
                   SELECT c.* FROM src.cln_customers c
                   WHERE customer_id IN (SELECT customer_id FROM cln_service_tickets)""")
    con.execute("CREATE TABLE cln_products AS SELECT * FROM src.cln_products")
    con.execute("CREATE TABLE cln_distributors AS SELECT * FROM src.cln_distributors")
    con.execute("DETACH src")
    counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in SLICE_TABLES}
    con.close()
    return counts


def mart_sql(path):
    body, final, d = day8.parse_mart(path)
    return body, final, d


def check_asserts(execute_one, body, d):
    """Day 9 row-count assertions. execute_one(sql) -> scalar."""
    out = []
    for name, before, after, expect in d["asserts"]:
        nb = execute_one(f"{body}\nSELECT count(*) FROM {before}")
        na = execute_one(f"{body}\nSELECT count(*) FROM {after}")
        out.append(day8.assert_rowcount(name, nb, na, expect))
    return out


def time_query(run, runs=3, warmups=1):
    """Median wall-clock seconds of run() over `runs` timed runs after `warmups` untimed ones."""
    for _ in range(warmups):
        run()
    ts = []
    for _ in range(runs):
        t0 = time.perf_counter()
        run()
        ts.append(time.perf_counter() - t0)
    return statistics.median(ts), ts


def norm_rows(rows):
    """Comparable form of a result: floats rounded to 2 dp, Decimal -> float, timestamps -> str."""
    from decimal import Decimal
    out = []
    for r in rows:
        nr = []
        for v in r:
            if isinstance(v, Decimal):
                v = float(v)
            if isinstance(v, float):
                v = round(v, 2)
            nr.append(v)
        out.append(tuple(nr))
    return out


def pg_load_slice(pg, slice_db=None, log=print):
    """Create halden_perf and COPY the 300k slice in from halden_300k.duckdb (CSV streams)."""
    import tempfile
    pg.execute((HERE / "sql" / "pg_01_schema.sql").read_text())
    src = duckdb.connect(str(slice_db or DB_300K), read_only=True)
    with tempfile.TemporaryDirectory() as tmp:
        for t in SLICE_TABLES:
            path = Path(tmp) / f"{t}.csv"
            cols = ", ".join(r[0] for r in pg.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = 'halden_perf' "
                "AND table_name = %s ORDER BY ordinal_position", (t,)).fetchall())
            src.execute(f"COPY (SELECT {cols} FROM {t}) TO '{path}' (HEADER false, DELIMITER ',', NULL '\\N', "
                        "TIMESTAMPFORMAT '%Y-%m-%d %H:%M:%S')")
            t0 = time.perf_counter()
            with pg.cursor() as cur, path.open("rb") as f:
                with cur.copy(f"COPY halden_perf.{t} ({cols}) FROM STDIN (FORMAT csv, NULL '\\N')") as cp:
                    while chunk := f.read(1 << 20):
                        cp.write(chunk)
            n = pg.execute(f"SELECT count(*) FROM halden_perf.{t}").fetchone()[0]
            m = src.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            if n != m:
                raise RuntimeError(f"load {t}: duckdb {m:,} rows, postgres {n:,}")
            log(f"   loaded {t:<28} {n:>10,} rows  ({time.perf_counter() - t0:.1f}s)")
    src.close()
    pg.execute("ANALYZE halden_perf.cln_distributors, halden_perf.cln_products, halden_perf.cln_customers, "
               "halden_perf.cln_warranty_registrations, halden_perf.cln_service_tickets, "
               "halden_perf.cln_ticket_events")


def pg_sizes(pg):
    rows = pg.execute("""
        SELECT c.relname, pg_total_relation_size(c.oid)
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'halden_perf' AND c.relkind = 'r' ORDER BY 2 DESC""").fetchall()
    db = pg.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    return rows, db


def compare_results(r_pg, r_dk, tol=0.1001):
    """Compare a Postgres result with a DuckDB result.
    Returns (verdict, details). Numbers may differ by one rounding unit (<= 0.1): Postgres
    rounds exact decimals, DuckDB rounds binary floats, so .x5 values can go either way."""
    def close(a, b):
        if a == b:
            return True
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(a - b) <= tol
        return False

    def rows_close(x, y):
        return len(x) == len(y) and all(close(a, b) for a, b in zip(x, y))

    if len(r_pg) != len(r_dk):
        return "DIFFERENT", f"row counts {len(r_pg)} vs {len(r_dk)}"
    edge = sum(1 for x, y in zip(r_pg, r_dk) if x != y and rows_close(x, y))
    if all(rows_close(x, y) for x, y in zip(r_pg, r_dk)):
        return ("identical" if edge == 0 else f"same ({edge} rows differ by one rounding unit)"), ""
    key = lambda r: tuple((v is None, str(v)) for v in r)  # noqa: E731
    a, b = sorted(r_pg, key=key), sorted(r_dk, key=key)
    if all(rows_close(x, y) for x, y in zip(a, b)):
        return "same rows, different order", "ORDER BY resolves names differently (see 03 note)"
    bad = [(x, y) for x, y in zip(r_pg, r_dk) if not rows_close(x, y)][:2]
    return "DIFFERENT", f"first mismatches: {bad}"
