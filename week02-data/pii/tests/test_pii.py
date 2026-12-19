"""Day 12 regression tests for the FIXED state: finance view, keyed token, redact_pii,
audit log. Each test runs in a transaction that is rolled back."""
import hashlib

import psycopg
import pytest

import piilib as P
from piilib import as_role

VIEW = "halden_rbac.v_tickets_finance"
A = P.TENANT_A


def one(db, sql, params=None):
    return db.execute(sql, params).fetchone()[0]


def denied(db, sql, params=None, exc=psycopg.errors.InsufficientPrivilege):
    with pytest.raises(exc):
        with db.transaction():
            db.execute(sql, params)


# ---------------------------------------------------------------- finance view
def test_finance_ro_cannot_select_customers(db):
    as_role(db, "finance_ro")
    denied(db, "SELECT phone FROM halden_rbac.customers")


def test_finance_ro_cannot_select_service_tickets_or_tech_notes(db):
    as_role(db, "finance_ro")
    denied(db, "SELECT tech_notes FROM halden_rbac.service_tickets")


def test_view_has_no_tech_notes_column(db):
    as_role(db, "finance_ro")
    denied(db, f"SELECT tech_notes FROM {VIEW}", exc=psycopg.errors.UndefinedColumn)


def test_finance_ro_sees_all_distributors_without_tenant_setting(db):
    as_role(db, "finance_ro")
    rows, dists = db.execute(f"SELECT count(*), count(DISTINCT distributor_id) FROM {VIEW}").fetchone()
    assert (rows, dists) == (25_000, 14)


def test_phone_is_last_four_digits_only(db):
    as_role(db, "finance_ro")
    assert one(db, f"SELECT count(*) FROM {VIEW} WHERE phone_last4 !~ '^\\*{{6}}[0-9]{{4}}$'") == 0
    as_role(db, None)
    mismatches = one(db, f"SELECT count(*) FROM {VIEW} v JOIN halden_rbac.service_tickets t USING (ticket_id) "
                         "JOIN halden_rbac.customers c ON c.customer_id = t.customer_id "
                         "WHERE right(v.phone_last4, 4) <> right(regexp_replace(c.phone, '\\D', '', 'g'), 4)")
    assert mismatches == 0


def test_finance_ro_cannot_read_audit_log(db):
    as_role(db, "finance_ro")
    denied(db, "SELECT * FROM halden_rbac.audit_log")


def test_app_user_cannot_read_finance_view(db):
    as_role(db, "app_user", A)
    denied(db, f"SELECT * FROM {VIEW}")


def test_view_owner_is_nologin_nobypassrls_and_owns_no_tables(db):
    row = db.execute("SELECT rolcanlogin, rolbypassrls, rolsuper FROM pg_roles "
                     "WHERE rolname = 'finance_view_owner'").fetchone()
    assert row == (False, False, False)
    assert one(db, "SELECT pg_get_userbyid(relowner) FROM pg_class WHERE oid = %s::regclass", (VIEW,)) \
        == "finance_view_owner"
    assert one(db, "SELECT count(*) FROM pg_class WHERE relowner = 'finance_view_owner'::regrole "
                   "AND relkind IN ('r', 'p')") == 0


def test_view_owner_cannot_read_tech_notes_or_write(db):
    assert one(db, "SELECT has_column_privilege('finance_view_owner', 'halden_rbac.service_tickets', "
                   "'tech_notes', 'SELECT')") is False
    for priv in ("INSERT", "UPDATE", "DELETE"):
        assert one(db, "SELECT has_table_privilege('finance_view_owner', 'halden_rbac.service_tickets', %s)",
                   (priv,)) is False


def test_finance_policy_does_not_widen_app_user(db):
    as_role(db, "app_user", A)
    assert one(db, "SELECT array_agg(DISTINCT distributor_id) FROM halden_rbac.customers") == [A]


# ---------------------------------------------------------------- keyed token
def test_plain_sha256_dictionary_matches_nothing(db):
    emails = [e for (e,) in db.execute("SELECT DISTINCT lower(email) FROM halden_rbac.customers "
                                       "WHERE email IS NOT NULL")]
    rainbow = {hashlib.sha256(e.encode()).hexdigest() for e in emails}
    as_role(db, "finance_ro")
    tokens = {t for (t,) in db.execute(f"SELECT email_token FROM {VIEW} WHERE email_token IS NOT NULL")}
    assert tokens and not (tokens & rainbow)


def test_finance_ro_and_app_user_cannot_read_key(db):
    for role in ("finance_ro", "app_user"):
        as_role(db, role, A if role == "app_user" else None)
        denied(db, "SELECT key FROM halden_private.pii_keys")


def test_token_is_one_per_email(db):
    as_role(db, None)
    n_emails = one(db, "SELECT count(DISTINCT lower(c.email)) FROM halden_rbac.service_tickets t "
                       "JOIN halden_rbac.customers c ON c.customer_id = t.customer_id WHERE c.email IS NOT NULL")
    as_role(db, "finance_ro")
    assert one(db, f"SELECT count(DISTINCT email_token) FROM {VIEW}") == n_emails


# ---------------------------------------------------------------- redact_pii
@pytest.mark.parametrize("phone", ["9876543210", "+91-9876543210", "+91 98765 43210",
                                   "+919876543210", "09876543210", "98765 43210"])
def test_redact_data_card_phone_formats(db, phone):
    assert one(db, "SELECT halden_rbac.redact_pii(%s)", (f"call {phone} before visit",)) \
        == "call [PHONE] before visit"


def test_redact_email_and_id(db):
    assert one(db, "SELECT halden_rbac.redact_pii(%s)",
               ("mail ramesh.k92@gmail.com, aadhaar 2345 6789 0123",)) == "mail [EMAIL], aadhaar [ID]"


