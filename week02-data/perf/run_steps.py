"""Day 13: performance at realistic scale. One step per run.

    uv run python week02-data/perf/run_steps.py --step 1    # generate data/raw_2m (2.1M tickets)
    uv run python week02-data/perf/run_steps.py --step 2    # DuckDB: halden_2m + 300k slice
    uv run python week02-data/perf/run_steps.py --step 3    # DuckDB timings (2.1M and 300k)
    uv run --env-file .env python week02-data/perf/run_steps.py --step 4   # load slice into Postgres
    uv run --env-file .env python week02-data/perf/run_steps.py --step 5   # Postgres: verify ports + timings
    uv run --env-file .env python week02-data/perf/run_steps.py --step 6   # EXPLAIN + index
    uv run --env-file .env python week02-data/perf/run_steps.py --step 7   # RLS overhead
    uv run --env-file .env python week02-data/perf/run_steps.py --reset    # drop halden_perf + perf_app

Steps 1-3 are local only (no database). Steps 4-7 use SUPABASE_DB_URL from the environment
only (rbac/db.py); it is never printed. Results go to week02-data/perf/results/ and every
step rewrites results/timings.md from what has been measured so far.
"""
import argparse
import json
import platform
import statistics
import sys
import time

import duckdb

import perflib as P

BAR = "=" * 78
SIZE_LIMIT_MB = 450          # Supabase free tier caps the database at 500 MB
EST_LOAD_MB = 300            # halden_perf measured at ~270 MB + the step 6 index (~9 MB) + margin
QUEUE_SQL = ("SELECT ticket_id, status, updated_at FROM cln_service_tickets "
             "WHERE distributor_id = 'DIST03' AND updated_at >= TIMESTAMP '2026-11-01' "
             "ORDER BY updated_at DESC LIMIT 50")
DASH_OWNER = ("SELECT status, count(*), avg(version) FROM cln_service_tickets "
              "WHERE distributor_id = 'DIST03' GROUP BY status")
DASH_APP = "SELECT status, count(*), avg(version) FROM cln_service_tickets GROUP BY status"


def banner(title):
    print(f"\n{BAR}\n{title}\n{BAR}", flush=True)


def show(label, value):
    print(f"   {label:<56} {value}", flush=True)


def save(name, data):
    P.RESULTS.mkdir(exist_ok=True)
    (P.RESULTS / f"{name}.json").write_text(json.dumps(data, indent=2, default=str))
    render_md()


def load(name):
    p = P.RESULTS / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def render_md():
    """results/timings.md from whatever JSON results exist."""
    dk, pg, ix, rls = load("duckdb"), load("postgres"), load("index"), load("rls")
    out = ["# Day 13 timings", "",
           "Median of 3 timed runs after 1 warm-up. 300k = every 7th ticket of the 2.1M set, "
           "with its events, customers, registrations; Postgres has only the columns the queries read.", ""]
    if dk or pg:
        hdr = "| Query | DuckDB 2.1M (s) | DuckDB 300k (s) | Postgres 300k (s) | Postgres vs DuckDB, 300k | Result check |"
        out += [hdr, "|---|---|---|---|---|---|"]
        for m in P.MARTS:
            a = (dk or {}).get("2.1M", {}).get(m, {}).get("median")
            b = (dk or {}).get("300k", {}).get(m, {}).get("median")
            c = (pg or {}).get("marts", {}).get(m, {}).get("median")
            chk = (pg or {}).get("marts", {}).get(m, {}).get("compare", "")
            ratio = f"{c / b:,.1f}x" if b and c else ""
            f = lambda v: f"{v:.3f}" if v is not None else ""  # noqa: E731
            out.append(f"| {m} | {f(a)} | {f(b)} | {f(c)} | {ratio} | {chk} |")
        env = []
        if dk:
            env.append(f"DuckDB: {dk.get('machine', '')}")
        if pg:
            env.append(f"Postgres: {pg.get('server', '')}")
        out += ["", "; ".join(env), ""]
    if ix:
        out += ["## Step 6: EXPLAIN and the (distributor_id, updated_at) index", "",
                "| Query | Before index | After index | Plan after |", "|---|---|---|---|",
                f"| Agent queue, database time (EXPLAIN ANALYZE) | {ix.get('queue_before_server_ms', '?')} ms "
                f"| {ix.get('queue_after_server_ms', '?')} ms | {ix['queue_plan_after']} |",
                f"| Agent queue, wall clock from the client | {ix['queue_before_ms']} ms "
                f"| {ix['queue_after_ms']} ms | network round trip alone: {ix.get('round_trip_ms', '?')} ms |",
                f"| Slowest mart: {ix['slowest']} | {ix['slowest_before_s']} s | {ix['slowest_after_s']} s "
                f"| index used: {ix['slowest_uses_index']} |", "",
                f"Index size: {ix['index_size']}. Slowest mart, one EXPLAIN ANALYZE run each. "
                + (f"With work_mem {ix['workmem']}: {ix['slowest_workmem_s']} s (sorts: {ix['sorts_workmem']}; "
                   f"default work_mem: {ix['sorts_default']})." if "slowest_workmem_s" in ix else
                   "work_mem run not done yet."), ""]
    if rls:
        out += ["## Step 7: RLS overhead (DIST03 dashboard: status counts)", "",
                "Database execution time (EXPLAIN ANALYZE, median of 5); wall clock from the client in brackets.", "",
                "| Variant | With index (ms) | Without index (ms) |", "|---|---|---|"]
        for k in ("owner + WHERE (no RLS)", "app_user, current_setting() per row",
                  "app_user, (SELECT current_setting()) once"):
            w1 = rls.get("wall_index", {}).get(k)
            w2 = rls.get("wall_no_index", {}).get(k)
            c1 = f"{rls['index'].get(k, '')}" + (f" ({w1})" if w1 is not None else "")
            c2 = f"{rls['no_index'].get(k, '')}" + (f" ({w2})" if w2 is not None else "")
            out.append(f"| {k} | {c1} | {c2} |")
        out.append("")
    P.RESULTS.mkdir(exist_ok=True)
    (P.RESULTS / "timings.md").write_text("\n".join(out))


