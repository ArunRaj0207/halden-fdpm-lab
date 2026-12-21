"""Day 14: Definition of Done (isolation audit). Runs every check, prints PASS / FAIL per
item and writes week02-data/dod/DOD_REPORT.md.

    uv run --env-file .env python week02-data/dod/run_dod.py

Order matters because Days 10-12 share the halden_rbac schema:
  1. Day 10 migrate --reset rebuilds halden_rbac from halden.duckdb (25,000 tickets),
  2. Day 10 tests (permission truth table + operations),
  3. Day 11 + Day 14 tests (isolation, incl. the halden_app login),
  4. Day 12 measurement (redaction recall/precision) and Day 12 tests,
  5. DuckDB checks (Day 9 marts, Day 8 duplicates) and the repo checks (ADRs).
Each test suite builds and removes its own state, as on Days 10-12.
Reads SUPABASE_DB_URL (and APP_DB_PASSWORD for halden_app) from the environment only;
never prints either, never reads .env.
"""
import datetime as dt
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
W2 = HERE.parent
REPO = W2.parent
PY = sys.executable
sys.path.insert(0, str(W2))
sys.path.insert(0, str(W2 / "rbac"))
sys.path.insert(0, str(W2 / "rls"))

BAR = "=" * 78
ITEMS = []      # (item, status, evidence lines)


def banner(t):
    print(f"\n{BAR}\n{t}\n{BAR}", flush=True)


def record(item, ok, evidence, status=None):
    status = (status if ok or status and status.startswith("TODO") else None) or ("PASS" if ok else "FAIL")
    ITEMS.append((item, status, evidence))
    print(f"\n   [{status}] {item}")
    for e in evidence:
        print(f"      - {e}")


def run(args, label):
    """Run a subprocess, stream nothing, return (returncode, output). Output never contains
    the connection URL: the scripts it runs hide connection details."""
    r = subprocess.run([PY, *args], cwd=REPO, capture_output=True, text=True)
    out = r.stdout + r.stderr
    if r.returncode:
        print(f"   {label}: exit {r.returncode}\n" + "\n".join("      " + l for l in out.splitlines()[-15:]))
    return r.returncode, out


def pytest_suite(path, label):
    """Run one suite with a JUnit report; return {test name: outcome} and the summary line."""
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "junit.xml"
        _, out = run(["-m", "pytest", str(path), "-q", "-rxs", "-p", "no:cacheprovider",
                      f"--junitxml={xml}"], label)
        res = {}
        if xml.exists():
            for tc in ET.parse(xml).getroot().iter("testcase"):
                name = tc.get("name")
                outcome = "passed"
                for child in tc:
                    if child.tag in ("failure", "error"):
                        outcome = "failed"
                    elif child.tag == "skipped":
                        outcome = "xfailed" if child.get("type") == "pytest.xfail" else "skipped"
                res[name] = outcome
    summary = next((l.strip("= ") for l in reversed(out.splitlines()) if " in " in l and "passed" in l
                    or " in " in l and "failed" in l), "no summary")
    print(f"   {label}: {summary}", flush=True)
    return res, summary


def count(res, outcome):
    return sum(1 for v in res.values() if v == outcome)


def find(res, prefix):
    hits = {k: v for k, v in res.items() if k.startswith(prefix)}
    return hits


# --------------------------------------------------------------------------- checks
def preflight():
    banner("Preflight")
    from db import connect
    pg = connect(autocommit=True)
    db_mb = pg.execute("SELECT pg_database_size(current_database())").fetchone()[0] / 1e6
    perf = pg.execute("SELECT coalesce(sum(pg_total_relation_size(c.oid)), 0)::bigint FROM pg_class c "
                      "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'halden_perf'"
                      ).fetchone()[0] / 1e6
    version = pg.execute("SHOW server_version").fetchone()[0].split()[0]
    pg.close()
    print(f"   Postgres {version}; database {db_mb:,.0f} MB (of which halden_perf {perf:,.0f} MB)")
    if db_mb > 450:
        sys.exit("REFUSED: database over 450 MB. Free space first: "
                 "python week02-data/perf/run_steps.py --reset")
    import applogin
    print(f"   APP_DB_PASSWORD set: {applogin.has_password()} (value never printed)")
    return version