def test_redact_leaves_short_numbers_and_null(db):
    note = "estimate diya Rs 3800 for PCB, voltage 180V, visit after 7 days"
    assert one(db, "SELECT halden_rbac.redact_pii(%s)", (note,)) == note
    assert one(db, "SELECT halden_rbac.redact_pii(NULL)") is None


@pytest.mark.skipif(not P.ANSWER_KEY.exists(), reason="run build_answer_key.py first")
def test_redact_recall_and_precision_on_planted_notes(db):
    key = P.load_answer_key()
    tp = fp = 0
    for t, note, out in db.execute("SELECT ticket_id, tech_notes, halden_rbac.redact_pii(tech_notes) "
                                   "FROM halden_rbac.service_tickets WHERE coalesce(tech_notes, '') <> ''"):
        if t in key:
            tp += out == note.replace(key[t], "[PHONE]", 1)
        else:
            fp += sum(out.count(p) for p in P.PLACEHOLDERS)
    assert (tp, fp) == (len(key), 0)


# ---------------------------------------------------------------- audit
def _latest(db):
    return db.execute("SELECT actor, action, table_name, old_row, new_row FROM halden_rbac.audit_log "
                      "ORDER BY id DESC LIMIT 1").fetchone()


def _ticket(db, tenant=A):
    return one(db, "SELECT ticket_id FROM halden_rbac.service_tickets WHERE distributor_id = %s "
                   "ORDER BY ticket_id LIMIT 1", (tenant,))


def test_update_logged_with_actor_from_app_user_id(db):
    t = _ticket(db)
    as_role(db, "app_user", A, user_id="U-TECH-0042")
    db.execute("UPDATE halden_rbac.service_tickets SET status = 'in_progress' WHERE ticket_id = %s", (t,))
    as_role(db, None)
    actor, action, table, old, new = _latest(db)
    assert (actor, action, table) == ("U-TECH-0042", "UPDATE", "halden_rbac.service_tickets")
    assert old["ticket_id"] == new["ticket_id"] == t and new["status"] == "in_progress"


def test_insert_and_delete_logged_with_null_sides(db):
    cust = one(db, "SELECT customer_id FROM halden_rbac.customers WHERE distributor_id = %s LIMIT 1", (A,))
    as_role(db, "app_user", A, user_id="U-TECH-0042")
    db.execute("INSERT INTO halden_rbac.service_tickets (ticket_id, customer_id, distributor_id, status, "
               "opened_at) VALUES ('TKT-TEST', %s, %s, 'new', now())", (cust, A))
    as_role(db, None)
    _, action, _, old, new = _latest(db)
    assert action == "INSERT" and old is None and new["ticket_id"] == "TKT-TEST"
    as_role(db, "halden_owner", A)          # FORCE RLS: the owner needs a tenant too
    db.execute("DELETE FROM halden_rbac.service_tickets WHERE ticket_id = 'TKT-TEST'")
    as_role(db, None)
    _, action, _, old, new = _latest(db)
    assert action == "DELETE" and new is None and old["ticket_id"] == "TKT-TEST"


def test_actor_falls_back_to_session_user_not_definer(db):
    login = one(db, "SELECT session_user")
    as_role(db, "app_user", A)                                   # app.user_id empty
    db.execute("UPDATE halden_rbac.service_tickets SET status = status WHERE ticket_id = %s", (_ticket(db),))
    as_role(db, None)
    assert _latest(db)[0] == login != "audit_owner"


@pytest.mark.parametrize("sql", [
    "DELETE FROM halden_rbac.audit_log",
    "UPDATE halden_rbac.audit_log SET actor = 'someone_else'",
    "TRUNCATE halden_rbac.audit_log",
    "INSERT INTO halden_rbac.audit_log (actor, action, table_name) VALUES ('U-ADMIN', 'UPDATE', 'x')",
])
def test_app_user_cannot_tamper_with_audit_log(db, sql):
    as_role(db, "app_user", A, user_id="U-TECH-0042")
    db.execute("UPDATE halden_rbac.service_tickets SET status = status WHERE ticket_id = %s", (_ticket(db),))
    denied(db, sql)


def test_app_user_cannot_disable_audit_trigger(db):
    as_role(db, "app_user", A)
    denied(db, "ALTER TABLE halden_rbac.service_tickets DISABLE TRIGGER audit_service_tickets")


def test_audit_log_owned_by_dedicated_role(db):
    assert one(db, "SELECT pg_get_userbyid(relowner) FROM pg_class "
                   "WHERE oid = 'halden_rbac.audit_log'::regclass") == "audit_owner"
    assert one(db, "SELECT rolcanlogin OR rolbypassrls FROM pg_roles WHERE rolname = 'audit_owner'") is False


def test_audit_log_stores_redacted_tech_notes(db):
    t = one(db, "SELECT ticket_id FROM halden_rbac.service_tickets WHERE distributor_id = %s "
                "AND tech_notes <> halden_rbac.redact_pii(tech_notes) ORDER BY ticket_id LIMIT 1", (A,))
    raw = one(db, "SELECT tech_notes FROM halden_rbac.service_tickets WHERE ticket_id = %s", (t,))
    as_role(db, "app_user", A, user_id="U-TECH-0042")
    db.execute("UPDATE halden_rbac.service_tickets SET status = status WHERE ticket_id = %s", (t,))
    as_role(db, None)
    _, _, _, old, new = _latest(db)
    expected = one(db, "SELECT halden_rbac.redact_pii(%s)", (raw,))
    assert old["tech_notes"] == new["tech_notes"] == expected != raw
    assert "[PHONE]" in new["tech_notes"]
