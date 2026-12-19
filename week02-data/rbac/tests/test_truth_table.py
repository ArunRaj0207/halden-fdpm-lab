"""25-row truth table for halden_rbac.can(user, action, resource_type, resource_id).

Fixtures (real IDs from halden.duckdb):
  TKT000065  DIST08 (South)  assigned to TECH0330, status assigned (open)   customer CUST00496 (DIST08)
  TKT002764  DIST08 (South)  assigned to TECH0344, status in_progress
  TKT016171  DIST08 (South)  assigned to TECH0330, closed 2026-10-13 (> 7 days ago)
  TKT000399  DIST05 (South)  assigned to TECH0215
  TKT000127  DIST12 (West)   assigned to TECH0544
  TKT000221  DIST02 (North)
  TKT000217  DIST10 (East)
  CUST00003  DIST05 (South)        CUST00001  DIST01 (North)
"""
import pytest

TRUTH_TABLE = """
| #  | user          | action   | resource           | expected | why
| 01 | asha_admin    | update   | ticket:TKT000127   | True     | admin: global, all permissions
| 02 | asha_admin    | read_pii | customer:CUST00003 | True     | admin has read_pii
| 03 | asha_admin    | read     | ticket:TKT999999   | False    | unknown resource -> deny
| 04 | ravi_rm_south | read     | ticket:TKT000399   | True     | DIST05 is in his region (South)
| 05 | ravi_rm_south | update   | ticket:TKT000065   | True     | DIST08 is in South
| 06 | ravi_rm_south | read     | ticket:TKT000127   | False    | DIST12 is West: out of region
| 07 | ravi_rm_south | read_pii | customer:CUST00003 | True     | in-region customer, RM has read_pii
| 08 | ravi_rm_south | read     | customer:CUST00001 | False    | North customer: out of region
| 09 | ravi_rm_south | assign   | ticket:TKT000065   | False    | RM role has no assign permission
| 10 | kiran_da_d08  | update   | ticket:TKT000065   | True     | own distributor
| 11 | kiran_da_d08  | assign   | ticket:TKT002764   | True     | distributor admin assigns technicians
| 12 | kiran_da_d08  | read     | ticket:TKT000399   | False    | same region, other distributor
| 13 | kiran_da_d08  | read     | customer:CUST00496 | False    | no customer permissions, even own distributor
| 14 | arjun_t0330   | update   | ticket:TKT000065   | True     | ticket currently assigned to him
| 15 | arjun_t0330   | read     | ticket:TKT002764   | False    | colleague's ticket, same distributor
| 16 | arjun_t0330   | assign   | ticket:TKT000065   | False    | technicians cannot assign
| 17 | arjun_t0330   | read     | customer:CUST00496 | False    | technicians get no customer records
| 18 | arjun_t0330   | read_pii | ticket:TKT000065   | True     | own ticket, still open -> PII allowed
| 19 | arjun_t0330   | read_pii | ticket:TKT016171   | False    | own ticket closed > 7 days ago -> no PII
| 20 | priya_finance | read     | ticket:TKT000127   | True     | finance: global read
| 21 | priya_finance | update   | ticket:TKT000127   | False    | finance is read-only
| 22 | priya_finance | read_pii | ticket:TKT000127   | False    | finance lacks read_pii (masked, no tech_notes)
| 23 | vikram_rm_ne  | read     | ticket:TKT000221   | True     | two regions: North ...
| 24 | vikram_rm_ne  | read     | ticket:TKT000217   | True     | ... and East
| 25 | guest_noroles | read     | ticket:TKT000127   | False    | no roles -> deny by default
"""


def _rows():
    for line in TRUTH_TABLE.strip().splitlines()[1:]:
        _, num, user, action, resource, expected, why = [c.strip() for c in line.split("|")]
        rtype, rid = resource.split(":")
        yield pytest.param(user, action, rtype, rid, expected == "True", why, id=f"{num}-{user}-{action}-{rid}")


ROWS = list(_rows())
assert len(ROWS) == 25, f"truth table must have 25 rows, has {len(ROWS)}"


@pytest.mark.parametrize("user,action,rtype,rid,expected,why", ROWS)
def test_truth_table(can, user, action, rtype, rid, expected, why):
    assert can(user, action, rtype, rid) is expected, why