def day10():
    banner("Day 10: rebuild halden_rbac, permission truth table and operations")
    rc, out = run([str(W2 / "rbac" / "migrate.py"), "--reset"], "migrate --reset")
    loaded = re.findall(r"loaded (\w+): ([\d,]+) rows", out)
    print("   migrate --reset: " + ", ".join(f"{t} {n}" for t, n in loaded))
    if rc:
        record("Permission truth table (25 cases) incl. stale-grant and reassignment", False,
               ["migrate --reset failed; nothing else in Day 10 ran"])
        return {}
    res, summary = pytest_suite(W2 / "rbac" / "tests", "Day 10 tests")
    truth = find(res, "test_truth_table")
    stale = res.get("test_transfer_south_to_west_revokes_south")
    reassign = res.get("test_reassign_revokes_old_technician")
    ok = len(truth) == 25 and count(truth, "passed") == 25 and stale == "passed" and reassign == "passed" \
        and count(res, "failed") == 0
    record("Permission truth table (25 cases) incl. stale-grant and reassignment", ok, [
        f"truth table: {count(truth, 'passed')}/{len(truth)} passed",
        f"stale grant after a region transfer (test_transfer_south_to_west_revokes_south): {stale}",
        f"reassignment revokes the old technician (test_reassign_revokes_old_technician): {reassign}",
        f"all Day 10 tests: {summary}"])
    return res


def day11():
    banner("Day 11 + Day 14: isolation suite, incl. the halden_app login")
    res, summary = pytest_suite(W2 / "rls" / "tests", "Day 11 + 14 tests")
    named = {
        "owner bypass (test_owner_is_subject_to_rls_when_forced)":
            res.get("test_owner_is_subject_to_rls_when_forced"),
        "pool-bleed regression (test_pool_reused_connection_does_not_bleed_tenant)":
            res.get("test_pool_reused_connection_does_not_bleed_tenant"),
        "forgotten SET LOCAL ROLE fails closed (test_app_login_forgetting_role_and_tenant_sees_nothing)":
            res.get("test_app_login_forgetting_role_and_tenant_sees_nothing"),
        "app login cannot bypass RLS (test_app_login_role_cannot_bypass_rls)":
            res.get("test_app_login_role_cannot_bypass_rls"),
    }
    return res, summary, named


def day12():
    banner("Day 12: redaction measured against DATA_CARD.md, then the Day 12 tests")
    rc, out = run([str(W2 / "pii" / "run_steps.py"), "--step", "4"], "pii step 4")
    data = re.search(r"data \(1,563\)\s+([\d.]+)\s+([\d.]+)", out)
    hard = re.search(r"hard set \(25\)\s+([\d.]+)\s+([\d.]+)", out)
    planted = re.search(r"non-null notes / notes with a planted phone\s+([\d,]+) / ([\d,]+)", out)
    meas = {"data": data.groups() if data else None, "hard": hard.groups() if hard else None,
            "planted": planted.groups() if planted else None}
    res, summary = pytest_suite(W2 / "pii" / "tests", "Day 12 tests")
    return meas, res, summary


def marts():
    banner("Day 9: six queries with row-count assertions; warranty leakage per distributor (DuckDB)")
    import duckdb
    import run as day8
    con = duckdb.connect(str(W2 / "halden.duckdb"), read_only=True)
    ev, ok_all, leak = [], True, None
    for f in sorted((W2 / "marts").glob("0[1-6]_*.sql")):
        if "_BUGGY" in f.stem:
            continue
        body, final, d = day8.parse_mart(f)
        n_ok = 0
        try:
            for name, before, after, expect in d["asserts"]:
                nb = con.execute(f"{body}\nSELECT count(*) FROM {before}").fetchone()[0]
                na = con.execute(f"{body}\nSELECT count(*) FROM {after}").fetchone()[0]
                day8.assert_rowcount(name, nb, na, expect)
                n_ok += 1
            cur = con.execute(f"{body}\n{final}")
            cols, rows = [c[0] for c in cur.description], cur.fetchall()
            ev.append(f"{f.stem}: {n_ok}/{len(d['asserts'])} row-count assertions OK, {len(rows)} result rows")
            if f.stem == "06_leakage":
                leak = (cols, rows)
        except Exception as e:  # noqa: BLE001
            ok_all = False
            ev.append(f"{f.stem}: FAILED after {n_ok} assertions: {type(e).__name__}: {str(e).splitlines()[0]}")
    con.close()
    record("All six Day 9 queries run with row-count assertions", ok_all, ev)
    if leak:
        cols, rows = leak
        lines = []
        for r in rows:
            d = dict(zip(cols, r))
            lines.append(d)
        dist_col = next(c for c in cols if "distributor" in c and "id" not in c) if any(
            "distributor" in c and "id" not in c for c in cols) else cols[0]
        rs_col = next((c for c in cols if c.endswith("_rs") and "max" in c), None) or \
            next((c for c in cols if c.endswith("_rs")), cols[-1])
        total = next((d for d in lines if any(str(v).upper() in ("ALL", "TOTAL") for v in d.values())), None)
        per = [d for d in lines if d is not total]
        ev2 = [f"{d[dist_col]}: ₹{d[rs_col]:,}" for d in per]
        if total:
            ev2.append(f"TOTAL: ₹{total[rs_col]:,}")
        record("Warranty leakage per distributor in ₹ (upper bound)", bool(per), ev2)
        return cols, rows
    record("Warranty leakage per distributor in ₹ (upper bound)", False, ["06_leakage did not run"])
    return None


