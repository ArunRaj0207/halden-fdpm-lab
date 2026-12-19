"""Day 12: PII masking, redaction and audit on halden_rbac. One step per run.

    uv run --env-file .env python week02-data/pii/run_steps.py --step 0     # Day 11 FIXED state
    uv run --env-file .env python week02-data/pii/run_steps.py --step 1     # finance view + finance_ro
    ...                                                       --step 2..7
    uv run --env-file .env python week02-data/pii/run_steps.py --reset     # remove Day 12 objects

Every step first rebuilds, quietly, the state the earlier steps leave behind, so any step
can be rerun on its own. Attack and demo steps run inside one transaction that is rolled
back. Reads SUPABASE_DB_URL from the environment only (rbac/db.py) and never prints it.
"""
import argparse
import hashlib
import random
import subprocess
import sys
from collections import Counter, defaultdict

import piilib as P
from piilib import attempt, as_role

BAR = "=" * 78
VIEW = "halden_rbac.v_tickets_finance"


def banner(title):
    print(f"\n{BAR}\n{title}\n{BAR}", flush=True)


def show(label, value):
    print(f"   {label:<58} {value}")


def result(label, r):
    show(label, "OK (allowed)" if r["ok"] else f"BLOCKED  {r['error']}")


def one(conn, sql, params=None):
    return conn.execute(sql, params).fetchone()[0]


# --------------------------------------------------------------------------- state builder
STAGES = {
    0: lambda c: P.prerequisite(c),
    1: lambda c: (P.run_file(c, "10_finance_naive.sql"), P.run_file(c, "11_finance_fixed.sql")),
    2: lambda c: P.run_file(c, "12_keyed_token.sql"),
    3: lambda c: P.run_file(c, "20_redact_pii.sql"),
    5: lambda c: P.run_file(c, "30_audit.sql"),
}


def build_through(conn, step):
    """Rebuild, quietly, the state that steps 0..step leave behind."""
    for s in sorted(STAGES):
        if s <= step:
            STAGES[s](conn)
    if step >= 0:
        print(f"   (rebuilt the state of steps 0-{step} first)")


# --------------------------------------------------------------------------- steps
def step0(conn):
    banner("Step 0: prerequisite: drop Day 12 objects, re-apply the Day 11 FIXED state")
    P.prerequisite(conn)
    for t in ("customers", "service_tickets"):
        row = conn.execute("SELECT relrowsecurity, relforcerowsecurity, pg_get_userbyid(relowner) "
                           "FROM pg_class WHERE oid = %s::regclass", (f"halden_rbac.{t}",)).fetchone()
        show(f"{t}: RLS enabled / forced / owner", f"{row[0]} / {row[1]} / {row[2]}")
    pols = conn.execute("SELECT tablename, policyname, qual IS NOT NULL, with_check IS NOT NULL "
                        "FROM pg_policies WHERE schemaname='halden_rbac' ORDER BY 1").fetchall()
    for p in pols:
        show(f"policy {p[1]} on {p[0]}: USING / WITH CHECK", f"{p[2]} / {p[3]}")
    as_role(conn, "app_user", P.TENANT_A)
    show(f"app_user as {P.TENANT_A}: distributors visible in customers",
         one(conn, "SELECT string_agg(DISTINCT distributor_id, ',') FROM halden_rbac.customers"))
    as_role(conn, None)


