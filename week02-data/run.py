"""Day 8: build the Halden warehouse layers in DuckDB.

    python week02-data/run.py            # build: sql/stg -> sql/cln -> sql/er
    python week02-data/run.py --report   # reconciliation report only (no rebuild)
    python week02-data/run.py --marts    # run marts/NN_name.sql, print results, save mart_* tables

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


# ---------------------------------------------------------------------------
# Marts (Day 9)
#
# A mart file is one CTE chain, then a line "-- @final", then the final SELECT.
# Directives (comment lines) in the file:
#   -- @assert <name>: before=<cte> after=<cte> expect=same|le|<N>
#   -- @note <label> | <one-line SELECT over the CTE chain>
#   -- @title <heading printed above the result>
#   -- @print_rows <N>
# run.py counts CTEs by re-running the chain with "SELECT count(*) FROM <cte>".
# ---------------------------------------------------------------------------
MARTS = HERE / "marts"


class RowcountError(AssertionError):
    pass


def assert_rowcount(name, before, after, expect):
    """Fail loudly when a join changes the row count unexpectedly.
    expect: 'same' (after == before), 'le' (filtering join: after <= before), or an int."""
    if expect == "same":
        ok, rule = after == before, "after == before"
    elif expect == "le":
        ok, rule = after <= before, "after <= before"
    else:
        ok, rule = after == int(expect), f"after == {int(expect):,}"
    if not ok:
        raise RowcountError(
            f"ROWCOUNT ASSERTION FAILED [{name}]: before={before:,} after={after:,} "
            f"(x{after / before:.2f}), expected {rule}")
    return f"assert {name:<22} before={before:>9,} after={after:>9,}  {rule:<16} OK"


def parse_mart(path):
    text = path.read_text()
    if "\n-- @final" not in text:
        sys.exit(f"{path.name}: missing '-- @final' line")
    chain, final = text.split("\n-- @final", 1)
    final = final.split("\n", 1)[1].strip().rstrip(";")
    d = {"asserts": [], "notes": [], "title": None, "print_rows": 15}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("-- @assert "):
            name, rest = line[len("-- @assert "):].split(":", 1)
            kv = dict(x.split("=", 1) for x in rest.split())
            d["asserts"].append((name.strip(), kv["before"], kv["after"], kv["expect"]))
        elif line.startswith("-- @note "):
            label, sql = line[len("-- @note "):].split("|", 1)
            d["notes"].append((label.strip(), sql.strip()))
        elif line.startswith("-- @title "):
            d["title"] = line[len("-- @title "):].strip()
        elif line.startswith("-- @print_rows "):
            d["print_rows"] = int(line.split()[-1])
    # keep only the SQL part of the chain (drop leading comment lines)
    body = "\n".join(l for l in chain.splitlines() if not l.strip().startswith("--")).strip()
    return body, final, d


def fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:,.2f}"
    if isinstance(v, int):
        return f"{v:,}"
    return str(v)


def print_table(cols, rows, limit):
    shown = [[fmt(v) for v in r] for r in rows[:limit]]
    w = [max(len(c), *(len(r[i]) for r in shown)) if shown else len(c) for i, c in enumerate(cols)]
    print("   " + "  ".join(c.rjust(w[i]) for i, c in enumerate(cols)))
    print("   " + "  ".join("-" * w[i] for i in range(len(cols))))
    for r in shown:
        print("   " + "  ".join(v.rjust(w[i]) for i, v in enumerate(r)))
    more = f" (showing {len(shown)})" if len(rows) > len(shown) else ""
    print(f"   [{len(rows):,} rows{more}]")


def run_marts(con):
    line = "=" * 78
    files = sorted(MARTS.glob("*.sql"))
    notes_by_file, failed = {}, []
    for f in files:
        buggy = "_BUGGY" in f.stem
        mart = "mart_" + f.stem.split("_", 1)[1].lower()
        body, final, d = parse_mart(f)
        print(f"\n{line}\n{f.name}  ->  {mart}\n{line}")
        caught = None
        for name, before, after, expect in d["asserts"]:
            nb = one(con, f"{body}\nSELECT count(*) FROM {before}")
            na = one(con, f"{body}\nSELECT count(*) FROM {after}")
            try:
                print("   " + assert_rowcount(name, nb, na, expect))
            except RowcountError as e:
                bar = "!" * 78
                print(f"   {bar}\n   {e}\n   {bar}")
                if not buggy:
                    failed.append(f.name)
                    break
                caught = str(e)
        if f.name in failed:
            print("   STOPPED: result not computed.")
            continue
        if caught:
            print("   CAUGHT (expected in a _BUGGY file): computing the wrong result anyway for comparison.")
        if d["title"]:
            print(f"\n   {d['title']}")
        cur = con.execute(f"{body}\n{final}")
        cols = [c[0] for c in cur.description]
        rows = cur.fetchall()
        print()
        print_table(cols, rows, d["print_rows"])
        con.execute(f"CREATE OR REPLACE TABLE {mart} AS {body}\n{final}")
        notes = {}
        for label, sql in d["notes"]:
            notes[label] = one(con, f"{body}\n{sql}")
            print(f"   {label}: {fmt(notes[label])}")
        notes_by_file[f.stem] = notes

    # BUGGY vs correct comparisons on shared note labels
    for stem, notes in notes_by_file.items():
        if "_BUGGY" not in stem:
            continue
        ref = notes_by_file.get(stem.replace("_BUGGY", ""))
        if not ref:
            continue
        print(f"\n{line}\nBUGGY vs CORRECT: {stem}\n{line}")
        for label, bad in notes.items():
            if label in ref and isinstance(bad, (int, float)) and ref[label]:
                good = ref[label]
                print(f"   {label}:  correct {fmt(good)}   buggy {fmt(bad)}   ratio x{bad / good:.2f}")
    if failed:
        sys.exit(f"\nFAILED marts: {', '.join(failed)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="store_true", help="print the reconciliation report (no rebuild)")
    ap.add_argument("--marts", action="store_true", help="run marts/*.sql, print results, save mart_* tables")
    args = ap.parse_args()
    import os
    os.chdir(REPO)
    con = duckdb.connect(str(DB))
    if args.report:
        report(con)
    elif args.marts:
        run_marts(con)
    else:
        print(f"building {DB.relative_to(REPO)}")
        build(con)
    con.close()


if __name__ == "__main__":
    main()