def pg_ms(pg, sql, runs=5):
    """Wall clock as the client sees it: database time + network round trip + result transfer."""
    med, _ = P.time_query(lambda: pg.execute(sql).fetchall(), runs=runs, warmups=2)
    return round(med * 1000, 1)


def pg_server_ms(pg, sql, runs=5, warmups=2):
    """Database-side execution time from EXPLAIN ANALYZE (no network). Median of `runs`.
    TIMING OFF keeps per-node clock calls from inflating small queries."""
    def once():
        rows = pg.execute(f"EXPLAIN (ANALYZE, TIMING OFF) {sql}").fetchall()
        return float([r[0] for r in rows if "Execution Time" in r[0]][0].split(":")[1].split()[0])
    for _ in range(warmups):
        once()
    return round(statistics.median(once() for _ in range(runs)), 2)


def plan_lines(pg, sql, analyze=False):
    opts = "(ANALYZE, BUFFERS) " if analyze else ""
    return [r[0] for r in pg.execute(f"EXPLAIN {opts}{sql}").fetchall()]


def pg_session(pg):
    pg.execute("SET search_path = halden_perf")
    pg.execute("SET statement_timeout = '10min'")


# --------------------------------------------------------------------------- steps
def step1(args):
    banner("Step 1: generate data/raw_2m (customers, registrations, tickets all x84)")
    if (P.RAW_2M / "service_tickets.csv").exists() and not args.force:
        show("data/raw_2m already exists", "skipping (use --force to regenerate)")
        return
    import subprocess
    r = subprocess.run([sys.executable, str(P.HERE / "scale_generate.py")])
    if r.returncode:
        sys.exit(r.returncode)