def step1(conn):
    banner("Step 1: finance view, finance_ro, all-distributors policy")
    P.prerequisite(conn)
    print("\n-- 1a. As specified: WITH (security_invoker = true), finance_ro has the view only")
    P.run_file(conn, "10_finance_naive.sql")
    as_role(conn, "finance_ro")
    with attempt(conn) as r:
        conn.execute(f"SELECT count(*) FROM {VIEW}").fetchone()
    result("finance_ro: SELECT count(*) FROM v_tickets_finance", r)
    as_role(conn, None)
    print("   -> security_invoker checks base tables as the reader. Granting finance_ro SELECT on\n"
          "      customers/service_tickets would 'fix' it and hand finance_ro raw phone, email, notes.")

    print("\n-- 1b. Fix: view owned by finance_view_owner (NOLOGIN, NOBYPASSRLS, owns no tables)")
    P.run_file(conn, "11_finance_fixed.sql")
    attrs = conn.execute("SELECT rolcanlogin, rolbypassrls, rolsuper FROM pg_roles "
                         "WHERE rolname='finance_view_owner'").fetchone()
    owned = one(conn, "SELECT count(*) FROM pg_class WHERE relowner = 'finance_view_owner'::regrole "
                      "AND relkind IN ('r','p')")
    show("finance_view_owner: login / bypassrls / superuser / tables owned",
         f"{attrs[0]} / {attrs[1]} / {attrs[2]} / {owned}")
    show("finance_view_owner may read service_tickets.tech_notes?",
         one(conn, "SELECT has_column_privilege('finance_view_owner', 'halden_rbac.service_tickets', "
                   "'tech_notes', 'SELECT')"))
    show("finance_view_owner may UPDATE service_tickets?",
         one(conn, "SELECT has_table_privilege('finance_view_owner', 'halden_rbac.service_tickets', 'UPDATE')"))

    as_role(conn, "finance_ro")       # note: no app.distributor_id set at all
    rows, dists = conn.execute(f"SELECT count(*), count(DISTINCT distributor_id) FROM {VIEW}").fetchone()
    show("finance_ro: rows / distributors visible in the view", f"{rows:,} / {dists}")
    sample = conn.execute(f"SELECT ticket_id, distributor_id, phone_last4, left(email_token, 16) "
                          f"FROM {VIEW} ORDER BY ticket_id LIMIT 3").fetchall()
    for s in sample:
        show("   sample", f"{s[0]}  {s[1]}  {s[2]}  {s[3]}...")
    bad = one(conn, f"SELECT count(*) FROM {VIEW} WHERE phone_last4 !~ '^\\*{{6}}[0-9]{{4}}$'")
    show("rows whose phone is not '******' + 4 digits", bad)
    tests = [("finance_ro: SELECT * FROM customers", "SELECT * FROM halden_rbac.customers LIMIT 1"),
             ("finance_ro: SELECT tech_notes FROM service_tickets",
              "SELECT tech_notes FROM halden_rbac.service_tickets LIMIT 1"),
             ("finance_ro: SELECT tech_notes FROM v_tickets_finance", f"SELECT tech_notes FROM {VIEW} LIMIT 1")]
    for label, sql in tests:
        with attempt(conn) as r:
            conn.execute(sql).fetchall()
        result(label, r)
    as_role(conn, "app_user", P.TENANT_A)
    with attempt(conn) as r:
        conn.execute(f"SELECT 1 FROM {VIEW} LIMIT 1").fetchall()
    result(f"app_user ({P.TENANT_A}): SELECT FROM v_tickets_finance", r)
    show(f"app_user ({P.TENANT_A}): distributors in customers (Day 11 unchanged)",
         one(conn, "SELECT string_agg(DISTINCT distributor_id, ',') FROM halden_rbac.customers"))
    as_role(conn, None)


def hash_attack(conn, label):
    """The attacker holds a list of customer emails (a leak, a marketing list, a CRM export)
    and hashes it offline with plain SHA-256, the obvious guess for an unkeyed token."""
    emails = [e for (e,) in conn.execute("SELECT DISTINCT lower(email) FROM halden_rbac.customers "
                                         "WHERE email IS NOT NULL").fetchall()]
    rainbow = {hashlib.sha256(e.encode()).hexdigest(): e for e in emails}
    as_role(conn, "finance_ro")
    codes = conn.execute(f"SELECT ticket_id, email_token FROM {VIEW}").fetchall()
    as_role(conn, None)
    hit = [(t, rainbow[c]) for t, c in codes if c in rainbow]
    with_code = sum(1 for _, c in codes if c)
    print(f"\n-- {label}")
    show("attacker's email list (distinct, lower-cased)", f"{len(emails):,}")
    show("finance rows with an email token", f"{with_code:,} of {len(codes):,}")
    show("finance rows re-identified by sha256(email)",
         f"{len(hit):,} ({100 * len(hit) / max(with_code, 1):.2f}% of rows with a token)")
    show("distinct email addresses re-identified", f"{len({e for _, e in hit}):,}")
    for t, e in hit[:2]:
        show("   example", f"{t} -> {e}")
    return len(hit)


