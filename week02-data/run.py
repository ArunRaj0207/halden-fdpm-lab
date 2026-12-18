"""Day 8: build the Halden warehouse layers in DuckDB.

    python week02-data/run.py            # build: sql/stg -> sql/cln -> sql/er
    python week02-data/run.py --report   # reconciliation report only (no rebuild)

Every SQL file is one CREATE OR REPLACE TABLE ... AS, run in filename order inside
each layer. Paths in the SQL are relative to the repo root, so we chdir there.
"""
import argparse
import csv
import sys
import time
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
DB = HERE / "halden.duckdb"
LAYERS = ["stg", "cln", "er"]
RAW_TABLES = ["distributors", "customers", "products", "warranty_registrations",
              "service_tickets", "ticket_events", "duplicate_pairs"]

# Expected values measured in data/DATA_CARD.md
EXPECT = {
    "rows": {"distributors": 14, "customers": 10_000, "products": 40,
             "warranty_registrations": 12_000, "service_tickets": 25_000,
             "ticket_events": 119_017, "duplicate_pairs": 500},
    "date_formats": {"DD/MM/YYYY": 4_011, "YYYY-MM-DD": 3_926, "DD-Mon-YY": 4_063},
    "closed_before_opened": 500,
    "true_pairs": 500,
}


def build(con):
    for layer in LAYERS:
        for f in sorted((HERE / "sql" / layer).glob("*.sql")):
            t0 = time.perf_counter()
            try:
                con.execute(f.read_text())
            except Exception as e:
                sys.exit(f"FAILED {f.relative_to(HERE)}: {e}")
            print(f"  ok  {f.relative_to(HERE)}  ({time.perf_counter() - t0:.2f}s)")


def q(con, sql):
    return con.execute(sql).fetchall()


def one(con, sql):
    return con.execute(sql).fetchone()[0]


def check(measured, expected):
    return "OK" if measured == expected else f"MISMATCH (expected {expected:,})"


def raw_rows(name):
    with open(REPO / "data" / "raw" / f"{name}.csv", newline="", encoding="utf-8") as fh:
        return sum(1 for _ in csv.reader(fh)) - 1


def pct(n, d):
    return f"{100 * n / d:6.2f}%" if d else "    n/a"