def step2(args):
    banner("Step 2: DuckDB: build halden_2m.duckdb (Day 8 layers on raw_2m) + the 300k slice")
    if not (P.RAW_2M / "service_tickets.csv").exists():
        sys.exit("data/raw_2m missing: run --step 1 first")
    if P.DB_2M.exists():
        P.DB_2M.unlink()
    t0 = time.perf_counter()
    con = duckdb.connect(str(P.DB_2M))
    P.build_duckdb_2m(con)
    show("build time", f"{time.perf_counter() - t0:.1f}s")
    checks = {
        "cln_service_tickets": "SELECT count(*) FROM cln_service_tickets",
        "cln_ticket_events": "SELECT count(*) FROM cln_ticket_events",
        "cln_customers": "SELECT count(*) FROM cln_customers",
        "cln_warranty_registrations": "SELECT count(*) FROM cln_warranty_registrations",
        "unmapped ticket statuses": "SELECT count(*) FROM cln_service_tickets WHERE status IS NULL",
        "closed_at before opened_at (2% of tickets)": "SELECT count(*) FROM cln_service_tickets WHERE closed_before_opened",
        "ER candidate pairs (duplicates planted: 42,000)": "SELECT count(*) FROM er_candidate_pairs",
        "events per ticket": "SELECT round(count(*) / 2100000.0, 2) FROM cln_ticket_events",
    }
    for label, sql in checks.items():
        v = con.execute(sql).fetchone()[0]
        show(label, f"{v:,}" if isinstance(v, int) else v)
    con.close()
    show("halden_2m.duckdb size", f"{P.DB_2M.stat().st_size / 1e6:,.0f} MB")
    counts = P.build_slice(P.DB_2M, P.DB_300K)
    print("\n   300k slice (every 7th ticket) -> halden_300k.duckdb")
    for t, n in counts.items():
        show(f"   {t}", f"{n:,}")


def step3(args):
    banner("Step 3: DuckDB timings: six Day 9 queries on 2.1M and on the 300k slice")
    res = {"machine": f"{platform.machine()} {platform.system()}, DuckDB {duckdb.__version__}"}
    for label, db in (("2.1M", P.DB_2M), ("300k", P.DB_300K)):
        if not db.exists():
            sys.exit(f"{db.name} missing: run --step 2 first")
        con = duckdb.connect(str(db), read_only=True)
        print(f"\n-- {label} ({db.name})")
        res[label] = {}
        for m in P.MARTS:
            body, final, d = P.mart_sql(P.MARTS_DUCK / f"{m}.sql")
            asserts = P.check_asserts(lambda s: con.execute(s).fetchone()[0], body, d)
            med, ts = P.time_query(lambda: con.execute(f"{body}\n{final}").fetchall())
            res[label][m] = {"median": med, "runs": ts, "asserts": len(asserts)}
            show(f"{m}  ({len(asserts)} row-count asserts OK)", f"{med:8.3f} s")
        con.close()
    for m in P.MARTS:
        a, b = res["2.1M"][m]["median"], res["300k"][m]["median"]
        res["2.1M"][m]["x_vs_300k"] = a / b if b else None
    print("\n   2.1M is 7x the rows. Time ratio 2.1M / 300k:")
    for m in P.MARTS:
        show(f"   {m}", f"{res['2.1M'][m]['x_vs_300k']:.1f}x")
    save("duckdb", res)
    show("written", "week02-data/perf/results/duckdb.json, timings.md")


def step4(args):
    banner("Step 4: load the 300k slice into Postgres schema halden_perf")
    if not P.DB_300K.exists():
        sys.exit("halden_300k.duckdb missing: run --step 2 first")
    pg = P.pg_connect()
    db = pg.execute("SELECT pg_database_size(current_database())").fetchone()[0] / 1e6
    existing = pg.execute("SELECT coalesce(sum(pg_total_relation_size(c.oid)), 0)::bigint FROM pg_class c "
                          "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'halden_perf'"
                          ).fetchone()[0] / 1e6
    projected = db - existing + EST_LOAD_MB
    show("database size now / halden_perf now", f"{db:,.0f} MB / {existing:,.0f} MB")
    show(f"projected after load (limit {SIZE_LIMIT_MB} MB)", f"{projected:,.0f} MB")
    if projected > SIZE_LIMIT_MB:
        sys.exit(f"REFUSED: projected {projected:,.0f} MB > {SIZE_LIMIT_MB} MB (Supabase free cap is 500 MB)")
    t0 = time.perf_counter()
    P.pg_load_slice(pg)
    show("load time", f"{time.perf_counter() - t0:.1f}s")
    rows, db = P.pg_sizes(pg)
    for name, size in rows:
        show(f"   {name}", f"{size / 1e6:7.1f} MB")
    show("halden_perf total / database total",
         f"{sum(s for _, s in rows) / 1e6:,.1f} MB / {db / 1e6:,.1f} MB")
    pg.close()