def step2(conn):
    banner("Step 2: hash attack: plain SHA-256 vs keyed HMAC-SHA256")
    build_through(conn, 1)
    before = hash_attack(conn, "2a. email_token = sha256(lower(email))  [unkeyed]")
    P.run_file(conn, "12_keyed_token.sql")
    after = hash_attack(conn, "2b. email_token = hmac_sha256(lower(email), key)  [key in halden_private]")
    show("key length in bytes (value never printed)",
         one(conn, "SELECT length(key) FROM halden_private.pii_keys WHERE key_name='email_v1'"))
    as_role(conn, "finance_ro")
    for label, sql in [("finance_ro: SELECT key FROM halden_private.pii_keys",
                        "SELECT key FROM halden_private.pii_keys")]:
        with attempt(conn) as r:
            conn.execute(sql).fetchall()
        result(label, r)
    rows = one(conn, f"SELECT count(DISTINCT email_token) FROM {VIEW}")
    as_role(conn, None)
    show("distinct tokens in the view (finance can still group by customer)", f"{rows:,}")
    show("re-identified: before -> after", f"{before:,} -> {after:,}")
    print("   Key lives in halden_private.pii_keys, generated in-database by gen_random_bytes(32):\n"
          "   not in the repo, not in .env, never printed. finance_view_owner reads it (the view runs\n"
          "   with its rights); finance_ro and app_user have no USAGE on halden_private. On Supabase,\n"
          "   Vault (vault.decrypted_secrets) is the stronger home. The admin role can always read it.")


def step3(conn):
    banner("Step 3: redact_pii(text)")
    build_through(conn, 2)
    P.run_file(conn, "20_redact_pii.sql")
    examples = ["call 9876543210 before visit", "call +91-9876543210 before visit",
                "call +91 98765 43210 before visit", "call 09876543210 before visit", "call +919876543210 before visit",
                "call 98765 43210 before visit", "mail ramesh.k92@gmail.com pe bheja",
                "aadhaar 2345 6789 0123 dikhaya", "aadhaar 234567890123 dikhaya",
                "estimate diya Rs 3800 for PCB, voltage 180V", None]
    for e in examples:
        show(repr(e)[:58], one(conn, "SELECT halden_rbac.redact_pii(%s)", (e,)))


