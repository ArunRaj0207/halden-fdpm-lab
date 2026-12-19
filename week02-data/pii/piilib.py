"""Shared setup for the Day 12 harness and tests.

Connection rules come from rbac/db.py: SUPABASE_DB_URL from the environment only, never
printed. Day 11's rlslib supplies the FIXED RLS state that Day 12 builds on.
"""
import csv
import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "rls"))
import rlslib  # noqa: E402
from rlslib import connect  # noqa: E402,F401

SQL = HERE / "sql"
ANSWER_KEY = REPO / "data" / "raw" / "note_phone_key.csv"   # gitignored, rebuilt by build_answer_key.py
HARD_SET = HERE / "tests" / "hard_set.csv"
TENANT_A, TENANT_B = rlslib.TENANT_A, rlslib.TENANT_B


def run_file(conn, name):
    conn.execute((SQL / name).read_text())


def pii_reset(conn):
    run_file(conn, "00_reset.sql")


def prerequisite(conn):
    """Day 12 prerequisite: drop Day 12 objects, then re-apply the Day 11 FIXED state."""
    pii_reset(conn)
    rlslib.fixed_state(conn)


def fixed_state(conn):
    """The state test_pii.py pins (needs an autocommit connection)."""
    prerequisite(conn)
    for name in ("10_finance_naive.sql", "11_finance_fixed.sql", "12_keyed_token.sql",
                 "20_redact_pii.sql", "30_audit.sql"):
        run_file(conn, name)


def full_reset(conn):
    """--reset: Day 12 objects only. Day 11 state is left exactly as step 0 built it."""
    pii_reset(conn)


def as_role(conn, role, tenant=None, user_id=None):
    """Session-level role + settings, harness only (requests use SET LOCAL / set_config(..., true))."""
    conn.execute("RESET ROLE")
    conn.execute("SELECT set_config('app.distributor_id', %s, false)", (tenant or "",))
    conn.execute("SELECT set_config('app.user_id', %s, false)", (user_id or "",))
    if role:
        conn.execute(f"SET ROLE {role}")


@contextmanager
def attempt(conn):
    """Run statements in a savepoint; yields a dict that records the error, if any."""
    out = {"ok": True, "error": None, "sqlstate": None}
    try:
        with conn.transaction():
            yield out
    except psycopg.Error as e:
        out.update(ok=False, error=f"{type(e).__name__}: {str(e).splitlines()[0]}",
                   sqlstate=e.sqlstate)


def load_answer_key():
    with ANSWER_KEY.open(newline="", encoding="utf-8") as f:
        return {r["ticket_id"]: r["planted_phone"] for r in csv.DictReader(f)}


def load_hard_set():
    with HARD_SET.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


PLACEHOLDERS = ("[PHONE]", "[EMAIL]", "[ID]")


def score_tokens(output, expected):
    """Placeholder-level TP/FP/FN for one note, by placeholder type."""
    tp = fp = fn = 0
    for p in PLACEHOLDERS:
        o, e = output.count(p), expected.count(p)
        tp += min(o, e)
        fp += max(o - e, 0)
        fn += max(e - o, 0)
    return tp, fp, fn