def step5(args):
    banner("Step 5: Postgres: check each port against DuckDB, then time it (300k slice)")
    pg = P.pg_connect()
    pg_session(pg)
    dk = duckdb.connect(str(P.DB_300K), read_only=True)
    res = {"server": pg.execute("SHOW server_version").fetchone()[0], "marts": {}}
    res["server"] = "Postgres " + res["server"].split()[0]
    for m in P.MARTS:
        pb, pf, pd_ = P.mart_sql(P.MARTS_PG / f"{m}.sql")
        db_, df, _ = P.mart_sql(P.MARTS_DUCK / f"{m}.sql")
        asserts = P.check_asserts(lambda s: pg.execute(s).fetchone()[0], pb, pd_)
        verdict, detail = P.compare_results(P.norm_rows(pg.execute(f"{pb}\n{pf}").fetchall()),
                                            P.norm_rows(dk.execute(f"{db_}\n{df}").fetchall()))
        med, ts = P.time_query(lambda: pg.execute(f"{pb}\n{pf}").fetchall())
        res["marts"][m] = {"median": med, "runs": ts, "compare": verdict, "asserts": len(asserts)}
        show(f"{m}: vs DuckDB {verdict}", f"{med:8.3f} s")
        if detail and verdict == "DIFFERENT":
            print(f"      {detail}")
    dk.close()
    pg.close()
    duck = load("duckdb")
    if duck:
        print("\n   Postgres / DuckDB on the same 300k rows:")
        for m in P.MARTS:
            b = duck["300k"][m]["median"]
            show(f"   {m}", f"{res['marts'][m]['median'] / b:,.1f}x")
    slowest = max(res["marts"], key=lambda k: res["marts"][k]["median"])
    res["slowest"] = slowest
    show("slowest in Postgres", slowest)
    save("postgres", res)
    show("written", "week02-data/perf/results/postgres.json, timings.md")


def sort_methods(lines):
    out = []
    for l in lines:
        if "Sort Method:" in l and "Groups" not in l:
            out.append(l.split("Sort Method:")[1].strip())
    return "; ".join(out) or "none"


def exec_ms(plan):
    return float([l for l in plan if "Execution Time" in l][0].split(":")[1].split()[0])


def step6(args):
    banner("Step 6: EXPLAIN the slowest query; the (distributor_id, updated_at) index")
    # The slowest mart is heavy (about 10 s locally, much longer on Supabase's free tier), so
    # each measurement here is ONE EXPLAIN ANALYZE run, not warm-up + 3 runs, and results are
    # saved after every sub-step.
    pg = P.pg_connect()
    pg_session(pg)
    pgres = load("postgres")
    slowest = (pgres or {}).get("slowest", "05_episodes")
    pb, pf, _ = P.mart_sql(P.MARTS_PG / f"{slowest}.sql")
    sql = f"{pb}\n{pf}"
    prev = load("index") or {}
    heavy_keys = ("slowest_before_s", "slowest_after_s", "slowest_uses_index", "slowest_workmem_s",
                  "sorts_default", "sorts_workmem", "workmem")
    reuse = (not args.force and prev.get("slowest") == slowest and all(k in prev for k in heavy_keys))
    res = {"slowest": slowest}
    pg.execute("DROP INDEX IF EXISTS halden_perf.tickets_dist_updated")
    pg.execute("ANALYZE halden_perf.cln_service_tickets")
    if reuse:
        res.update({k: prev[k] for k in heavy_keys})
        print(f"\n-- 6a/6d. {slowest}: reusing the earlier runs in results/index.json "
              f"({res['slowest_before_s']} s before index, {res['slowest_after_s']} s after; --force to redo)")
    else:
        step6_heavy_before(pg, sql, slowest, res)

    print("\n-- 6b. The query this index is for: DIST03's queue, updated since 1 Nov, newest 50", flush=True)
    print("   server = EXPLAIN ANALYZE execution time (database only); wall = what the client waits for")
    res["queue_before_server_ms"] = pg_server_ms(pg, QUEUE_SQL)
    res["queue_before_ms"] = pg_ms(pg, QUEUE_SQL)
    qplan = [l.strip() for l in plan_lines(pg, QUEUE_SQL) if "Scan" in l][0]
    res["queue_plan_before"] = qplan.lstrip("-> ").split("  (")[0]
    show("before index: server / wall",
         f"{res['queue_before_server_ms']} ms / {res['queue_before_ms']} ms   {res['queue_plan_before'][:40]}")

    print("\n-- 6c. CREATE INDEX (distributor_id, updated_at)", flush=True)
    t0 = time.perf_counter()
    pg.execute("CREATE INDEX tickets_dist_updated ON halden_perf.cln_service_tickets (distributor_id, updated_at)")
    pg.execute("ANALYZE halden_perf.cln_service_tickets")
    res["index_size"] = pg.execute(
        "SELECT pg_size_pretty(pg_relation_size('halden_perf.tickets_dist_updated'))").fetchone()[0]
    show("build time / size", f"{time.perf_counter() - t0:.1f}s / {res['index_size']}")
    res["queue_after_server_ms"] = pg_server_ms(pg, QUEUE_SQL)
    res["queue_after_ms"] = pg_ms(pg, QUEUE_SQL)
    qplan = [l.strip() for l in plan_lines(pg, QUEUE_SQL) if "Scan" in l][0]
    res["queue_plan_after"] = qplan.lstrip("-> ").split("  (")[0]
    show("after index: server / wall",
         f"{res['queue_after_server_ms']} ms / {res['queue_after_ms']} ms   {res['queue_plan_after'][:40]}")
    res["round_trip_ms"] = round(pg_ms(pg, "SELECT 1"), 1)
    show("network round trip (wall time of SELECT 1)", f"{res['round_trip_ms']} ms")
    save("index", res)
    if not reuse:
        step6_heavy_after(pg, sql, slowest, res)
    pg.close()
    show("written", "week02-data/perf/results/index.json, timings.md")