def step4(conn):
    banner("Step 4: measure redact_pii: (a) planted phones in the data, (b) hard set")
    build_through(conn, 3)
    if not P.ANSWER_KEY.exists():
        print("   building the answer key (re-runs data/generate.py with seed 42, no regex) ...")
        subprocess.run([sys.executable, str(P.HERE / "build_answer_key.py")], check=True)
    key = P.load_answer_key()
    rows = conn.execute("SELECT ticket_id, tech_notes, halden_rbac.redact_pii(tech_notes) "
                        "FROM halden_rbac.service_tickets WHERE coalesce(tech_notes, '') <> ''").fetchall()
    print("\n-- 4a. Data. Ground truth: data/raw/note_phone_key.csv, the exact string the generator")
    print("        planted in each note, recorded while re-running generate.py (seed 42); the")
    print("        regenerated CSV is byte-identical to data/raw. No regex is involved.")
    show("non-null notes / notes with a planted phone", f"{len(rows):,} / {len(key):,}")
    missing = [t for t, n, _ in rows if t in key and key[t] not in n]
    show("planted string present in its Postgres note (sanity)", f"{len(key) - len(missing):,} of {len(key):,}")

    tp = fn = 0
    fp_tokens, fp_notes, misses = 0, [], []
    clean_with_digits = []
    for t, note, out in rows:
        if t in key:
            expected = note.replace(key[t], "[PHONE]", 1)
            if out == expected:
                tp += 1
            else:
                fn += 1
                misses.append((t, note, out))
        else:
            n = sum(out.count(p) for p in P.PLACEHOLDERS)
            if n:
                fp_tokens += n
                fp_notes.append((t, note, out))
            elif any(ch.isdigit() for ch in note):
                clean_with_digits.append(note)
    recall = tp / len(key)
    precision = tp / (tp + fp_tokens) if tp + fp_tokens else 0.0
    show("recall: planted phone replaced by [PHONE], rest of note intact", f"{tp:,}/{len(key):,} = {recall:.4f}")
    show("precision: correct redactions / all redactions", f"{tp:,}/{tp + fp_tokens:,} = {precision:.4f}")
    show("redactions in notes with NO planted phone", f"{fp_tokens} in {len(fp_notes)} notes")
    for t, n, o in misses[:5]:
        show("   MISS", f"{t}: {n!r} -> {o!r}")
    if fp_notes:
        for t, n, o in fp_notes[:10]:
            show("   FALSE POSITIVE", f"{t}: {n!r} -> {o!r}")
    else:
        print(f"   No false positives to show. Instead, 10 of the {len(clean_with_digits):,} notes without a")
        print("   planted phone that contain digits and were (correctly) left alone:")
        rnd = random.Random(12)
        for n in rnd.sample(sorted(set(clean_with_digits)), min(10, len(set(clean_with_digits)))):
            print(f"      {n}")
    print("   Caveat: the generator's notes come from 30 templates whose only numbers are days,\n"
          "   volts, hours and rupee amounts (<= 4 digits), so precision here is easy. 4b is the test.")

    print("\n-- 4b. Hard set: week02-data/pii/tests/hard_set.csv (25 hand-written notes)")
    hard = P.load_hard_set()
    by_cat = defaultdict(lambda: [0, 0, 0, 0, 0])   # n, exact, tp, fp, fn
    TP = FP = FN = 0
    for h in hard:
        out = one(conn, "SELECT halden_rbac.redact_pii(%s)", (h["input"],))
        tp_, fp_, fn_ = P.score_tokens(out, h["expected_output"])
        c = by_cat[h["category"]]
        c[0] += 1
        c[1] += out == h["expected_output"]
        c[2] += tp_; c[3] += fp_; c[4] += fn_
        TP += tp_; FP += fp_; FN += fn_
        mark = "ok  " if out == h["expected_output"] else "FAIL"
        print(f"   {mark} {h['id']} {h['category']:<20} {out}")
    print(f"\n   {'category':<22}{'notes':>6}{'exact':>7}{'TP':>5}{'FP':>5}{'FN':>5}")
    for cat, (n, ex, a, b, c) in by_cat.items():
        print(f"   {cat:<22}{n:>6}{ex:>7}{a:>5}{b:>5}{c:>5}")
    exact = sum(v[1] for v in by_cat.values())
    show("hard set exact-match notes", f"{exact}/{len(hard)}")
    show("hard set placeholder recall TP/(TP+FN)", f"{TP}/{TP + FN} = {TP / (TP + FN):.4f}")
    show("hard set placeholder precision TP/(TP+FP)",
         f"{TP}/{TP + FP} = {TP / (TP + FP):.4f}" if TP + FP else "n/a")
    print("\n   Summary            recall    precision")
    print(f"   data (1,563)       {recall:.4f}    {precision:.4f}")
    print(f"   hard set (25)      {TP / (TP + FN):.4f}    {TP / (TP + FP):.4f}")


def audit_rows(conn, since_id):
    return conn.execute("SELECT id, actor, action, table_name, "
                        "old_row->>'ticket_id', new_row->>'ticket_id', "
                        "old_row->>'status', new_row->>'status' "
                        "FROM halden_rbac.audit_log WHERE id > %s ORDER BY id", (since_id,)).fetchall()


def max_id(conn):
    return one(conn, "SELECT coalesce(max(id), 0) FROM halden_rbac.audit_log")


def ticket_of(conn, tenant):
    return one(conn, "SELECT ticket_id FROM halden_rbac.service_tickets WHERE distributor_id = %s "
                     "ORDER BY ticket_id LIMIT 1", (tenant,))


