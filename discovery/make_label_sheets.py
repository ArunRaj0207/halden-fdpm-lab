"""Day 14.6 - draw 30 tickets and write the two blank labelling sheets.

Run from the repo root:  uv run python discovery/make_label_sheets.py
Writes discovery/labels_round1.csv and labels_round2.csv: same tickets, different order,
coverage_decision and reason left empty. Refuses to run once either sheet has an answer in it.
"""

from __future__ import annotations

import csv
import random
import re
import sys

from common import ROUND1, ROUND2, connect

SEED = 146
BOUNDARY_DAYS = 30
# 8 note tickets, 2 per theme, one per kind of note where a theme has two kinds.
# Pattern on lower-cased tech_notes -> how many tickets.
THEMES = {
    "voltage, PCB burnt": (r"voltage fluctuation", 1),
    "voltage, stabiliser advised": (r"stabili[sz]er", 1),
    "installation by local mechanic": (r"\binstallation\b", 2),
    "damage, rats": (r"rat damage", 1),
    "damage, opened by customer": (r"seal broken", 1),
    "missing warranty card": (r"warranty card nahi", 1),
    "missing serial sticker": (r"serial no sticker missing", 1),
}
N_CLEAR_IN, N_CLEAR_OUT, N_BOUNDARY_EACH_SIDE = 10, 6, 3
# Same pattern as data/generate.py NOTE_PHONE_REGEX. These sheets go into git.
PHONE = re.compile(r"(?<!\d)(?:\+91[ -]?|0)?[6-9]\d{4} ?\d{5}(?!\d)")
COLUMNS = ["ticket_id", "product_category", "warranty_months", "purchase_date", "opened_at",
           "in_warranty", "issue_category", "tech_notes", "coverage_decision", "reason"]


def refuse_if_started() -> None:
    for path in (ROUND1, ROUND2):
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as f:
            filled = sum(bool((r.get("coverage_decision") or "").strip() or (r.get("reason") or "").strip())
                         for r in csv.DictReader(f))
        if filled:
            sys.exit(f"STOP: {path.name} already has {filled} filled rows. Nothing was changed. "
                     "Move the file away first if you really want new sheets.")


def draw() -> tuple[list[dict], dict[str, int]]:
    """Only tickets that reached diagnosis and have a note, ordered so the seed is repeatable."""
    rows = connect().execute("""
        SELECT ticket_id, category, warranty_months, purchase_date, opened_at, in_warranty,
               issue_category, tech_notes, days_to_expiry
        FROM tickets
        WHERE reached_diagnosis AND tech_notes IS NOT NULL
        ORDER BY ticket_id""").fetchall()
    names = ["ticket_id", "product_category", "warranty_months", "purchase_date", "opened_at",
             "in_warranty", "issue_category", "tech_notes", "days_to_expiry"]
    pool = [dict(zip(names, r)) for r in rows]

    def themes(t):
        return [k for k, (pat, _) in THEMES.items() if re.search(pat, t["tech_notes"].lower())]

    near = [t for t in pool if abs(t["days_to_expiry"]) <= BOUNDARY_DAYS and not themes(t)]
    far = [t for t in pool if abs(t["days_to_expiry"]) > BOUNDARY_DAYS]
    plain = [t for t in far if not themes(t)]
    groups = {f"notes: {k}": ([t for t in far if themes(t) == [k]], n) for k, (_, n) in THEMES.items()}
    groups |= {
        "clearly in warranty": ([t for t in plain if t["in_warranty"]], N_CLEAR_IN),
        "clearly out": ([t for t in plain if not t["in_warranty"]], N_CLEAR_OUT),
        "boundary, still in": ([t for t in near if t["in_warranty"]], N_BOUNDARY_EACH_SIDE),
        "boundary, just out": ([t for t in near if not t["in_warranty"]], N_BOUNDARY_EACH_SIDE),
    }
    rng = random.Random(SEED)
    picked, counts = [], {}
    for name, (candidates, n) in groups.items():
        picked += rng.sample(candidates, n)
        counts[name] = n
    assert len({t["ticket_id"] for t in picked}) == 30, "expected 30 different tickets"
    return picked, counts


def write(path, tickets) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for t in tickets:
            w.writerow({
                "ticket_id": t["ticket_id"], "product_category": t["product_category"],
                "warranty_months": t["warranty_months"],
                "purchase_date": t["purchase_date"].isoformat(),
                "opened_at": t["opened_at"].strftime("%Y-%m-%d %H:%M"),
                "in_warranty": "yes" if t["in_warranty"] else "no",
                "issue_category": t["issue_category"],
                "tech_notes": PHONE.sub("[phone]", t["tech_notes"]),
                "coverage_decision": "", "reason": "",
            })


def main() -> None:
    refuse_if_started()
    picked, counts = draw()
    rng = random.Random(SEED + 1)
    first = rng.sample(picked, len(picked))
    second = rng.sample(picked, len(picked))
    while any(a is b for a, b in zip(first, second)):   # no ticket keeps its row number
        second = rng.sample(picked, len(picked))
    write(ROUND1, first)
    write(ROUND2, second)
    print("Tickets per group (the sheets do not show the group):")
    for name, n in counts.items():
        print(f"  {n:>2}  {name}")
    print(f"Wrote {ROUND1.name} and {ROUND2.name}: {len(picked)} tickets each, decisions empty.")


if __name__ == "__main__":
    main()
