"""Shared by the Day 14.6 discovery scripts: paths, the ticket view, and the in-warranty rule."""

from __future__ import annotations

from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent
DB = HERE.parent / "week02-data" / "halden.duckdb"
AUDIT_MD = HERE / "DATA_AUDIT.md"
ROUND1 = HERE / "labels_round1.csv"
ROUND2 = HERE / "labels_round2.csv"

# data_audit.py rewrites everything above this line; agreement.py appends below it.
AGREEMENT_MARKER = "<!-- agreement results below: written by agreement.py, kept by data_audit.py -->"

LABELS = ("covered", "not_covered", "partial", "needs_human_review")

# In warranty: opened on or before the expiry date (purchase_date + warranty_months), Arun's rule D2.
# week02-data/marts/06_leakage.sql differs: it compares with midnight, so it counts tickets opened
# during the expiry date as out. DATA_AUDIT.md reports how many tickets that affects.
#
# reached_diagnosis: the coverage decision is made after the technician's diagnosis, so it needs
# an in_progress, awaiting_part or resolved event, and the ticket must not be a cancel.
TICKET_VIEW = """
CREATE TEMP VIEW tickets AS
WITH ev AS (
    SELECT ticket_id,
           bool_or(to_status IN ('in_progress', 'awaiting_part', 'resolved')) AS has_diagnosis
    FROM cln_ticket_events
    GROUP BY ticket_id
)
SELECT t.ticket_id, t.customer_id, t.registration_id, t.status_raw, t.status, t.opened_at,
       t.issue_category, t.tech_notes,
       r.registration_id AS matched_registration_id, r.customer_id AS registration_customer_id,
       r.serial_no, r.purchase_date, r.sku, p.category, p.warranty_months,
       r.purchase_date + to_months(p.warranty_months)                      AS warranty_end,
       t.opened_at::DATE <= (r.purchase_date + to_months(p.warranty_months))::DATE AS in_warranty,
       date_diff('day', t.opened_at::DATE,
                 (r.purchase_date + to_months(p.warranty_months))::DATE)   AS days_to_expiry,
       coalesce(ev.has_diagnosis, false) AND t.close_reason IS NULL        AS reached_diagnosis
FROM cln_service_tickets t
LEFT JOIN cln_warranty_registrations r ON r.registration_id = t.registration_id
LEFT JOIN cln_products p ON p.sku = r.sku
LEFT JOIN ev ON ev.ticket_id = t.ticket_id
"""


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(DB), read_only=True)
    con.execute(TICKET_VIEW)
    n_view, n_table = con.execute(
        "SELECT (SELECT count(*) FROM tickets), (SELECT count(*) FROM cln_service_tickets)"
    ).fetchall()[0]
    assert n_view == n_table, f"joins changed the ticket count: {n_view} vs {n_table}"
    return con