def step5(conn):
    banner("Step 5: audit_log + trigger on service_tickets")
    build_through(conn, 3)
    P.run_file(conn, "30_audit.sql")
    conn.autocommit = False
    try:
        t = ticket_of(conn, P.TENANT_A)
        planted = one(conn, "SELECT ticket_id FROM halden_rbac.service_tickets WHERE distributor_id=%s "
                            "AND tech_notes ~ '[0-9]{10}' ORDER BY ticket_id LIMIT 1", (P.TENANT_A,))
        cust = one(conn, "SELECT customer_id FROM halden_rbac.customers WHERE distributor_id=%s LIMIT 1",
                   (P.TENANT_A,))
        start = max_id(conn)
        as_role(conn, "app_user", P.TENANT_A, user_id="U-TECH-0042")
        conn.execute("UPDATE halden_rbac.service_tickets SET status='in_progress' WHERE ticket_id=%s", (t,))
        conn.execute("INSERT INTO halden_rbac.service_tickets (ticket_id, customer_id, distributor_id, "
                     "status, opened_at) VALUES ('TKT-D12-DEMO', %s, %s, 'new', now())", (cust, P.TENANT_A))
        as_role(conn, "app_user", P.TENANT_A)          # no app.user_id this time
        conn.execute("UPDATE halden_rbac.service_tickets SET status='assigned' WHERE ticket_id=%s", (t,))
        as_role(conn, "halden_owner", P.TENANT_A)         # no DELETE grant for app_user; FORCE RLS applies to the owner too
        conn.execute("DELETE FROM halden_rbac.service_tickets WHERE ticket_id='TKT-D12-DEMO'")
        as_role(conn, "app_user", P.TENANT_A, user_id="U-TECH-0042")
        conn.execute("UPDATE halden_rbac.service_tickets SET status=status WHERE ticket_id=%s", (planted,))
        as_role(conn, None)
        print(f"   {'id':>4} {'actor':<12} {'action':<7} {'table':<28} {'old ticket/status':<26} new ticket/status")
        for r in audit_rows(conn, start):
            print(f"   {r[0]:>4} {r[1]:<12} {r[2]:<7} {r[3]:<28} {str(r[4]) + '/' + str(r[6]):<26} {r[5]}/{r[7]}")
        leak = one(conn, "SELECT count(*) FROM halden_rbac.audit_log WHERE id > %s AND "
                         "new_row->>'tech_notes' IS DISTINCT FROM halden_rbac.redact_pii(new_row->>'tech_notes')",
                   (start,))
        show("audit rows whose stored tech_notes still contain PII", leak)
        raw = one(conn, "SELECT count(*) FROM halden_rbac.audit_log a JOIN halden_rbac.service_tickets t "
                        "ON t.ticket_id = a.new_row->>'ticket_id' WHERE a.id > %s "
                        "AND t.tech_notes IS DISTINCT FROM a.new_row->>'tech_notes'", (start,))
        show("audit rows whose tech_notes differ from the live row (redacted)", raw)
        print("   -> audit_row() stores tech_notes through redact_pii(), so the audit log does not\n"
              "      become a second store of the phones in the notes (same recall limits as step 4).")
        for role in ("app_user", "finance_ro"):
            show(f"{role} may SELECT audit_log?",
                 one(conn, "SELECT has_table_privilege(%s, 'halden_rbac.audit_log', 'SELECT')", (role,)))
    finally:
        conn.rollback()
        conn.autocommit = True
        as_role(conn, None)
    show("after ROLLBACK: audit rows / ticket TKT-D12-DEMO",
         f"{one(conn, 'SELECT count(*) FROM halden_rbac.audit_log')} / "
         f"{one(conn, 'SELECT count(*) FROM halden_rbac.service_tickets WHERE ticket_id = %s', ('TKT-D12-DEMO',))}")


