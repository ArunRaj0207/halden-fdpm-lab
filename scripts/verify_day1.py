"""Day 1 Hour 1: count injected defects independently and compare with DATA_CARD.md.

Every file is read as text (all_varchar) so nothing is silently "fixed" by type
inference, the same way Day 8's staging layer will work.
"""
import duckdb

con = duckdb.connect()
for t in ["customers", "warranty_registrations", "service_tickets", "ticket_events"]:
    con.execute(
        f"CREATE VIEW {t} AS SELECT * FROM read_csv('data/raw/{t}.csv', all_varchar=true, header=true)"
    )

CLEAN = "('new','assigned','visit_scheduled','in_progress','awaiting_part','resolved','closed','reopened')"

checks = {
    # 1. Duplicates: normalise phone to its last 10 digits, then rows minus distinct people.
    "duplicate customer rows (card: 500)": """
        SELECT COUNT(*) - COUNT(DISTINCT right(regexp_replace(phone, '[^0-9]', '', 'g'), 10))
        FROM customers""",
    # 2. Same count WITHOUT normalising: shows how much a naive query misses.
    "duplicates if you DON'T normalise phone": """
        SELECT COUNT(*) - COUNT(DISTINCT phone) FROM customers""",
    "null email (card: 300)": """
        SELECT COUNT(*) FROM customers WHERE email IS NULL OR trim(email) = ''""",
    "null serial_no (card: 480)": """
        SELECT COUNT(*) FROM warranty_registrations WHERE serial_no IS NULL OR trim(serial_no) = ''""",
    # 3. Date formats, classified by pattern.
    "purchase_date formats (card: 4,011 / 3,926 / 4,063)": """
        SELECT string_agg(fmt || ': ' || n, ' / ' ORDER BY fmt) FROM (
          SELECT CASE
            WHEN regexp_matches(purchase_date, '^\\d{2}/\\d{2}/\\d{4}$') THEN 'DD/MM/YYYY'
            WHEN regexp_matches(purchase_date, '^\\d{4}-\\d{2}-\\d{2}$') THEN 'YYYY-MM-DD'
            WHEN regexp_matches(purchase_date, '^\\d{2}-[A-Za-z]{3}-\\d{2}$') THEN 'DD-Mon-YY'
            ELSE 'OTHER' END AS fmt, COUNT(*) AS n
          FROM warranty_registrations GROUP BY 1)""",
    "ticket status not in clean vocabulary (card: 2,500)": f"""
        SELECT COUNT(*) FROM service_tickets WHERE status NOT IN {CLEAN}""",
    "closed_at before opened_at (card: 500)": """
        SELECT COUNT(*) FROM service_tickets
        WHERE CAST(closed_at AS TIMESTAMP) < CAST(opened_at AS TIMESTAMP)""",
    "tech_notes containing a phone (card: 1,563)": """
        SELECT COUNT(*) FROM service_tickets
        WHERE regexp_matches(tech_notes, '(\\+91[- ]?|0)?[6-9]\\d{4} ?\\d{5}')""",
    "event status values not clean (card: 10,652)": f"""
        SELECT COUNT(*) FILTER (WHERE from_status IS NOT NULL AND from_status NOT IN {CLEAN})
             + COUNT(*) FILTER (WHERE to_status NOT IN {CLEAN})
        FROM ticket_events""",
}

for name, sql in checks.items():
    print(f"{name:55} {con.execute(sql).fetchone()[0]}")