def duplicates():
    banner("Day 8: duplicate rate against DATA_CARD.md (5% planted = 500 of 10,000 rows)")
    import duckdb
    con = duckdb.connect(str(W2 / "halden.duckdb"), read_only=True)
    q = lambda s: con.execute(s).fetchone()[0]  # noqa: E731
    rows = q("SELECT count(*) FROM stg_customers")
    truth = q("SELECT count(*) FROM stg_duplicate_pairs")
    con.execute("""CREATE TEMP TABLE _eval AS
        SELECT t.*, m.decision FROM stg_duplicate_pairs t LEFT JOIN cln_customer_merge m
          ON least(m.customer_id, m.master_id) = least(t.original_customer_id, t.duplicate_customer_id)
         AND greatest(m.customer_id, m.master_id) = greatest(t.original_customer_id, t.duplicate_customer_id)""")
    auto = q("SELECT count(*) FROM cln_customer_merge WHERE decision = 'auto_merge'")
    review = q("SELECT count(*) FROM cln_customer_merge WHERE decision = 'review'")
    tp_auto = q("SELECT count(*) FROM _eval WHERE decision = 'auto_merge'")
    tp_ar = q("SELECT count(*) FROM _eval WHERE decision IN ('auto_merge', 'review')")
    blocked = q("SELECT count(*) FROM _eval WHERE decision IS NULL")
    false_merges = q("SELECT count(*) FROM er_hard_negatives WHERE decision = 'auto_merge'")
    con.close()
    rate = 100 * tp_ar / rows
    # The DoD item is "measured against DATA_CARD.md": it passes when the measurement runs
    # against the answer key. Quality gaps are reported as open findings, not hidden.
    findings = []
    if tp_ar < truth:
        findings.append(f"open: {truth - tp_ar} planted duplicates not found (auto + review recall "
                        f"{100 * tp_ar / truth:.1f}%)")
    if false_merges:
        findings.append(f"open: {false_merges} of 20 hard negatives (different people, same phone) "
                        "auto-merged: ADR-004's stricter auto-merge rule (second matching field) is "
                        "not implemented yet; re-measure before a pilot")
    record("Duplicate rate measured against DATA_CARD.md", truth == 500 and blocked == 0, [
        f"planted: {truth} duplicate rows of {rows:,} ({100 * truth / rows:.2f}%)",
        f"found (auto_merge + review, true pairs): {tp_ar} = {rate:.2f}% of rows; blocking misses: {blocked}",
        f"auto_merge precision {tp_auto}/{auto}, recall {tp_auto}/{truth}; review queue {review}",
        f"false merges on the hard negatives: {false_merges}"] + findings,
           status=("PASS, open findings" if findings else None))