def step6_heavy_before(pg, sql, slowest, res):
    print(f"\n-- 6a. EXPLAIN (ANALYZE, BUFFERS) {slowest}  (one run)", flush=True)
    plan = plan_lines(pg, sql, analyze=True)
    P.RESULTS.mkdir(exist_ok=True)
    (P.RESULTS / f"explain_{slowest}_before.txt").write_text("\n".join(plan))
    for l in plan:
        s = l.strip()
        if s.startswith("->") and "Seq Scan" in s:
            show("   seq scan", s.split("Seq Scan on ")[1].split("  (")[0] + "  rows="
                 + s.split("rows=")[-1].split()[0])
    res["sorts_default"] = sort_methods(plan)
    res["slowest_before_s"] = round(exec_ms(plan) / 1000, 2)
    show("   sorts", res["sorts_default"])
    show("   execution time", f"{res['slowest_before_s']} s")
    print("   full plan: week02-data/perf/results/" + f"explain_{slowest}_before.txt")


def step6_heavy_after(pg, sql, slowest, res):
    print(f"\n-- 6c'. {slowest} with the index in place  (one run)", flush=True)
    plan_after = plan_lines(pg, sql, analyze=True)
    res["slowest_after_s"] = round(exec_ms(plan_after) / 1000, 2)
    res["slowest_uses_index"] = any("tickets_dist_updated" in l for l in plan_after)
    show(f"{slowest} before / after index (one run each)",
         f"{res['slowest_before_s']} s / {res['slowest_after_s']} s (index used: {res['slowest_uses_index']})")
    save("index", res)

    # 64MB, not more: Supabase's free tier has ~0.5 GB RAM and this query runs three large
    # sorts, each allowed up to work_mem. 256MB there pushes the server into swap.
    print(f"\n-- 6d. {slowest} with work_mem = 64MB (default is usually 4MB)  (one run)", flush=True)
    pg.execute("SET work_mem = '64MB'")
    wm_plan = plan_lines(pg, sql, analyze=True)
    pg.execute("RESET work_mem")
    res["workmem"] = "64MB"
    res["slowest_workmem_s"] = round(exec_ms(wm_plan) / 1000, 2)
    res["sorts_workmem"] = sort_methods(wm_plan)
    show("time", f"{res['slowest_workmem_s']} s (default work_mem: {res['slowest_after_s']} s)")
    show("sorts", res["sorts_workmem"])
    save("index", res)