def report(con):
    line = "=" * 78
    print(line + "\nHALDEN WAREHOUSE RECONCILIATION REPORT\n" + line)

    # 1. Rows in vs out
    print("\n1. ROWS IN vs OUT PER LAYER")
    print(f"   {'table':<24}{'raw csv':>9}{'stg':>9}{'cln':>9}   check")
    cln_name = {"customers": "cln_customers"}
    for t in RAW_TABLES:
        raw = raw_rows(t)
        stg = one(con, f"SELECT count(*) FROM stg_{t}")
        cname = cln_name.get(t, f"cln_{t}")
        has_cln = one(con, f"SELECT count(*) FROM duckdb_tables() WHERE table_name = '{cname}'")
        cln = one(con, f"SELECT count(*) FROM {cname}") if has_cln else None
        ok = raw == stg == (cln if cln is not None else stg)
        cln_s = f"{cln:>9,}" if cln is not None else f"{'-':>9}"
        print(f"   {t:<24}{raw:>9,}{stg:>9,}{cln_s}   "
              f"{'OK' if ok else 'ROW COUNT CHANGED'}; {check(raw, EXPECT['rows'][t])} vs card")
    base = one(con, "SELECT count(*) FROM cln_customers_base")
    uniq = one(con, "SELECT count(DISTINCT customer_id) FROM cln_customers")
    print(f"   cln_customers_base: {base:,} rows; cln_customers distinct customer_id: {uniq:,} "
          f"({'OK' if uniq == base == EXPECT['rows']['customers'] else 'FAN-OUT/LOSS'})")

    # 2. Dates
    print("\n2. purchase_date PARSING (cln_warranty_registrations)")
    for fmt, n, bad in q(con, """
        SELECT purchase_date_format, count(*), count(*) FILTER (WHERE purchase_date IS NULL)
        FROM cln_warranty_registrations GROUP BY 1 ORDER BY 1"""):
        exp = EXPECT["date_formats"].get(fmt)
        print(f"   {fmt:<14}{n:>7,} rows, unparseable {bad:>4}   "
              f"{check(n, exp) if exp else 'UNRECOGNISED FORMAT'}")
    unp = one(con, "SELECT count(*) FROM cln_warranty_registrations WHERE purchase_date IS NULL")
    lo, hi = q(con, "SELECT min(purchase_date), max(purchase_date) FROM cln_warranty_registrations")[0]
    amb = one(con, """SELECT count(*) FROM cln_warranty_registrations
                      WHERE purchase_date_format = 'DD/MM/YYYY'
                        AND day(purchase_date) <= 12 AND day(purchase_date) <> month(purchase_date)""")
    print(f"   total unparseable: {unp}   parsed range: {lo} .. {hi}")
    print(f"   ambiguous DD/MM rows parsed day-first: {amb:,} (card: 1,412)")

    # 3. Statuses
    print("\n3. UNMAPPED STATUSES")
    rows = q(con, """
        SELECT 'service_tickets.status', status_raw, count(*) FROM cln_service_tickets
          WHERE status_raw IS NOT NULL AND status IS NULL GROUP BY 1,2
        UNION ALL
        SELECT 'ticket_events.from_status', from_status_raw, count(*) FROM cln_ticket_events
          WHERE from_status_raw IS NOT NULL AND from_status IS NULL GROUP BY 1,2
        UNION ALL
        SELECT 'ticket_events.to_status', to_status_raw, count(*) FROM cln_ticket_events
          WHERE to_status_raw IS NOT NULL AND to_status IS NULL GROUP BY 1,2""")
    if not rows:
        print("   none: every non-empty label mapped")
    for col, lbl, n in rows:
        print(f"   {col:<28}{lbl!r:<24}{n:>7,}")
    drift_t = one(con, "SELECT count(*) FROM cln_service_tickets WHERE status_raw <> status")
    drift_e = one(con, """SELECT count(*) FILTER (WHERE from_status_raw <> from_status)
                               + count(*) FILTER (WHERE to_status_raw <> to_status)
                          FROM cln_ticket_events""")
    creation = one(con, "SELECT count(*) FROM cln_ticket_events WHERE from_status_raw IS NULL")
    print(f"   drifted labels remapped: tickets {drift_t:,} (card 2,500), "
          f"event values {drift_e:,} (card 10,652)")
    print(f"   empty from_status (creation events, left NULL): {creation:,}")

    # 4. closed_at flag
    print("\n4. closed_at BEFORE opened_at (kept, flagged)")
    fl = one(con, "SELECT count(*) FROM cln_service_tickets WHERE closed_before_opened")
    print(f"   flagged rows: {fl:,}   {check(fl, EXPECT['closed_before_opened'])}")

    # 5. Entity resolution
    print("\n5. ENTITY RESOLUTION (customers; block on phone_key, normalised-name jaro_winkler)")
    cand = one(con, "SELECT count(*) FROM er_candidate_pairs")
    print(f"   candidate pairs (shared phone_key): {cand:,}")
    dec = dict(q(con, "SELECT decision, count(*) FROM cln_customer_merge GROUP BY 1"))
    for d in ["auto_merge", "review", "ignore"]:
        print(f"   {d:<12}{dec.get(d, 0):>6,}")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE _eval AS
        SELECT t.original_customer_id, t.duplicate_customer_id, t.variant_type,
               m.decision, m.score
        FROM stg_duplicate_pairs t
        LEFT JOIN cln_customer_merge m
          ON least(m.customer_id, m.master_id)    = least(t.original_customer_id, t.duplicate_customer_id)
         AND greatest(m.customer_id, m.master_id) = greatest(t.original_customer_id, t.duplicate_customer_id)""")
    truth = one(con, "SELECT count(*) FROM _eval")
    not_cand = one(con, "SELECT count(*) FROM _eval WHERE decision IS NULL")
    tp_auto = one(con, "SELECT count(*) FROM _eval WHERE decision = 'auto_merge'")
    tp_ar = one(con, "SELECT count(*) FROM _eval WHERE decision IN ('auto_merge','review')")
    pred_auto = dec.get("auto_merge", 0)
    pred_ar = pred_auto + dec.get("review", 0)
    print(f"   answer key pairs: {truth:,}; not even a candidate (blocking miss): {not_cand}")
    print(f"   HIT = auto_merge      precision {tp_auto}/{pred_auto} = {pct(tp_auto, pred_auto)}"
          f"   recall {tp_auto}/{truth} = {pct(tp_auto, truth)}")
    print(f"   (auto_merge + review) precision {tp_ar}/{pred_ar} = {pct(tp_ar, pred_ar)}"
          f"   recall {tp_ar}/{truth} = {pct(tp_ar, truth)}")

    print("\n   Recall by variant_type (each pair has one phone and one name variant).")
    print("   Precision is not split by variant: a false positive has no variant_type.")
    print(f"   {'variant':<22}{'pairs':>6}{'auto':>6}{'review':>7}{'ignore':>7}"
          f"{'recall':>9}{'+review':>9}{'min':>7}{'avg':>7}{'max':>7}")
    for v, n, a, r, i, mn, av, mx in q(con, """
        SELECT v, count(*),
               count(*) FILTER (WHERE decision = 'auto_merge'),
               count(*) FILTER (WHERE decision = 'review'),
               count(*) FILTER (WHERE decision = 'ignore' OR decision IS NULL),
               min(score), avg(score), max(score)
        FROM (SELECT *, unnest(string_split(variant_type, ';')) AS v FROM _eval)
        GROUP BY v ORDER BY starts_with(v, 'phone'), v"""):
        print(f"   {v:<22}{n:>6}{a:>6}{r:>7}{i:>7}{pct(a, n):>9}{pct(a + r, n):>9}"
              f"{mn:>7.3f}{av:>7.3f}{mx:>7.3f}")

    print("\n   Lowest-scoring true pairs (raw names shown; scored normalised):")
    for o, d, v, s, mn, cn in q(con, """
        SELECT e.original_customer_id, e.duplicate_customer_id, e.variant_type, e.score,
               p.master_name, p.customer_name
        FROM _eval e JOIN er_candidate_pairs p
          ON least(p.customer_id, p.master_id) = least(e.original_customer_id, e.duplicate_customer_id)
         AND greatest(p.customer_id, p.master_id) = greatest(e.original_customer_id, e.duplicate_customer_id)
        ORDER BY e.score LIMIT 6"""):
        print(f"   {s:.3f}  {mn!r:<28} vs {cn!r:<28} {v.split(';')[1]}")

    # 6. Hard negatives
    print("\n6. HARD NEGATIVES (20 hand-made different people sharing a phone; not in customer tables)")
    keys_ok = one(con, "SELECT count(*) FROM er_hard_negatives WHERE phone_key_a = phone_key_b")
    print(f"   pairs whose phone_keys match (would be candidates): {keys_ok}/20")
    hd = dict(q(con, "SELECT decision, count(*) FROM er_hard_negatives GROUP BY 1"))
    print(f"   FALSE MERGES (auto_merge): {hd.get('auto_merge', 0)}   "
          f"sent to review: {hd.get('review', 0)}   ignored: {hd.get('ignore', 0)}")
    for pid, a, b, rel, s, d in q(con, """SELECT pair_id, name_a, name_b, relation, score, decision
                                          FROM er_hard_negatives ORDER BY score DESC"""):
        mark = "  <-- FALSE MERGE" if d == "auto_merge" else ""
        print(f"   {pid}  {s:.3f}  {d:<11}{a:<20} vs {b:<22}({rel}){mark}")
    fm = hd.get("auto_merge", 0)
    print(f"\n   Precision with hard negatives mixed in (auto_merge only): "
          f"{tp_auto}/{pred_auto + fm} = {pct(tp_auto, pred_auto + fm)}")
    print("   (the 20 are a hand-picked stress set, not a sample, so read this as a")
    print("    false-merge rate on hard cases: "
          f"{fm}/20 = {pct(fm, 20).strip()}, not a production precision estimate)")
    print("\n" + line)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="store_true", help="print the reconciliation report (no rebuild)")
    args = ap.parse_args()
    import os
    os.chdir(REPO)
    con = duckdb.connect(str(DB))
    if args.report:
        report(con)
    else:
        print(f"building {DB.relative_to(REPO)}")
        build(con)
    con.close()


if __name__ == "__main__":
    main()