def adrs():
    banner("ADR-004 to ADR-007 committed")
    ev, ok = [], True
    tracked = subprocess.run(["git", "ls-files", "decisions"], cwd=REPO, capture_output=True, text=True)
    dirty = subprocess.run(["git", "status", "--porcelain", "decisions"], cwd=REPO, capture_output=True, text=True)
    in_git = tracked.returncode == 0
    if not in_git:
        reason = (tracked.stderr or "").strip().splitlines()[:1] or [f"exit {tracked.returncode}"]
        print(f"   git ls-files failed: {reason[0][:120]}")
    for n in (4, 5, 6, 7):
        files = sorted((REPO / "decisions").glob(f"ADR-00{n}-*.md"))
        if not files:
            ok = False
            ev.append(f"ADR-00{n}: missing")
            continue
        f = files[0]
        rel = str(f.relative_to(REPO))
        status = next((l for l in f.read_text().splitlines() if "Status" in l), "no status line").strip("* ")
        committed = in_git and rel in tracked.stdout.split() and rel not in dirty.stdout
        ok = ok and committed
        ev.append(f"{f.name}: {'committed' if committed else 'NOT committed' if in_git else 'exists'}"
                  f"; {status}")
    pending = [e for e in ev if "Proposed" in e or "proposal" in e]
    extra = [f"decision still open: {len(pending)} ADR(s) not Accepted"] if pending else []
    if not in_git:
        # Can't tell committed from not: say so instead of failing the item.
        ITEMS.append(("ADR-004 to ADR-007 committed", "NOT CHECKED (git unavailable)",
                      ev + extra + ["run `git ls-files decisions` and `git status decisions` by hand"]))
        print("\n   [NOT CHECKED (git unavailable)] ADR-004 to ADR-007 committed")
        return
    record("ADR-004 to ADR-007 committed", ok, ev + extra)


# --------------------------------------------------------------------------- report
def write_report(version, rbac, rls, rls_summary, named, pii_meas, pii, pii_summary, leak):
    iso_pass = count(rls, "passed") + count(pii, "passed")
    lines = [f"# Day 14: Definition of Done (isolation audit)", "",
             f"Run {dt.datetime.now().strftime('%Y-%m-%d %H:%M')} on Postgres {version} "
             f"by `week02-data/dod/run_dod.py`.", "",
             "| # | Item | Status |", "|---|---|---|"]
    for i, (item, status, _) in enumerate(ITEMS, 1):
        lines.append(f"| {i} | {item} | **{status}** |")
    lines += ["", "## Evidence", ""]
    for item, status, ev in ITEMS:
        lines += [f"### {item}: {status}", ""] + [f"- {e}" for e in ev] + [""]
    lines += ["## Test inventory", "",
              f"- Day 10 (permissions): {count(rbac, 'passed')} passed of {len(rbac)}",
              f"- Day 11 + Day 14 (isolation): {rls_summary}",
              f"- Day 12 (PII, masking, audit): {pii_summary}",
              f"- Isolation suite total (Day 11 + 14 + 12 passed): **{iso_pass}**", ""]
    (HERE / "DOD_REPORT.md").write_text("\n".join(lines))


def main():
    version = preflight()
    rbac = day10()
    rls, rls_summary, named = day11()
    pii_meas, pii, pii_summary = day12()

    iso_pass = count(rls, "passed") + count(pii, "passed")
    iso_fail = count(rls, "failed") + count(pii, "failed")
    skipped = count(rls, "skipped") + count(pii, "skipped")
    named_ok = all(v == "passed" for v in named.values())
    record("Isolation test suite: at least 30 tests pass, incl. pool-bleed and owner-bypass",
           iso_pass >= 30 and iso_fail == 0 and named_ok and skipped == 0,
           [f"passed: {iso_pass} (Day 11 + 14: {count(rls, 'passed')}, Day 12: {count(pii, 'passed')}); "
            f"failed: {iso_fail}; skipped: {skipped}; xfailed (kept as evidence): "
            f"{count(rls, 'xfailed') + count(pii, 'xfailed')}"]
           + [f"{k}: {v or 'not run'}" for k, v in named.items()]
           + (["skipped tests need APP_DB_PASSWORD in the environment"] if skipped else []))

    d, h, p = pii_meas["data"], pii_meas["hard"], pii_meas["planted"]
    record("PII-redaction recall measured against DATA_CARD.md", bool(d and h and p) and d[0] == "1.0000", [
        f"notes / planted phones: {p[0]} / {p[1]} (DATA_CARD: 19,540 / 1,563)" if p else "step 4 output not found",
        f"data: recall {d[0]}, precision {d[1]}" if d else "data result not found",
        f"hard set (25 hand-made notes): recall {h[0]}, precision {h[1]}: the limit the "
        "Day 12 one-pager discloses" if h else "hard-set result not found"])
    leak = marts()
    duplicates()
    adrs()
    record("3-minute recording for Halden's InfoSec head", False,
           ["manual: talk track in week02-data/dod/RECORDING_SCRIPT.md"], status="TODO (you)")

    write_report(version, rbac, rls, rls_summary, named, pii_meas, pii, pii_summary, leak)
    banner("Summary")
    for item, status, _ in ITEMS:
        print(f"   {status:<10} {item}")
    print("\n   written: week02-data/dod/DOD_REPORT.md")


if __name__ == "__main__":
    main()
