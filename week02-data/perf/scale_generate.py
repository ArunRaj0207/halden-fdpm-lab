"""Day 13: regenerate the Halden dataset at scale, without touching data/raw.

Re-runs data/generate.py (seed 42) with customers, registrations and tickets all
multiplied by the same factor (default 84: 25,000 -> 2,100,000 tickets), so the
per-customer and per-appliance ratios stay realistic. Distributors (14), products (40)
and technicians (1,100) stay fixed: 2.1M tickets over six years is about 1.3 tickets per
technician per working day. Defect counts are re-derived from the new row counts at the
same rates. Writes the same seven CSVs to data/raw_2m/ (gitignored); data/raw and
DATA_CARD.md stay the answer key for every other day.

Memory: generate.py keeps every ticket and event as Python dicts, about 6 GB per million
tickets. So tickets are generated in chunks (default 10 x 210,000). Each chunk applies the
same defect rates (status drift, closed-before-opened, illegal transitions, phones in
notes, event drift) to its own tickets, then DuckDB renumbers tickets (by opened_at) and
events (by ts) across all chunks, so IDs are chronological as in the original. One random
stream runs through every chunk, so the output is reproducible.

    uv run python week02-data/perf/scale_generate.py               # x84 -> 2.1M tickets
    uv run python week02-data/perf/scale_generate.py --factor 8    # quick trial
"""
import argparse
import importlib.util
import resource
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GEN = REPO / "data" / "generate.py"


def peak_mb():
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / 1e6 if sys.platform == "darwin" else rss / 1e3   # bytes on macOS, KB on Linux