def step6(conn):
    banner("Step 6: attacks on the audit trail (everything rolled back)")
    build_through(conn, 5)
    conn.autocommit = False
    try:
        t = ticket_of(conn, P.TENANT_A)
        as_role(conn, "app_user", P.TENANT_A, user_id="U-TECH-0042")
        conn.execute("UPDATE halden_rbac.service_tickets SET status='in_progress' WHERE ticket_id=%s", (t,))
        as_role(conn, None)
        show("audit rows to attack", one(conn, "SELECT count(*) FROM halden_rbac.audit_log"))

        print("\n-- app_user tries to rewrite history")
        as_role(conn, "app_user", P.TENANT_A, user_id="U-TECH-0042")
        for label, sql in [("DELETE FROM audit_log", "DELETE FROM halden_rbac.audit_log"),
                           ("UPDATE audit_log SET actor='someone_else'",
                            "UPDATE halden_rbac.audit_log SET actor='someone_else'"),
                           ("TRUNCATE audit_log", "TRUNCATE halden_rbac.audit_log"),
                           ("INSERT a forged audit row",
                            "INSERT INTO halden_rbac.audit_log (actor, action, table_name) "
                            "VALUES ('U-ADMIN', 'UPDATE', 'halden_rbac.service_tickets')"),
                           ("call audit_row() directly", "SELECT halden_rbac.audit_row()"),
                           ("ALTER TABLE service_tickets DISABLE TRIGGER",
                            "ALTER TABLE halden_rbac.service_tickets DISABLE TRIGGER audit_service_tickets")]:
            with attempt(conn) as r:
                conn.execute(sql)
            result(f"app_user: {label}", r)
        as_role(conn, None)
        show("audit rows after app_user's attempts", one(conn, "SELECT count(*) FROM halden_rbac.audit_log"))

        print("\n-- actor: why session_user and not current_user")
        start = max_id(conn)
        as_role(conn, "app_user", P.TENANT_A)            # app.user_id NOT set
        who = conn.execute("SELECT current_setting('app.user_id', true), session_user, current_user").fetchone()
        show("outside the trigger: app.user_id / session_user / current_user",
             f"{who[0]!r} / {who[1]} / {who[2]}")
        conn.execute("UPDATE halden_rbac.service_tickets SET status='assigned' WHERE ticket_id=%s", (t,))
        as_role(conn, None)
        show("actor recorded with coalesce(app.user_id, session_user)", audit_rows(conn, start)[0][1])
        with attempt(conn) as r:       # temporarily swap the fallback to current_user, then undo
            fn = one(conn, "SELECT pg_get_functiondef('halden_rbac.audit_row()'::regprocedure)")
            conn.execute(fn.replace("session_user::text", "current_user::text"))  # owner stays audit_owner
            s2 = max_id(conn)
            as_role(conn, "app_user", P.TENANT_A)
            conn.execute("UPDATE halden_rbac.service_tickets SET status='visit_scheduled' WHERE ticket_id=%s", (t,))
            as_role(conn, None)
            show("actor recorded with coalesce(app.user_id, current_user)", audit_rows(conn, s2)[0][1])
            raise P.psycopg.Rollback()     # undo the swap
        print("   -> inside SECURITY DEFINER, current_user is the function owner (audit_owner) for\n"
              "      every caller. session_user is the LOGIN role. In this harness that is the admin\n"
              "      role (we SET ROLE app_user); in production app_user should be the login role,\n"
              "      and every request should SET LOCAL app.user_id.")

        print("\n-- (a) connecting role: DISABLE TRIGGER, update a ticket, ENABLE TRIGGER")
        before = one(conn, "SELECT count(*) FROM halden_rbac.audit_log")
        conn.execute("ALTER TABLE halden_rbac.service_tickets DISABLE TRIGGER audit_service_tickets")
        conn.execute("UPDATE halden_rbac.service_tickets SET status='closed' WHERE ticket_id=%s", (t,))
        conn.execute("ALTER TABLE halden_rbac.service_tickets ENABLE TRIGGER audit_service_tickets")
        after = one(conn, "SELECT count(*) FROM halden_rbac.audit_log")
        show("audit rows before / after", f"{before} / {after}")
        show("logged?", "NO. The update and the ALTER TABLEs left no trace" if after == before else "yes")
        print("   -> anyone who owns (or is a member of the owner of) the table can switch auditing\n"
              "      off. Keep the table owner a NOLOGIN role nobody uses day to day, and catch ALTER\n"
              "      with an event trigger or server logs (log_statement='ddl' / pgaudit).")

        print("\n-- (b) connecting role: TRUNCATE service_tickets inside a transaction, then roll back")
        before = one(conn, "SELECT count(*) FROM halden_rbac.audit_log")
        with attempt(conn) as r:
            conn.execute("TRUNCATE halden_rbac.service_tickets")
            inside = one(conn, "SELECT count(*) FROM halden_rbac.service_tickets")
            logged = one(conn, "SELECT count(*) FROM halden_rbac.audit_log")
            show("inside: tickets left / audit rows (before was %d)" % before, f"{inside} / {logged}")
            raise P.psycopg.Rollback()
        if not r["ok"]:
            result("TRUNCATE", r)
        show("after rollback: tickets", f"{one(conn, 'SELECT count(*) FROM halden_rbac.service_tickets'):,}")
        print("   -> not logged: FOR EACH ROW triggers never fire on TRUNCATE. A FOR EACH STATEMENT\n"
              "      AFTER TRUNCATE trigger would log it, but an audit row written in the same\n"
              "      transaction disappears with the rollback. Attempts are only visible outside the\n"
              "      transaction: server logs, pgaudit.")

        print("\n-- (c) plain SELECT of a customer's phone")
        before = one(conn, "SELECT count(*) FROM halden_rbac.audit_log")
        as_role(conn, "app_user", P.TENANT_A, user_id="U-TECH-0042")
        phone = one(conn, "SELECT phone FROM halden_rbac.customers ORDER BY customer_id LIMIT 1")
        as_role(conn, None)
        after = one(conn, "SELECT count(*) FROM halden_rbac.audit_log")
        show("app_user read a phone ending", f"...{phone[-4:]}")
        show("audit rows before / after", f"{before} / {after}")
        print("   -> not logged: triggers cannot see reads. Read auditing needs pgaudit (Supabase\n"
              "      supports it) or routing PII reads through a function that logs.")
    finally:
        conn.rollback()
        conn.autocommit = True
        as_role(conn, None)
    show("after ROLLBACK: audit rows / tickets / trigger enabled",
         f"{one(conn, 'SELECT count(*) FROM halden_rbac.audit_log')} / "
         f"{one(conn, 'SELECT count(*) FROM halden_rbac.service_tickets'):,} / "
         f"{one(conn, 'SELECT tgenabled FROM pg_trigger WHERE tgname = %s', ('audit_service_tickets',))}")