def step7(args):
    banner("Step 7: RLS overhead: owner vs perf_app, current_setting() per row vs once")
    print("   times are database execution time (EXPLAIN ANALYZE, median of 5): network excluded")
    pg = P.pg_connect()
    pg_session(pg)
    pg.execute("""DO $$ BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'perf_app') THEN
                        CREATE ROLE perf_app NOLOGIN NOBYPASSRLS;
                    END IF; END $$""")
    pg.execute("GRANT perf_app TO CURRENT_USER")
    pg.execute("GRANT USAGE ON SCHEMA halden_perf TO perf_app")
    pg.execute("GRANT SELECT ON halden_perf.cln_service_tickets TO perf_app")
    pg.execute("ALTER TABLE halden_perf.cln_service_tickets ENABLE ROW LEVEL SECURITY")
    policies = {
        "app_user, current_setting() per row":
            "distributor_id = current_setting('app.distributor_id', true)",
        "app_user, (SELECT current_setting()) once":
            "distributor_id = (SELECT current_setting('app.distributor_id', true))",
    }
    res = {"index": {}, "no_index": {}}
    try:
        for phase in ("index", "no_index"):
            if phase == "index":
                pg.execute("CREATE INDEX IF NOT EXISTS tickets_dist_updated "
                           "ON halden_perf.cln_service_tickets (distributor_id, updated_at)")
            else:
                pg.execute("DROP INDEX halden_perf.tickets_dist_updated")
            pg.execute("ANALYZE halden_perf.cln_service_tickets")
            print(f"\n-- {'with' if phase == 'index' else 'without'} the (distributor_id, updated_at) index")
            ms = pg_server_ms(pg, DASH_OWNER)
            res[phase]["owner + WHERE (no RLS)"] = ms
            res.setdefault("wall_" + phase, {})["owner + WHERE (no RLS)"] = pg_ms(pg, DASH_OWNER)
            show("owner + WHERE distributor_id = 'DIST03'", f"{ms:7.2f} ms")
            for label, pol in policies.items():
                pg.execute("DROP POLICY IF EXISTS perf_tenant ON halden_perf.cln_service_tickets")
                pg.execute(f"CREATE POLICY perf_tenant ON halden_perf.cln_service_tickets USING ({pol})")
                pg.execute("SELECT set_config('app.distributor_id', 'DIST03', false)")
                pg.execute("SET ROLE perf_app")
                rows = pg.execute(DASH_APP).fetchall()
                ms = pg_server_ms(pg, DASH_APP)
                res.setdefault("wall_" + phase, {})[label] = pg_ms(pg, DASH_APP)
                scan = [l.strip() for l in plan_lines(pg, DASH_APP) if "Scan" in l][0]
                pg.execute("RESET ROLE")
                res[phase][label] = ms
                show(f"{label} ({sum(r[1] for r in rows):,} rows)", f"{ms:7.2f} ms   {scan[:44]}")
    finally:
        pg.execute("RESET ROLE")
        pg.execute("DROP POLICY IF EXISTS perf_tenant ON halden_perf.cln_service_tickets")
        pg.execute("ALTER TABLE halden_perf.cln_service_tickets DISABLE ROW LEVEL SECURITY")
        pg.execute("CREATE INDEX IF NOT EXISTS tickets_dist_updated "
                   "ON halden_perf.cln_service_tickets (distributor_id, updated_at)")
        pg.close()
    print("\n   With the index, Postgres evaluates the setting once to probe the index, so the\n"
          "   policy form makes no difference. Without it, the plain form is called for every\n"
          "   row scanned; the (SELECT ...) form becomes an InitPlan evaluated once per query.")
    save("rls", res)
    show("written", "week02-data/perf/results/rls.json, timings.md")


def reset(args):
    banner("--reset: drop halden_perf and perf_app (Postgres only)")
    pg = P.pg_connect()
    pg.execute("DROP SCHEMA IF EXISTS halden_perf CASCADE")
    pg.execute("""DO $$ BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'perf_app') THEN
                        DROP OWNED BY perf_app; DROP ROLE perf_app;
                    END IF; END $$""")
    show("left over: schema halden_perf",
         pg.execute("SELECT count(*) FROM pg_namespace WHERE nspname = 'halden_perf'").fetchone()[0])
    show("left over: role perf_app",
         pg.execute("SELECT count(*) FROM pg_roles WHERE rolname = 'perf_app'").fetchone()[0])
    show("database size", f"{pg.execute('SELECT pg_database_size(current_database())').fetchone()[0] / 1e6:,.0f} MB")
    pg.close()
    print("   Local files kept: data/raw_2m/, week02-data/halden_2m.duckdb, halden_300k.duckdb "
          "(gitignored; delete by hand to free ~2 GB).")


STEPS = {1: step1, 2: step2, 3: step3, 4: step4, 5: step5, 6: step6, 7: step7}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--step", type=int, choices=sorted(STEPS))
    g.add_argument("--reset", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="step 1: regenerate data/raw_2m; step 6: redo the slow-query runs")
    args = ap.parse_args()
    reset(args) if args.reset else STEPS[args.step](args)


if __name__ == "__main__":
    main()