def load_generator(factor, out_dir):
    spec = importlib.util.spec_from_file_location("halden_generate", GEN)
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    g.N_CUSTOMERS *= factor
    g.N_REGISTRATIONS *= factor
    g.N_TICKETS *= factor
    # Derived counts are computed at import time in generate.py: recompute them.
    g.N_DUPLICATES = round(g.N_CUSTOMERS * g.DUPLICATE_ROW_RATE)
    g.N_UNIQUE_PEOPLE = g.N_CUSTOMERS - g.N_DUPLICATES
    g.N_NULL_EMAILS = round(g.N_CUSTOMERS * g.NULL_EMAIL_RATE)
    g.N_NULL_SERIALS = round(g.N_REGISTRATIONS * g.NULL_SERIAL_RATE)
    g.N_TICKET_DRIFT = round(g.N_TICKETS * g.TICKET_STATUS_DRIFT_RATE)
    g.N_CLOSED_BEFORE_OPENED = round(g.N_TICKETS * g.CLOSED_BEFORE_OPENED_RATE)
    g.RAW_DIR = out_dir
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--factor", type=int, default=84)
    ap.add_argument("--chunks", type=int, default=10)
    ap.add_argument("--out", default=str(REPO / "data" / "raw_2m"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    g = load_generator(args.factor, out)
    print(f"factor x{args.factor}: {g.N_CUSTOMERS:,} customers, {g.N_REGISTRATIONS:,} registrations, "
          f"{g.N_TICKETS:,} tickets -> {out}", flush=True)

    t0 = time.perf_counter()
    g.Faker.seed(g.SEED)
    g.random.seed(g.SEED)
    stages = {}

    def stage(name, fn, *a):
        s = time.perf_counter()
        r = fn(*a)
        stages[name] = time.perf_counter() - s
        print(f"   {name:<24} {stages[name]:7.1f}s", flush=True)
        return r

    distributors = stage("distributors", g.make_distributors)
    customers, duplicate_pairs, customer_lookup = stage("customers", g.make_customers, distributors)
    products = stage("products", g.make_products)
    registrations, registration_lookup = stage("registrations", g.make_warranty_registrations,
                                               customer_lookup, products)
    import gc
    import shutil
    import duckdb

    total = g.N_TICKETS
    sizes = [total // args.chunks + (1 if i < total % args.chunks else 0) for i in range(args.chunks)]
    tmp = out / "_chunks"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    s = time.perf_counter()
    for c, n in enumerate(sizes):
        g.N_TICKETS = n
        g.N_TICKET_DRIFT = round(n * g.TICKET_STATUS_DRIFT_RATE)
        g.N_CLOSED_BEFORE_OPENED = round(n * g.CLOSED_BEFORE_OPENED_RATE)
        tk, internal = g.make_service_tickets(registration_lookup, customer_lookup, products, distributors)
        ev = g.make_ticket_events(internal)
        del internal
        tk["ticket_id"] = f"C{c:03d}-" + tk["ticket_id"]
        ev["ticket_id"] = f"C{c:03d}-" + ev["ticket_id"]
        ev["event_id"] = f"C{c:03d}-" + ev["event_id"]
        tk.to_csv(tmp / f"tickets_{c:03d}.csv", index=False, lineterminator="\n", encoding="utf-8")
        ev.to_csv(tmp / f"events_{c:03d}.csv", index=False, lineterminator="\n", encoding="utf-8")
        print(f"   chunk {c + 1:>2}/{len(sizes)}: {n:,} tickets, {len(ev):,} events "
              f"({time.perf_counter() - s:,.0f}s)", flush=True)
        del tk, ev
        gc.collect()
    stages["tickets + events"] = time.perf_counter() - s
    print(f"   peak memory while generating: {peak_mb():,.0f} MB", flush=True)
    g.N_TICKETS = total

    s = time.perf_counter()
    small = {"distributors": distributors, "customers": customers, "products": products,
             "warranty_registrations": registrations, "duplicate_pairs": duplicate_pairs}
    for name, df in small.items():
        df.to_csv(out / f"{name}.csv", index=False, lineterminator="\n", encoding="utf-8")
    del customer_lookup, registration_lookup
    gc.collect()

    # Renumber across chunks: tickets by (opened_at, chunk id), events by (ts, ticket, chunk event id).
    con = duckdb.connect()
    con.execute("SET preserve_insertion_order = false")
    con.execute("SET memory_limit = '2GB'")                      # spills to disk beyond this
    con.execute(f"SET temp_directory = '{tmp / 'duckdb_tmp'}'")
    rd = "read_csv('{}', header = true, all_varchar = true)"
    con.execute(f"""
        CREATE TABLE tmap AS
        SELECT ticket_id AS old_id,
               'TKT' || lpad(CAST(row_number() OVER (ORDER BY opened_at, ticket_id) AS VARCHAR), 7, '0') AS new_id
        FROM {rd.format(tmp / 'tickets_*.csv')}""")
    con.execute(f"""
        COPY (SELECT m.new_id AS ticket_id, t.* EXCLUDE (ticket_id)
              FROM {rd.format(tmp / 'tickets_*.csv')} t JOIN tmap m ON m.old_id = t.ticket_id
              ORDER BY m.new_id)
        TO '{out / 'service_tickets.csv'}' (HEADER, DELIMITER ',')""")
    con.execute(f"""
        COPY (SELECT 'EVT' || lpad(CAST(row_number() OVER (ORDER BY e.ts, m.new_id, e.event_id) AS VARCHAR), 8, '0')
                     AS event_id,
                     m.new_id AS ticket_id, e.from_status, e.to_status, e.actor, e.ts
              FROM {rd.format(tmp / 'events_*.csv')} e JOIN tmap m ON m.old_id = e.ticket_id
              ORDER BY event_id)
        TO '{out / 'ticket_events.csv'}' (HEADER, DELIMITER ',')""")
    con.close()
    shutil.rmtree(tmp)
    stages["renumber + write"] = time.perf_counter() - s
    for name in g.CSV_FILES:
        path = out / f"{name}.csv"
        with path.open("rb") as f:
            rows = sum(1 for _ in f) - 1
        print(f"   {rows:>11,} rows  {path.stat().st_size / 1e6:8.1f} MB  {path.name}", flush=True)

    print(f"done in {time.perf_counter() - t0:,.0f}s, peak memory {peak_mb():,.0f} MB")


if __name__ == "__main__":
    main()