def step7(conn):
    banner("Step 7: pytest week02-data/pii/tests (fixed state)")
    r = subprocess.run([sys.executable, "-m", "pytest", str(P.HERE / "tests"), "-v", "--tb=short",
                        "-p", "no:cacheprovider"])
    if r.returncode:
        sys.exit(r.returncode)


def reset(conn):
    banner("--reset: remove everything Day 12 created")
    P.full_reset(conn)
    checks = {
        "roles finance_ro / finance_view_owner / audit_owner":
            "SELECT count(*) FROM pg_roles WHERE rolname IN ('finance_ro','finance_view_owner','audit_owner')",
        "schema halden_private": "SELECT count(*) FROM pg_namespace WHERE nspname = 'halden_private'",
        "view v_tickets_finance, table audit_log":
            "SELECT count(*) FROM pg_class WHERE oid IN (to_regclass('halden_rbac.v_tickets_finance'), "
            "to_regclass('halden_rbac.audit_log'))",
        "functions redact_pii / audit_row":
            "SELECT count(*) FROM pg_proc WHERE pronamespace = 'halden_rbac'::regnamespace "
            "AND proname IN ('redact_pii','audit_row')",
        "policies finance_all": "SELECT count(*) FROM pg_policies WHERE policyname = 'finance_all'",
        "trigger audit_service_tickets": "SELECT count(*) FROM pg_trigger WHERE tgname = 'audit_service_tickets'",
    }
    for label, sql in checks.items():
        show(f"left over: {label}", one(conn, sql))
    show("Day 11 kept: tenant_isolation policies",
         one(conn, "SELECT count(*) FROM pg_policies WHERE policyname = 'tenant_isolation'"))


STEPS = {0: step0, 1: step1, 2: step2, 3: step3, 4: step4, 5: step5, 6: step6, 7: step7}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--step", type=int, choices=sorted(STEPS))
    g.add_argument("--reset", action="store_true")
    args = ap.parse_args()
    if args.step == 7:
        return step7(None)
    conn = P.connect(autocommit=True)
    try:
        reset(conn) if args.reset else STEPS[args.step](conn)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
