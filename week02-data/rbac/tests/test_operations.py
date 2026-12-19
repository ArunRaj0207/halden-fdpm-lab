"""Grant operations and the two planted bugs. Every test runs in a rolled-back transaction."""
from datetime import datetime, timedelta, timezone

SOUTH_TICKET = "TKT000399"   # DIST05, South
WEST_TICKET = "TKT000127"    # DIST12, West


# --- Bug A: transfer_region must REPLACE the grant -------------------------------------
def test_transfer_south_to_west_revokes_south(db, can):
    assert can("ravi_rm_south", "read", "ticket", SOUTH_TICKET), "precondition: Ravi reads South"
    db.execute("SELECT halden_rbac.transfer_region('ravi_rm_south', 'South', 'West')")
    assert can("ravi_rm_south", "read", "ticket", WEST_TICKET), "after transfer: must read West"
    assert not can("ravi_rm_south", "read", "ticket", SOUTH_TICKET), \
        "after South->West transfer Ravi can STILL read a South ticket: transfer appended instead of replacing"


def test_add_region_keeps_existing_region(db, can):
    db.execute("SELECT halden_rbac.add_region('ravi_rm_south', 'West')")
    assert can("ravi_rm_south", "read", "ticket", SOUTH_TICKET), "promotion must keep South"
    assert can("ravi_rm_south", "read", "ticket", WEST_TICKET), "promotion must add West"


# --- Bug B: technician checks must follow the CURRENT assignee -------------------------
def test_reassign_revokes_old_technician(db, can):
    assert can("arjun_t0330", "update", "ticket", "TKT000065"), "precondition: Arjun owns TKT000065"
    db.execute("UPDATE halden_rbac.service_tickets SET technician_id = 'TECH0344' WHERE ticket_id = 'TKT000065'")
    assert not can("arjun_t0330", "update", "ticket", "TKT000065"), \
        "after reassignment the OLD technician can still update TKT000065: can() read a stale assignment"
    assert can("sunil_t0344", "update", "ticket", "TKT000065"), "new technician must be able to update"


# --- Technician PII window (closed tickets: only within 7 days of closed_at) -----------
def test_technician_pii_window_after_close(db, can):
    def close(days_ago):
        db.execute("UPDATE halden_rbac.service_tickets SET status = 'closed', closed_at = %s "
                   "WHERE ticket_id = 'TKT000065'",
                   (datetime.now(timezone.utc) - timedelta(days=days_ago),))
    close(2)
    assert can("arjun_t0330", "read_pii", "ticket", "TKT000065"), "closed 2 days ago: PII still allowed"
    assert can("arjun_t0330", "read", "ticket", "TKT000065"), "closed ticket stays readable"
    close(8)
    assert not can("arjun_t0330", "read_pii", "ticket", "TKT000065"), "closed 8 days ago: PII must be denied"
    assert can("arjun_t0330", "read", "ticket", "TKT000065"), "non-PII read is not time-limited"
