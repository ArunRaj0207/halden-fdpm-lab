"""Synthetic dataset for the fictional Indian appliance maker "Halden Appliances".

Run from the repo root:

    uv run python data/generate.py

Writes seven CSVs to data/raw/ (gitignored) and the answer key to
data/DATA_CARD.md. Uses only Faker, random and pandas.

Deterministic: Faker and random are both seeded with SEED, "today" is the fixed
REFERENCE_DATE, and rows are built and written in a fixed order, so two runs
produce byte-identical files.
"""

from __future__ import annotations

import random
import re
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd
from faker import Faker

# =============================================================================
# Constants: seed, paths, dates
# =============================================================================
SEED = 42
DATA_DIR = Path(__file__).resolve().parent
RAW_DIR = DATA_DIR / "raw"
CARD_PATH = DATA_DIR / "DATA_CARD.md"
TS_FORMAT = "%Y-%m-%d %H:%M:%S"

START_DATE = datetime(2021, 1, 1)
REFERENCE_DATE = datetime(2026, 11, 30, 23, 59, 59)  # fixed "today"
CUSTOMER_CREATED_MARGIN_DAYS = 60   # original customers created >= 60 days before today
DUPLICATE_DELAY_DAYS = (7, 365)     # duplicate row created this long after its original
PURCHASE_MARGIN_DAYS = 7            # purchases end at least 7 days before today

# =============================================================================
# Constants: row counts
# =============================================================================
N_DISTRIBUTORS = 14
N_CUSTOMERS = 10_000
N_PRODUCTS = 40
N_REGISTRATIONS = 12_000
N_TICKETS = 25_000
N_TECHNICIANS = 1_100
# ticket_events has no fixed count: it follows from the outcome mix and loop
# rates below. Expected ~5.0 events per ticket (~125,000 rows) including the
# creation event; closed share and loop realism were prioritised over 3.6-4.0.

# =============================================================================
# Constants: defect rates (exact counts are round(rate * base))
# =============================================================================
DUPLICATE_ROW_RATE = 0.05          # of the 10,000 customer rows
NULL_EMAIL_RATE = 0.03             # of all customer rows
NULL_SERIAL_RATE = 0.04            # of all registrations
TICKET_STATUS_DRIFT_RATE = 0.10    # of all tickets
EVENT_STATUS_DRIFT_RATE = 0.05     # of non-null status values in ticket_events
CLOSED_BEFORE_OPENED_RATE = 0.02   # of ALL tickets (~2.5% of closed), chosen among tickets with closed_at
ILLEGAL_TRANSITION_RATE = 0.01     # of events
NOTE_PHONE_RATE = 0.08             # of non-null tech_notes

N_DUPLICATES = round(N_CUSTOMERS * DUPLICATE_ROW_RATE)          # 500
N_UNIQUE_PEOPLE = N_CUSTOMERS - N_DUPLICATES                    # 9,500
N_NULL_EMAILS = round(N_CUSTOMERS * NULL_EMAIL_RATE)            # 300
N_NULL_SERIALS = round(N_REGISTRATIONS * NULL_SERIAL_RATE)      # 480
N_TICKET_DRIFT = round(N_TICKETS * TICKET_STATUS_DRIFT_RATE)    # 2,500
N_CLOSED_BEFORE_OPENED = round(N_TICKETS * CLOSED_BEFORE_OPENED_RATE)  # 500

# =============================================================================
# Constants: other generation knobs
# =============================================================================
DUP_SAME_EMAIL_RATE = 0.5          # duplicate keeps the original's email this often
EMAIL_DIGIT_SUFFIX_RATE = 0.5

# Ticket outcomes: ~80% end closed; open tickets skew towards recent opened_at.
OPEN_SHARE = 0.20                  # chance a ticket is generated as still open
RECENT_DAYS = 60                   # "recent" window before REFERENCE_DATE
OPEN_RECENT_SHARE = 0.70           # open tickets whose opened_at is placed in the recent window
CLOSED_PATH_WEIGHTS = {            # how a closed ticket got closed
    "onsite_visit": 0.45,          # new > assigned > visit_scheduled > in_progress > resolved > closed
    "remote_fix": 0.35,            # new > assigned > resolved > closed (no visit)
    "cancelled": 0.20,             # new > closed, with close_reason set
}
CLOSE_REASON_WEIGHTS = {"duplicate": 0.45, "invalid": 0.30, "customer_cancelled": 0.25}
OPEN_STAGE_WEIGHTS = {             # where an open ticket currently sits
    "new": 0.25,
    "assigned": 0.20,
    "visit_scheduled": 0.18,
    "in_progress": 0.17,
    "awaiting_part": 0.12,
    "resolved": 0.07,
    "reopened": 0.01,
}
# Part bounces (in_progress -> awaiting_part -> in_progress), per visit:
# P(>= 1) = PART_LOOP_RATE, each further bounce with PART_LOOP_AGAIN_RATE.
# Tuned so ~3% of all tickets bounce at least twice.
PART_LOOP_RATE = 0.18
PART_LOOP_AGAIN_RATE = 0.40
# Reopens on visit / remote-fix closed tickets (cancels never reopen):
# P(>= 1) = REOPEN_RATE, each further reopen with REOPEN_AGAIN_RATE.
# Tuned so ~10% of closed tickets have a reopen and ~1.5% of all tickets have 2+.
REOPEN_RATE = 0.13
REOPEN_AGAIN_RATE = 0.19
REOPEN_AFTER_CLOSE_RATE = 0.85     # reopen comes after 'closed' rather than straight after 'resolved'
REOPEN_WITHIN_30_DAYS_SHARE = 0.80 # reopen gap drawn from REOPEN_GAP_SOON_HOURS, else REOPEN_GAP_LATE_HOURS
REOPEN_GAP_SOON_HOURS = (24, 720)        # 1-30 days
REOPEN_GAP_LATE_HOURS = (721, 2_880)     # 30-120 days
ILLEGAL_MIN_AGE_DAYS = 120         # illegal paths only on tickets this old (never truncated)
CLOSED_BEFORE_OPENED_MAX_HOURS = 720

# Hours between an event and the next one, keyed by the new status.
GAP_HOURS = {
    "assigned": (0.5, 24),
    "visit_scheduled": (1, 48),
    "in_progress": (12, 96),
    "awaiting_part": (1, 8),
    "resolved": (1, 72),
    "closed": (24, 168),
    # "reopened" uses REOPEN_GAP_SOON_HOURS / REOPEN_GAP_LATE_HOURS
}
PART_WAIT_HOURS = (48, 360)        # awaiting_part -> in_progress

PRIORITY_WEIGHTS = {"low": 0.30, "medium": 0.45, "high": 0.20, "critical": 0.05}
CHANNEL_WEIGHTS = {"retail_store": 0.45, "distributor": 0.25, "ecommerce": 0.22, "modern_trade": 0.08}
EMAIL_DOMAINS = ("gmail.com", "yahoo.co.in", "rediffmail.com", "outlook.com", "hotmail.com")

# =============================================================================
# Constants: status vocabulary and state machine
# =============================================================================
CLEAN_STATUSES = (
    "new", "assigned", "visit_scheduled", "in_progress",
    "awaiting_part", "resolved", "closed", "reopened",
)
DRIFT_LABELS = {
    "closed": ("Closed", "CLOSED"),
    "awaiting_part": ("closed-pending-part",),
    "resolved": ("Resolved?",),
    "reopened": ("re-open",),
}
DRIFT_TO_CLEAN = {label: clean for clean, labels in DRIFT_LABELS.items() for label in labels}

LEGAL_TRANSITIONS = frozenset({
    (None, "new"),                      # creation event
    ("new", "assigned"),
    ("assigned", "visit_scheduled"),
    ("visit_scheduled", "in_progress"),
    ("in_progress", "awaiting_part"),
    ("awaiting_part", "in_progress"),
    ("in_progress", "resolved"),
    ("resolved", "closed"),
    ("resolved", "reopened"),
    ("closed", "reopened"),
    ("reopened", "assigned"),
    ("assigned", "resolved"),           # remote fix, no visit
    ("new", "closed"),                  # cancel: legal ONLY when the ticket has a close_reason
})
CANCEL_TRANSITION = ("new", "closed")

# Each path contains exactly one illegal transition. Planted tickets keep
# close_reason empty, so their new -> closed is illegal.
ILLEGAL_PATHS = (
    ("new", "closed"),
    ("new", "resolved", "closed"),
    ("new", "assigned", "closed"),
    ("new", "assigned", "visit_scheduled", "closed"),
    ("new", "assigned", "visit_scheduled", "in_progress", "closed"),
    ("new", "assigned", "visit_scheduled", "in_progress", "resolved", "closed",
     "in_progress", "resolved", "closed"),
)

# =============================================================================
# Constants: geography (region -> state -> cities with 3-digit pincode prefix)
# =============================================================================
DISTRIBUTOR_STATES = (  # 14 distributors, in distributor_id order
    ("North", "Delhi"), ("North", "Uttar Pradesh"), ("North", "Punjab"), ("North", "Rajasthan"),
    ("South", "Tamil Nadu"), ("South", "Karnataka"), ("South", "Telangana"), ("South", "Kerala"),
    ("East", "West Bengal"), ("East", "Odisha"), ("East", "Bihar"),
    ("West", "Maharashtra"), ("West", "Maharashtra"), ("West", "Gujarat"),
)
STATE_CITIES = {
    "Delhi": (("New Delhi", "110"), ("Dwarka", "110")),
    "Uttar Pradesh": (("Lucknow", "226"), ("Noida", "201"), ("Kanpur", "208")),
    "Punjab": (("Ludhiana", "141"), ("Amritsar", "143")),
    "Rajasthan": (("Jaipur", "302"), ("Jodhpur", "342")),
    "Tamil Nadu": (("Chennai", "600"), ("Coimbatore", "641"), ("Madurai", "625")),
    "Karnataka": (("Bengaluru", "560"), ("Mysuru", "570")),
    "Telangana": (("Hyderabad", "500"), ("Warangal", "506")),
    "Kerala": (("Kochi", "682"), ("Thiruvananthapuram", "695")),
    "West Bengal": (("Kolkata", "700"), ("Siliguri", "734")),
    "Odisha": (("Bhubaneswar", "751"), ("Cuttack", "753")),
    "Bihar": (("Patna", "800"), ("Gaya", "823")),
    "Maharashtra": (("Mumbai", "400"), ("Pune", "411"), ("Nagpur", "440")),
    "Gujarat": (("Ahmedabad", "380"), ("Surat", "395"), ("Vadodara", "390")),
}
DISTRIBUTOR_SUFFIXES = (
    "Appliance Distributors", "Electricals Pvt Ltd", "Trading Co", "Home Solutions",
    "Enterprises", "Sales & Service",
)

# =============================================================================
# Constants: products
# =============================================================================
PRODUCT_SERIES = ("Aura", "Breeze", "Cosmo", "Delta", "Eon", "Frost", "Glide", "Halo", "Ion", "Jade")
PRODUCT_CATALOG = {
    "AC": {"code": "AC", "label": "Split AC",
           "specs": ("1.0 Ton 3-Star", "1.5 Ton 3-Star", "1.5 Ton 5-Star", "2.0 Ton 3-Star"),
           "warranty_months": (12, 24)},
    "fridge": {"code": "FR", "label": "Refrigerator",
               "specs": ("190 L Single Door", "260 L Double Door", "340 L Frost-Free", "560 L Side-by-Side"),
               "warranty_months": (12, 24)},
    "washer": {"code": "WM", "label": "Washing Machine",
               "specs": ("6.5 kg Top Load", "7 kg Top Load", "8 kg Front Load", "9 kg Front Load"),
               "warranty_months": (24, 36)},
    "purifier": {"code": "WP", "label": "Water Purifier",
                 "specs": ("RO+UV 7 L", "RO+UV+UF 8 L", "UV 6 L", "RO+Mineral 10 L"),
                 "warranty_months": (12,)},
}
N_PRODUCTS_PER_CATEGORY = N_PRODUCTS // len(PRODUCT_CATALOG)

ISSUE_CATEGORIES = {
    "AC": ("not_cooling", "gas_leak", "water_leakage", "noise", "pcb_failure", "installation"),
    "fridge": ("not_cooling", "compressor", "door_seal", "noise", "pcb_failure", "ice_buildup"),
    "washer": ("drum_not_spinning", "water_not_draining", "noise", "pcb_failure", "door_lock", "installation"),
    "purifier": ("filter_replacement", "low_flow", "bad_taste", "leakage", "pcb_failure", "installation"),
}

# =============================================================================
# Constants: phones and names
# =============================================================================
PHONE_VARIANTS = ("plus91_dash", "leading_zero", "spaced")      # cycled over duplicates
NAME_VARIANTS = ("initial", "typo", "uppercase", "short_first")  # random per duplicate
NOTE_PHONE_FORMATS = ("plain", "plus91_dash", "plus91_space", "leading_zero", "spaced")
NOTE_PHONE_REGEX = r"(?<!\d)(?:\+91[ -]?|0)?[6-9]\d{4} ?\d{5}(?!\d)"

# =============================================================================
# Constants: tech_notes (30 code-switched English/Hindi templates)
# =============================================================================
NOTE_TEMPLATES = (
    "cust says {symptom}, {part} suspected, visit after {days} days",
    "PCB burnt due to voltage fluctuation, not covered as per policy?",
    "{part} replace kiya, unit working fine now, cust happy",
    "cust not available at home, phone bhi nahi utha raha, reschedule kal",
    "{symptom}. {part} ordered, part aane mein {days} din lagenge",
    "site pe voltage {volt}V mila, stabilizer lagane bola cust ko",
    "installation galat hua tha by local mistri, warranty void?",
    "cust bol raha {symptom} since last week, inspection done, {part} faulty",
    "{part} out of stock at distributor, escalate kiya to RSM",
    "visit done, {symptom}, temporary fix diya, {part} pending",
    "cust demanding replacement, bola {days} baar complaint kar chuka hai",
    "estimate diya Rs {amount} for {part}, cust approval pending",
    "warranty card nahi mila, invoice photo WhatsApp pe manga",
    "same issue again - {symptom}, repeat visit, {part} dobara check",
    "{part} changed under warranty, old part collected",
    "cust says {symptom}, remote diagnosis se solve nahi hua, visit needed",
    "serial no sticker missing on unit, cannot verify warranty",
    "rat damage in wiring, not covered, cust ko bata diya",
    "{part} DOA aaya, naya part manga, delay {days} days",
    "technician late pahuncha, cust angry, {symptom} still pending",
    "demo done, cust ko usage samjhaya, no fault found",
    "power cut in area, check after {hours} hrs",
    "{symptom}, multimeter se check kiya, {part} reading off",
    "AMC expire ho gaya, chargeable visit Rs {amount} bola",
    "cust shifted house, new address pe visit karna hai",
    "{part} replaced but {symptom} again after {days} days, escalate?",
    "unit outside warranty by {days} days, goodwill repair possible?",
    "cust ne khud open kiya tha unit, seal broken, not covered as per policy?",
    "spare {part} received from Halden depot, visit kal subah",
    "closed on call, cust bola ab theek hai, {symptom} wala issue resolved",
)
NOTE_SYMPTOMS = {
    "AC": ("cooling nahi ho raha", "indoor unit se paani leak ho raha", "bahut noise aa raha", "remote se on nahi hota"),
    "fridge": ("cooling kam hai", "freezer mein ice jam ho raha", "door seal loose hai", "compressor baar baar band ho raha"),
    "washer": ("drum ghoom nahi raha", "paani drain nahi ho raha", "spin ke time bahut vibration", "door lock nahi hota"),
    "purifier": ("paani ka flow kam hai", "taste kharab aa raha", "neeche se leak ho raha", "filter light blink kar rahi"),
}
NOTE_PARTS = {
    "AC": ("compressor", "PCB", "fan motor", "capacitor", "gas (R32)"),
    "fridge": ("compressor", "thermostat", "door gasket", "PCB", "defrost heater"),
    "washer": ("drain pump", "PCB", "door lock", "motor belt", "inlet valve"),
    "purifier": ("RO membrane", "carbon filter", "pump", "SMPS", "UV lamp"),
}
NOTE_AMOUNTS = (450, 850, 1200, 1450, 2300, 3800)
NOTE_PHONE_PHRASES = (
    "cust alt no {phone}",
    "call {phone} before visit",
    "wife ka number {phone}",
    "contact {phone} (son)",
    "{phone} pe WhatsApp kiya",
)

DATE_FORMATS = ("DD/MM/YYYY", "YYYY-MM-DD", "DD-Mon-YY")
MONTH_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

CSV_FILES = (
    "distributors", "customers", "products", "warranty_registrations",
    "service_tickets", "ticket_events", "duplicate_pairs",
)

fake = Faker("en_IN")


# =============================================================================
# Small helpers
# =============================================================================
def weighted_choice(weights: dict):
    return random.choices(list(weights), weights=list(weights.values()), k=1)[0]


def random_datetime(lo: datetime, hi: datetime) -> datetime:
    return lo + timedelta(seconds=random.randint(0, int((hi - lo).total_seconds())))


def fmt_ts(dt: datetime | None) -> str | None:
    return None if dt is None else dt.strftime(TS_FORMAT)


def random_mobile() -> str:
    return random.choice("6789") + "".join(random.choice("0123456789") for _ in range(9))


def format_phone(phone: str, kind: str) -> str:
    if kind == "plain":
        return phone
    if kind == "plus91_dash":
        return f"+91-{phone}"
    if kind == "plus91_space":
        return f"+91 {phone[:5]} {phone[5:]}"
    if kind == "leading_zero":
        return f"0{phone}"
    if kind == "spaced":
        return f"{phone[:5]} {phone[5:]}"
    raise ValueError(kind)


def make_email(first: str, last: str) -> str:
    user = re.sub(r"[^a-z]", "", first.lower()) + random.choice((".", "_", "")) + re.sub(r"[^a-z]", "", last.lower())
    if random.random() < EMAIL_DIGIT_SUFFIX_RATE:
        user += str(random.randint(1, 99))
    return f"{user}@{random.choice(EMAIL_DOMAINS)}"


def typo(word: str) -> str:
    """Swap two adjacent inner letters; if that changes nothing, double a letter."""
    if len(word) < 3:
        return word + word[-1]
    j = random.randint(1, len(word) - 2)
    swapped = word[:j] + word[j + 1] + word[j] + word[j + 2:]
    return swapped if swapped != word else word[:j] + word[j] + word[j:]


def vary_name(full_name: str, kind: str) -> str:
    first, _, rest = full_name.partition(" ")
    if kind == "initial":
        varied = f"{first[0]}. {rest}"
    elif kind == "uppercase":
        varied = full_name.upper()
    elif kind == "short_first":
        varied = f"{first[:max(3, len(first) - 2)]} {rest}"
    else:  # typo
        varied = f"{typo(first)} {rest}"
    return varied if varied != full_name else f"{typo(first)} {rest}"


def format_purchase_date(d: date, fmt: str) -> str:
    if fmt == "DD/MM/YYYY":
        return f"{d.day:02d}/{d.month:02d}/{d.year}"
    if fmt == "YYYY-MM-DD":
        return d.isoformat()
    return f"{d.day:02d}-{MONTH_ABBR[d.month - 1]}-{d.year % 100:02d}"


def visit_work() -> list[str]:
    """visit_scheduled > in_progress, with zero or more awaiting_part bounces."""
    path = ["visit_scheduled", "in_progress"]
    if random.random() < PART_LOOP_RATE:
        path += ["awaiting_part", "in_progress"]
        while random.random() < PART_LOOP_AGAIN_RATE:
            path += ["awaiting_part", "in_progress"]
    return path


def visit_path_to_in_progress() -> list[str]:
    return ["new", "assigned"] + visit_work()


def build_closed_path(kind: str) -> list[str]:
    if kind == "cancelled":
        return ["new", "closed"]
    if kind == "remote_fix":
        path = ["new", "assigned", "resolved"]
    else:  # onsite_visit
        path = visit_path_to_in_progress() + ["resolved"]
    if random.random() < REOPEN_RATE:
        while True:  # one or more reopens, each redone with a visit
            if random.random() < REOPEN_AFTER_CLOSE_RATE:
                path.append("closed")
            path += ["reopened", "assigned"] + visit_work() + ["resolved"]
            if random.random() >= REOPEN_AGAIN_RATE:
                break
    return path + ["closed"]


def build_open_path(stage: str) -> list[str]:
    early = ["new", "assigned", "visit_scheduled"]
    if stage in early:
        return early[:early.index(stage) + 1]
    path = visit_path_to_in_progress()
    if stage == "in_progress":
        return path
    if stage == "awaiting_part":
        return path + ["awaiting_part"]
    path.append("resolved")
    if stage == "resolved":
        return path
    if random.random() < REOPEN_AFTER_CLOSE_RATE:  # reopened
        path.append("closed")
    return path + ["reopened"]


def step_gap(prev: str, cur: str) -> timedelta:
    if cur == "reopened":
        soon = random.random() < REOPEN_WITHIN_30_DAYS_SHARE
        lo, hi = REOPEN_GAP_SOON_HOURS if soon else REOPEN_GAP_LATE_HOURS
    elif prev == "awaiting_part" and cur == "in_progress":
        lo, hi = PART_WAIT_HOURS
    else:
        lo, hi = GAP_HOURS[cur]
    return timedelta(seconds=random.randint(int(lo * 3600), int(hi * 3600)))


def actor_for(prev: str | None, cur: str, technician_id: str | None) -> str:
    if prev is None:
        return "system"
    if cur == "reopened":
        return "customer"
    if cur in ("in_progress", "awaiting_part", "resolved") and technician_id:
        return technician_id
    if cur == "closed" and prev == "resolved":
        return "system"
    return "distributor_agent"


def make_tech_note(category: str) -> str:
    return random.choice(NOTE_TEMPLATES).format(
        symptom=random.choice(NOTE_SYMPTOMS[category]),
        part=random.choice(NOTE_PARTS[category]),
        days=random.randint(1, 10),
        volt=random.randint(150, 190),
        amount=random.choice(NOTE_AMOUNTS),
        hours=random.randint(2, 6),
    )


def add_phone_to_note(note: str) -> str:
    phone = format_phone(random_mobile(), random.choice(NOTE_PHONE_FORMATS))
    return f"{note}, {random.choice(NOTE_PHONE_PHRASES).format(phone=phone)}"


def make_technician_pool(distributor_ids: list[str]) -> dict[str, list[str]]:
    pool = {d: [] for d in distributor_ids}
    for n in range(N_TECHNICIANS):
        pool[distributor_ids[n % len(distributor_ids)]].append(f"TECH{n + 1:04d}")
    return pool


def sample_exact(population: list, k: int, what: str) -> list:
    if k > len(population):
        raise ValueError(f"{what}: need {k}, only {len(population)} eligible")
    return random.sample(population, k)


# =============================================================================
# Tables
# =============================================================================
def make_distributors() -> pd.DataFrame:
    assert len(DISTRIBUTOR_STATES) == N_DISTRIBUTORS
    rows, used_names = [], set()
    for n, (region, state) in enumerate(DISTRIBUTOR_STATES, start=1):
        name = f"{fake.last_name()} {random.choice(DISTRIBUTOR_SUFFIXES)}"
        while name in used_names:
            name = f"{fake.last_name()} {random.choice(DISTRIBUTOR_SUFFIXES)}"
        used_names.add(name)
        rows.append({"distributor_id": f"DIST{n:02d}", "name": name, "region": region, "state": state})
    return pd.DataFrame(rows)


def make_customers(distributors: pd.DataFrame):
    """Returns (customers_df, duplicate_pairs_df, lookup customer_id -> internal fields)."""
    dist_ids = list(distributors["distributor_id"])
    dist_state = dict(zip(distributors["distributor_id"], distributors["state"]))
    created_hi = REFERENCE_DATE - timedelta(days=CUSTOMER_CREATED_MARGIN_DAYS)

    people, used_phones = [], set()
    for key in range(N_UNIQUE_PEOPLE):
        dist_id = random.choice(dist_ids)
        city, pin_prefix = random.choice(STATE_CITIES[dist_state[dist_id]])
        first, last = fake.first_name(), fake.last_name()
        phone = random_mobile()
        while phone in used_phones:
            phone = random_mobile()
        used_phones.add(phone)
        people.append({
            "key": key, "distributor_id": dist_id, "full_name": f"{first} {last}",
            "first": first, "last": last, "phone": phone, "email": make_email(first, last),
            "city": city, "pincode": f"{pin_prefix}{random.randint(1, 99):03d}",
            "created_at": random_datetime(START_DATE, created_hi), "dup_of": None, "variant": None,
        })

    # 500 duplicate rows, each of a different original person (max 2 rows per person).
    for i, idx in enumerate(sorted(random.sample(range(N_UNIQUE_PEOPLE), N_DUPLICATES))):
        orig = people[idx]
        phone_kind = PHONE_VARIANTS[i % len(PHONE_VARIANTS)]
        name_kind = random.choice(NAME_VARIANTS)
        delay = timedelta(days=random.randint(*DUPLICATE_DELAY_DAYS), seconds=random.randint(0, 86_399))
        email = orig["email"] if random.random() < DUP_SAME_EMAIL_RATE else make_email(orig["first"], orig["last"])
        people.append({
            **orig, "key": len(people),
            "full_name": vary_name(orig["full_name"], name_kind),
            "phone": format_phone(orig["phone"], phone_kind), "email": email,
            "created_at": min(orig["created_at"] + delay, REFERENCE_DATE - timedelta(days=1)),
            "dup_of": idx, "variant": f"phone:{phone_kind};name:{name_kind}",
        })

    people.sort(key=lambda p: (p["created_at"], p["key"]))
    for n, p in enumerate(people, start=1):
        p["customer_id"] = f"CUST{n:05d}"
    key_to_id = {p["key"]: p["customer_id"] for p in people}

    for idx in random.sample(range(N_CUSTOMERS), N_NULL_EMAILS):
        people[idx]["email"] = None

    customers = pd.DataFrame([{
        "customer_id": p["customer_id"], "distributor_id": p["distributor_id"],
        "full_name": p["full_name"], "phone": p["phone"], "email": p["email"],
        "city": p["city"], "pincode": p["pincode"], "created_at": fmt_ts(p["created_at"]),
    } for p in people])

    pairs = pd.DataFrame([{
        "original_customer_id": key_to_id[p["dup_of"]],
        "duplicate_customer_id": p["customer_id"],
        "variant_type": p["variant"],
    } for p in people if p["dup_of"] is not None]).sort_values("original_customer_id", ignore_index=True)

    lookup = {p["customer_id"]: {"distributor_id": p["distributor_id"], "created_at": p["created_at"]}
              for p in people}
    return customers, pairs, lookup


def make_products() -> pd.DataFrame:
    rows = []
    for category, spec in PRODUCT_CATALOG.items():
        for n in range(1, N_PRODUCTS_PER_CATEGORY + 1):
            series = PRODUCT_SERIES[n - 1]
            rows.append({
                "sku": f"HAL-{spec['code']}-{n:03d}",
                "name": f"Halden {series} {random.choice(spec['specs'])} {spec['label']}",
                "category": category,
                "warranty_months": random.choice(spec["warranty_months"]),
            })
    return pd.DataFrame(rows)


def make_warranty_registrations(customer_lookup: dict, products: pd.DataFrame):
    """Returns (registrations_df, lookup registration_id -> internal fields)."""
    cust_ids = list(customer_lookup)
    skus = list(products["sku"])
    sku_code = {sku: sku.split("-")[1] for sku in skus}
    purchase_hi = (REFERENCE_DATE - timedelta(days=PURCHASE_MARGIN_DAYS)).date()

    regs = []
    for i in range(N_REGISTRATIONS):
        cid = random.choice(cust_ids)
        sku = random.choice(skus)
        lo = customer_lookup[cid]["created_at"].date()
        purchase = lo if lo >= purchase_hi else lo + timedelta(days=random.randint(0, (purchase_hi - lo).days))
        regs.append({
            "i": i, "customer_id": cid, "sku": sku, "purchase_date": purchase,
            "date_format": random.choice(DATE_FORMATS),
            "serial_no": f"H{sku_code[sku]}{purchase:%y}{random.randint(0, 9_999_999):07d}",
            "invoice_no": f"INV-{purchase.year}-{random.randint(1, 9_999_999):07d}",
            "channel": weighted_choice(CHANNEL_WEIGHTS),
        })

    regs.sort(key=lambda r: (r["purchase_date"], r["i"]))
    for n, r in enumerate(regs, start=1):
        r["registration_id"] = f"REG{n:06d}"
    for idx in random.sample(range(N_REGISTRATIONS), N_NULL_SERIALS):
        regs[idx]["serial_no"] = None

    df = pd.DataFrame([{
        "registration_id": r["registration_id"], "customer_id": r["customer_id"], "sku": r["sku"],
        "serial_no": r["serial_no"], "purchase_date": format_purchase_date(r["purchase_date"], r["date_format"]),
        "invoice_no": r["invoice_no"], "channel": r["channel"],
    } for r in regs])
    lookup = {r["registration_id"]: {"customer_id": r["customer_id"], "sku": r["sku"],
                                     "purchase_date": r["purchase_date"]} for r in regs}
    return df, lookup


def make_service_tickets(registration_lookup: dict, customer_lookup: dict,
                         products: pd.DataFrame, distributors: pd.DataFrame):
    """Returns (tickets_df, internal ticket list with event paths for make_ticket_events)."""
    sku_category = dict(zip(products["sku"], products["category"]))
    tech_pool = make_technician_pool(list(distributors["distributor_id"]))
    reg_ids = list(registration_lookup)
    opened_hi = REFERENCE_DATE - timedelta(hours=1)
    recent_lo = REFERENCE_DATE - timedelta(days=RECENT_DAYS)

    # 1. Base tickets with a legal status path. Open tickets mostly land in the
    #    last RECENT_DAYS; closed tickets anywhere after the purchase.
    tickets = []
    for key in range(N_TICKETS):
        reg_id = random.choice(reg_ids)
        reg = registration_lookup[reg_id]
        category = sku_category[reg["sku"]]
        opened_lo = datetime.combine(reg["purchase_date"], time()) + timedelta(days=1)
        close_reason = None
        if random.random() < OPEN_SHARE:
            if random.random() < OPEN_RECENT_SHARE:
                opened_lo = max(opened_lo, recent_lo)
            path = build_open_path(weighted_choice(OPEN_STAGE_WEIGHTS))
        else:
            kind = weighted_choice(CLOSED_PATH_WEIGHTS)
            path = build_closed_path(kind)
            if kind == "cancelled":
                close_reason = weighted_choice(CLOSE_REASON_WEIGHTS)
        tickets.append({
            "key": key, "registration_id": reg_id, "customer_id": reg["customer_id"],
            "distributor_id": customer_lookup[reg["customer_id"]]["distributor_id"],
            "category": category, "opened_at": random_datetime(opened_lo, opened_hi),
            "priority": weighted_choice(PRIORITY_WEIGHTS),
            "issue_category": random.choice(ISSUE_CATEGORIES[category]),
            "path": path, "close_reason": close_reason,
        })

    # 2. Illegal transitions: ~1% of events, one illegal jump per chosen ticket.
    n_illegal = round(sum(len(t["path"]) for t in tickets) * ILLEGAL_TRANSITION_RATE)
    old_enough = REFERENCE_DATE - timedelta(days=ILLEGAL_MIN_AGE_DAYS)
    candidates = [t["key"] for t in tickets if t["opened_at"] <= old_enough]
    for key in sample_exact(candidates, n_illegal, "illegal transitions"):
        tickets[key]["path"] = list(random.choice(ILLEGAL_PATHS))
        tickets[key]["close_reason"] = None  # planted new -> closed stays distinguishable

    # 3. Timestamps (cut the path where it would pass "today"), technician, actors, status.
    for t in tickets:
        stamps = [t["opened_at"]]
        for prev, cur in zip(t["path"], t["path"][1:]):
            nxt = stamps[-1] + step_gap(prev, cur)
            if nxt > REFERENCE_DATE:
                break
            stamps.append(nxt)
        t["path"] = t["path"][:len(stamps)]
        t["stamps"] = stamps
        t["technician_id"] = random.choice(tech_pool[t["distributor_id"]]) if "assigned" in t["path"] else None
        t["actors"] = [actor_for(prev, cur, t["technician_id"])
                       for prev, cur in zip([None] + t["path"][:-1], t["path"])]
        t["status"] = t["path"][-1]
        t["status_label"] = t["status"]
        t["closed_at"] = stamps[-1] if t["status"] == "closed" else None
        if t["status"] != "closed":  # a cancel cut short by "today" is not closed yet
            t["close_reason"] = None
        t["tech_notes"] = make_tech_note(t["category"]) if t["technician_id"] else None

    tickets.sort(key=lambda t: (t["opened_at"], t["key"]))
    for n, t in enumerate(tickets, start=1):
        t["ticket_id"] = f"TKT{n:06d}"

    # 4. Status drift on 10% of tickets (only statuses that have drift labels).
    drift_eligible = [t for t in tickets if t["status"] in DRIFT_LABELS]
    for t in sample_exact(drift_eligible, N_TICKET_DRIFT, "ticket status drift"):
        t["status_label"] = random.choice(DRIFT_LABELS[t["status"]])

    # 5. closed_at before opened_at on exactly 500 closed tickets.
    closed = [t for t in tickets if t["closed_at"] is not None]
    for t in sample_exact(closed, N_CLOSED_BEFORE_OPENED, "closed_at before opened_at"):
        t["closed_at"] = t["opened_at"] - timedelta(
            seconds=random.randint(3600, CLOSED_BEFORE_OPENED_MAX_HOURS * 3600))

    # 6. Phone numbers in 8% of non-null tech_notes.
    with_notes = [t for t in tickets if t["tech_notes"] is not None]
    for t in random.sample(with_notes, round(len(with_notes) * NOTE_PHONE_RATE)):
        t["tech_notes"] = add_phone_to_note(t["tech_notes"])

    df = pd.DataFrame([{
        "ticket_id": t["ticket_id"], "customer_id": t["customer_id"],
        "registration_id": t["registration_id"], "distributor_id": t["distributor_id"],
        "status": t["status_label"], "priority": t["priority"],
        "opened_at": fmt_ts(t["opened_at"]), "updated_at": fmt_ts(t["stamps"][-1]),
        "closed_at": fmt_ts(t["closed_at"]), "close_reason": t["close_reason"],
        "technician_id": t["technician_id"],
        "issue_category": t["issue_category"], "tech_notes": t["tech_notes"],
        "version": len(t["path"]),
    } for t in tickets])
    return df, tickets


def make_ticket_events(tickets: list[dict]) -> pd.DataFrame:
    rows = []
    for t in tickets:  # ticket_id order
        for k, status in enumerate(t["path"]):
            rows.append({
                "ticket_id": t["ticket_id"], "seq": k,
                "from_status": t["path"][k - 1] if k else None, "to_status": status,
                "actor": t["actors"][k], "ts": t["stamps"][k], "is_last": k == len(t["path"]) - 1,
            })
        rows[-1]["to_status"] = t["status_label"]  # last event label == ticket status label

    # Drift ~5% of all non-null status values. Values already drifted through the
    # ticket's last event count towards the 5%; the rest are drawn from other
    # values that have drift labels (never a last event's to_status).
    n_values = sum(1 + (r["from_status"] is not None) for r in rows)
    target = round(n_values * EVENT_STATUS_DRIFT_RATE)
    already = sum(r["to_status"] in DRIFT_TO_CLEAN for r in rows)
    slots = []
    for i, r in enumerate(rows):
        if r["from_status"] in DRIFT_LABELS:
            slots.append((i, "from_status"))
        if not r["is_last"] and r["to_status"] in DRIFT_LABELS:
            slots.append((i, "to_status"))
    if target < already:
        raise ValueError(f"event drift: {already} values already drifted, target only {target}")
    for i, field in sample_exact(slots, target - already, "event status drift"):
        rows[i][field] = random.choice(DRIFT_LABELS[rows[i][field]])

    rows.sort(key=lambda r: (r["ts"], r["ticket_id"], r["seq"]))
    return pd.DataFrame([{
        "event_id": f"EVT{n:07d}", "ticket_id": r["ticket_id"],
        "from_status": r["from_status"], "to_status": r["to_status"],
        "actor": r["actor"], "ts": fmt_ts(r["ts"]),
    } for n, r in enumerate(rows, start=1)])


# =============================================================================
# DATA_CARD.md: every count below is measured on the CSVs written to disk
# =============================================================================
def read_raw(name: str) -> pd.DataFrame:
    return pd.read_csv(RAW_DIR / f"{name}.csv", dtype=str, keep_default_na=False, na_values=[""])


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.2f}%" if d else "n/a"


def md_table(headers: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return out


def phone_key(s: pd.Series) -> pd.Series:
    return s.str.replace(r"\D", "", regex=True).str[-10:]


def write_data_card() -> None:
    t = {name: read_raw(name) for name in CSV_FILES}
    cust, regs = t["customers"], t["warranty_registrations"]
    tk, ev, pairs = t["service_tickets"], t["ticket_events"], t["duplicate_pairs"]
    drift_keys = list(DRIFT_TO_CLEAN)

    # --- customers
    group_sizes = phone_key(cust["phone"]).value_counts()
    dup_rows = int((group_sizes - 1).sum())
    dup_groups = int((group_sizes > 1).sum())
    max_rows_per_person = int(group_sizes.max())
    phone_formats = {
        "`XXXXXXXXXX` (clean)": int(cust["phone"].str.fullmatch(r"[6-9]\d{9}").sum()),
        "`+91-XXXXXXXXXX`": int(cust["phone"].str.fullmatch(r"\+91-\d{10}").sum()),
        "`0XXXXXXXXXX`": int(cust["phone"].str.fullmatch(r"0\d{10}").sum()),
        "`XXXXX XXXXX`": int(cust["phone"].str.fullmatch(r"\d{5} \d{5}").sum()),
    }
    null_email = int(cust["email"].isna().sum())
    pv = (pairs.merge(cust.add_prefix("o_"), left_on="original_customer_id", right_on="o_customer_id")
               .merge(cust.add_prefix("d_"), left_on="duplicate_customer_id", right_on="d_customer_id"))
    pairs_phone_match = int((phone_key(pv["o_phone"]) == phone_key(pv["d_phone"])).sum())
    pairs_name_differs = int((pv["o_full_name"] != pv["d_full_name"]).sum())
    pairs_same_email = int((pv["o_email"] == pv["d_email"]).sum())
    pairs_same_distributor = int((pv["o_distributor_id"] == pv["d_distributor_id"]).sum())
    name_kinds = pairs["variant_type"].str.extract(r"name:(\w+)")[0].value_counts().sort_index()
    same_name_rows = int(cust["full_name"].duplicated(keep=False).sum())

    # --- warranty_registrations
    pdate = regs["purchase_date"]
    date_formats = {
        "DD/MM/YYYY": int(pdate.str.fullmatch(r"\d{2}/\d{2}/\d{4}").sum()),
        "YYYY-MM-DD": int(pdate.str.fullmatch(r"\d{4}-\d{2}-\d{2}").sum()),
        "DD-Mon-YY": int(pdate.str.fullmatch(r"\d{2}-[A-Z][a-z]{2}-\d{2}").sum()),
    }
    dm = pdate.str.extract(r"^(\d{2})/(\d{2})/\d{4}$").dropna().astype(int)
    ambiguous_dates = int(((dm[0] <= 12) & (dm[0] != dm[1])).sum())
    null_serial = int(regs["serial_no"].isna().sum())

    # --- service_tickets
    drifted_mask = ~tk["status"].isin(CLEAN_STATUSES)
    ticket_drift = int(drifted_mask.sum())
    ticket_drift_labels = tk.loc[drifted_mask, "status"].value_counts().sort_index()
    opened = pd.to_datetime(tk["opened_at"], format=TS_FORMAT)
    closed = pd.to_datetime(tk["closed_at"], format=TS_FORMAT)
    has_closed_at = int(closed.notna().sum())
    closed_before = int((closed < opened).sum())
    notes = tk["tech_notes"].dropna()
    notes_with_phone = int(notes.str.contains(NOTE_PHONE_REGEX, regex=True).sum())
    norm_status = tk["status"].map(lambda s: DRIFT_TO_CLEAN.get(s, s))
    status_mix = norm_status.value_counts()
    is_open = norm_status != "closed"
    recent = opened >= REFERENCE_DATE - timedelta(days=RECENT_DAYS)
    n_closed, n_open = int((~is_open).sum()), int(is_open.sum())
    open_recent = int((is_open & recent).sum())
    close_reasons = tk["close_reason"].value_counts().sort_index()
    reason_not_closed = int((tk["close_reason"].notna() & is_open).sum())

    # --- ticket_events
    n_status_values = int(ev["from_status"].notna().sum() + ev["to_status"].notna().sum())
    from_drift = int(ev["from_status"].isin(drift_keys).sum())
    to_drift = int(ev["to_status"].isin(drift_keys).sum())
    last = ev.sort_values(["ticket_id", "ts", "event_id"]).groupby("ticket_id").tail(1)
    last_drift = int(last["to_status"].isin(drift_keys).sum())
    event_drift_labels = (pd.concat([ev["from_status"], ev["to_status"]])
                          .loc[lambda s: s.isin(drift_keys)].value_counts().sort_index())

    def clean(v):
        return None if pd.isna(v) else DRIFT_TO_CLEAN.get(v, v)

    transitions = [(clean(f), clean(to)) for f, to in zip(ev["from_status"], ev["to_status"])]
    reason_by_ticket = dict(zip(tk["ticket_id"], tk["close_reason"]))

    def is_illegal(tr, ticket_id) -> bool:
        if tr not in LEGAL_TRANSITIONS:
            return True
        return tr == CANCEL_TRANSITION and pd.isna(reason_by_ticket.get(ticket_id))

    illegal_mask = [is_illegal(tr, tid) for tr, tid in zip(transitions, ev["ticket_id"])]
    remote_fix_tickets = int(ev.loc[[tr == ("assigned", "resolved") for tr in transitions], "ticket_id"].nunique())
    cancelled_events = sum(tr == CANCEL_TRANSITION and not bad for tr, bad in zip(transitions, illegal_mask))

    # --- loops (measured on normalised labels)
    evn = ev.assign(from_clean=[f for f, _ in transitions], to_clean=[to for _, to in transitions],
                    ts_dt=pd.to_datetime(ev["ts"], format=TS_FORMAT))
    evn = evn.sort_values(["ticket_id", "ts", "event_id"])
    reopens_per_ticket = (evn["to_clean"] == "reopened").groupby(evn["ticket_id"]).sum()
    bounces_per_ticket = ((evn["from_clean"] == "awaiting_part") & (evn["to_clean"] == "in_progress")) \
        .groupby(evn["ticket_id"]).sum()
    closed_ids = set(tk.loc[~is_open, "ticket_id"])
    tickets_1_reopen = int((reopens_per_ticket == 1).sum())
    tickets_2plus_reopens = int((reopens_per_ticket >= 2).sum())
    closed_with_reopen = int(((reopens_per_ticket >= 1) & reopens_per_ticket.index.isin(closed_ids)).sum())
    tickets_1_bounce = int((bounces_per_ticket == 1).sum())
    tickets_2plus_bounces = int((bounces_per_ticket >= 2).sum())
    evn["prev_ts"] = evn.groupby("ticket_id")["ts_dt"].shift()
    after_close = evn[(evn["from_clean"] == "closed") & (evn["to_clean"] == "reopened")]
    reopen_gap_days = (after_close["ts_dt"] - after_close["prev_ts"]).dt.total_seconds() / 86_400
    reopens_after_close = len(after_close)
    reopens_within_30 = int((reopen_gap_days <= 30).sum())
    illegal_events = sum(illegal_mask)
    illegal_tickets = int(ev.loc[illegal_mask, "ticket_id"].nunique())
    illegal_pairs = sorted(Counter(tr for tr, bad in zip(transitions, illegal_mask) if bad).items(),
                           key=lambda kv: (-kv[1], kv[0][0] or "", kv[0][1]))

    # --- integrity checks (all should be 0)
    m = tk.merge(cust[["customer_id", "distributor_id"]], on="customer_id", suffixes=("", "_cust"))
    dist_mismatch = int((m["distributor_id"] != m["distributor_id_cust"]).sum())
    r = tk.merge(regs[["registration_id", "customer_id"]], on="registration_id", suffixes=("", "_reg"))
    reg_mismatch = int((r["customer_id"] != r["customer_id_reg"]).sum())
    s = tk[["ticket_id", "status"]].merge(last[["ticket_id", "to_status"]], on="ticket_id", how="left")
    status_mismatch = int((s["status"] != s["to_status"]).sum())
    n_events = ev.groupby("ticket_id").size()
    version = tk.set_index("ticket_id")["version"].astype(int)
    version_mismatch = int((version != n_events.reindex(version.index).fillna(0).astype(int)).sum())

    # --- compose
    L = [
        "# DATA_CARD: Halden Appliances synthetic dataset",
        "",
        f"Generated by `data/generate.py` (seed {SEED}, fixed \"today\" = {REFERENCE_DATE:%Y-%m-%d}). "
        "Every count in this card is measured on the CSVs in `data/raw/` after they were written, "
        "not copied from the script's constants. \"Intended\" columns show the constants.",
        "",
        "## Files",
        "",
    ]
    L += md_table(["file", "rows", "columns"],
                  [[f"`raw/{name}.csv`", f"{len(df):,}", ", ".join(f"`{c}`" for c in df.columns)]
                   for name, df in t.items()])
    L += [
        "",
        f"**Average events per ticket: {len(ev) / len(tk):.2f}** ({len(ev):,} events / {len(tk):,} tickets, "
        "creation event included).",
        "",
        "## Ticket outcomes",
        "",
    ]
    L += md_table(["measure", "value"], [
        ["tickets closed (labels normalised)", f"{n_closed:,} ({pct(n_closed, len(tk))})"],
        ["tickets open", f"{n_open:,} ({pct(n_open, len(tk))})"],
        [f"open tickets opened in the last {RECENT_DAYS} days", f"{open_recent:,} ({pct(open_recent, n_open)} of open)"],
        [f"open rate, tickets opened in the last {RECENT_DAYS} days",
         f"{pct(open_recent, int(recent.sum()))} of {int(recent.sum()):,}"],
        [f"open rate, tickets opened earlier", f"{pct(n_open - open_recent, int((~recent).sum()))} of {int((~recent).sum()):,}"],
        ["remote fixes (an assigned -> resolved event)", f"{remote_fix_tickets:,}"],
        ["legal cancels (new -> closed with close_reason)", f"{cancelled_events:,}"],
    ])
    L += ["", "**close_reason**", ""]
    L += md_table(["close_reason", "tickets"], [[f"`{k}`", f"{v:,}"] for k, v in close_reasons.items()])
    L += ["", "## Loops", ""]
    L += md_table(["loop", "tickets", "share of all tickets", "note"], [
        ["exactly 1 reopen", f"{tickets_1_reopen:,}", pct(tickets_1_reopen, len(tk)), ""],
        ["2+ reopens", f"{tickets_2plus_reopens:,}", pct(tickets_2plus_reopens, len(tk)), "target ~1.5%"],
        ["closed tickets with 1+ reopen", f"{closed_with_reopen:,}", pct(closed_with_reopen, len(tk)),
         f"{pct(closed_with_reopen, n_closed)} of {n_closed:,} closed tickets (target ~10%)"],
        ["exactly 1 part bounce", f"{tickets_1_bounce:,}", pct(tickets_1_bounce, len(tk)), ""],
        ["2+ part bounces", f"{tickets_2plus_bounces:,}", pct(tickets_2plus_bounces, len(tk)), "target ~3%"],
    ])
    L += [
        "",
        "A reopen is an event with `to_status` = reopened. A part bounce is an awaiting_part -> in_progress "
        f"event. Reopens straight after a close: {reopens_after_close:,}, of which {reopens_within_30:,} "
        f"({pct(reopens_within_30, reopens_after_close)}) come within 30 days of the close and "
        f"{reopens_after_close - reopens_within_30:,} come later (up to ~120 days).",
    ]
    L += [
        "",
        "## Interpretations used",
        "",
        f"- **\"5% duplicate people\"** = 5% of the {N_CUSTOMERS:,} customer **rows**: "
        f"{N_UNIQUE_PEOPLE:,} unique people + {N_DUPLICATES} extra rows. Each extra row duplicates a "
        "*different* person, so no person appears more than twice. The duplicate row has a new "
        "`customer_id`, a later `created_at`, the same distributor/city/pincode, the phone in a variant "
        "format (`+91-XXXXXXXXXX`, `0XXXXXXXXXX` or `XXXXX XXXXX`, rotated), and one small name change "
        f"(initial, one-letter typo, UPPERCASE, or shortened first name). About {DUP_SAME_EMAIL_RATE:.0%} keep "
        "the original email; the rest get a different one. Original rows always have a clean 10-digit phone, "
        "and no two different people share a phone. Answer key: `raw/duplicate_pairs.csv`.",
        f"- **Null email** ({NULL_EMAIL_RATE:.0%}) is drawn from all {N_CUSTOMERS:,} rows, so it can hit duplicates too.",
        "- **purchase_date** uses one of three formats per row, chosen uniformly at random: "
        "`DD/MM/YYYY`, `YYYY-MM-DD`, `DD-Mon-YY` (e.g. `12-Mar-21`). The raw format is the defect; "
        "the underlying dates are valid.",
        "- **Events**: the first event of every ticket is the creation event (`from_status` empty, "
        "`to_status` = `new`, actor `system`). `version` = number of events for the ticket; "
        "`updated_at` = last event's `ts`; `opened_at` = first event's `ts`.",
        f"- **Outcomes**: each ticket is generated open with probability {OPEN_SHARE:.0%}, else closed. "
        f"{OPEN_RECENT_SHARE:.0%} of open tickets get an `opened_at` in the last {RECENT_DAYS} days; the rest "
        "are a stale backlog. Closed tickets are closed by an on-site visit, a remote fix "
        "(new -> assigned -> resolved -> closed) or a cancel (new -> closed with `close_reason` = "
        "`duplicate`, `invalid` or `customer_cancelled`). A ticket whose events would run past \"today\" "
        "is cut at that point, so a few intended-closed tickets end open.",
        f"- **Loops**: on-site and remote-fix closes are reopened with probability {REOPEN_RATE:.0%}, and each "
        f"reopen is followed by another with probability {REOPEN_AGAIN_RATE:.0%}. Cancels never reopen. "
        f"{REOPEN_AFTER_CLOSE_RATE:.0%} of reopens follow a `closed` event; the rest follow `resolved` "
        f"directly. {REOPEN_WITHIN_30_DAYS_SHARE:.0%} of reopen gaps are 1-30 days and the rest 30-120 days, "
        "so a 30-day first-time-fix window misses some. Every reopen is redone with a visit. Each visit "
        f"bounces awaiting_part <-> in_progress with probability {PART_LOOP_RATE:.0%}, and each bounce is "
        f"followed by another with probability {PART_LOOP_AGAIN_RATE:.0%}.",
        "- **close_reason** is set only on legal cancels. It is empty for every other ticket, including "
        "planted illegal new -> closed jumps.",
        "- **Ticket status** always equals the label in its last event's `to_status` (drifted or clean). "
        "`closed_at` is set only when the ticket is currently closed.",
        f"- **Ticket status drift** = {TICKET_STATUS_DRIFT_RATE:.0%} of all tickets, applied only to tickets whose "
        "true status has a drifted label (closed, awaiting_part, resolved, reopened). The drifted label is "
        "also written into that ticket's last event.",
        f"- **Event status drift** = {EVENT_STATUS_DRIFT_RATE:.0%} of all non-null status values in "
        "`ticket_events` (`from_status` + `to_status`). This includes the last-event labels forced by "
        "ticket drift. Values are drifted independently, so an event's `to_status` and the next event's "
        "`from_status` may use different labels for the same state.",
        f"- **closed_at before opened_at** = exactly {N_CLOSED_BEFORE_OPENED} tickets "
        f"({CLOSED_BEFORE_OPENED_RATE:.0%} of all {N_TICKETS:,}, about 2.5% of closed tickets), chosen among "
        "tickets that have a `closed_at`. `opened_at`, `updated_at` and the events stay correct; only "
        "`closed_at` is wrong.",
        f"- **Illegal transitions** = {ILLEGAL_TRANSITION_RATE:.0%} of events. Each affected ticket gets a path "
        "with exactly one illegal jump (e.g. new -> closed with no `close_reason`, or in_progress -> closed); "
        "the rest of its events are legal.",
        f"- **Phone in tech_notes** = {NOTE_PHONE_RATE:.0%} of non-null notes. Notes are empty for tickets that "
        "never had a technician assigned (still `new`, or cancelled). That is not a defect.",
        "- Some different people share an exact full name by chance (Faker collisions). That is noise, "
        f"not an injected defect: {same_name_rows:,} rows share their exact `full_name` with another row.",
        "",
        "## Injected defects (answer key)",
        "",
    ]
    L += md_table(
        ["table", "defect", "intended", "exact count (measured)", "measured rate", "how to detect"],
        [
            ["customers", "duplicate people", f"{DUPLICATE_ROW_RATE:.0%} of rows = {N_DUPLICATES}",
             f"{dup_rows} extra rows in {dup_groups} people", pct(dup_rows, len(cust)),
             "Normalise phone (strip non-digits, keep last 10). Rows sharing a key are the same person. "
             "Names differ slightly, so exact-name matching misses them."],
            ["customers", "null email", f"{NULL_EMAIL_RATE:.0%} = {N_NULL_EMAILS}", null_email,
             pct(null_email, len(cust)), "`email` is empty / NULL."],
            ["warranty_registrations", "null serial_no", f"{NULL_SERIAL_RATE:.0%} = {N_NULL_SERIALS}",
             null_serial, pct(null_serial, len(regs)), "`serial_no` is empty / NULL."],
            ["warranty_registrations", "mixed purchase_date formats", "3 formats, ~1/3 each",
             " / ".join(f"{k}: {v:,}" for k, v in date_formats.items()), "see breakdown",
             "Classify by pattern (`NN/NN/NNNN`, `NNNN-NN-NN`, `NN-Mon-NN`) and parse each pattern "
             "explicitly. Don't let a parser guess MM/DD."],
            ["service_tickets", "status vocabulary drift", f"{TICKET_STATUS_DRIFT_RATE:.0%} = {N_TICKET_DRIFT:,}",
             f"{ticket_drift:,}", pct(ticket_drift, len(tk)),
             "`status` not in the clean vocabulary below. Map with the drift table."],
            ["service_tickets", "closed_at before opened_at",
             f"exactly {N_CLOSED_BEFORE_OPENED} (2% of all, ~2.5% of closed)",
             closed_before,
             f"{pct(closed_before, len(tk))} of all {len(tk):,}; {pct(closed_before, has_closed_at)} of "
             f"{has_closed_at:,} with closed_at",
             "`closed_at < opened_at`."],
            ["service_tickets", "phone number in tech_notes", f"{NOTE_PHONE_RATE:.0%} of non-null notes",
             notes_with_phone, f"{pct(notes_with_phone, len(notes))} of {len(notes):,} notes",
             "Regex: optional `+91`/`+91-`/`+91 `/`0` prefix, then 10 digits starting 6-9, "
             "optional space after the 5th digit."],
            ["ticket_events", "status vocabulary drift", f"~{EVENT_STATUS_DRIFT_RATE:.0%} of status values",
             f"{from_drift + to_drift:,} values ({from_drift:,} from_status, {to_drift:,} to_status)",
             f"{pct(from_drift + to_drift, n_status_values)} of {n_status_values:,} non-null values",
             "`from_status` / `to_status` not in the clean vocabulary."],
            ["ticket_events", "illegal transitions", f"~{ILLEGAL_TRANSITION_RATE:.0%} of events",
             f"{illegal_events:,} events in {illegal_tickets:,} tickets", pct(illegal_events, len(ev)),
             "Map drifted labels to clean ones, then anti-join (`from_status`, `to_status`) against the "
             "legal transition list below. new -> closed is legal only if the ticket's `close_reason` is "
             "set. Creation events have empty `from_status`."],
        ],
    )
    L += ["", "## Breakdowns", "", "**customers.phone formats** (all rows)", ""]
    L += md_table(["format", "rows"], [[k, f"{v:,}"] for k, v in phone_formats.items()])
    L += [
        "",
        f"Duplicate pairs in `duplicate_pairs.csv`: {len(pairs)}. Most rows for one person (by phone key): "
        f"{max_rows_per_person}. Pairs whose phone keys match: {pairs_phone_match}. Pairs whose names differ: "
        f"{pairs_name_differs}. Pairs with the same email: {pairs_same_email}. "
        f"Pairs with the same distributor: {pairs_same_distributor}.",
        "",
        "**Name variation per duplicate pair**",
        "",
    ]
    L += md_table(["name variant", "pairs"], [[k, v] for k, v in name_kinds.items()])
    L += ["", "**warranty_registrations.purchase_date formats**", ""]
    L += md_table(["format", "rows", "share"], [[k, f"{v:,}", pct(v, len(regs))] for k, v in date_formats.items()])
    L += [
        "",
        f"Ambiguous `DD/MM/YYYY` rows (day <= 12 and day != month, so a MM/DD parser gives a wrong but "
        f"valid date): {ambiguous_dates:,}.",
        "",
        "**service_tickets.status drifted labels**",
        "",
    ]
    L += md_table(["label", "tickets"], [[f"`{k}`", f"{v:,}"] for k, v in ticket_drift_labels.items()])
    L += ["", "**ticket_events drifted labels** (from_status + to_status)", ""]
    L += md_table(["label", "values"], [[f"`{k}`", f"{v:,}"] for k, v in event_drift_labels.items()])
    L += [
        "",
        f"Of the drifted `to_status` values, {last_drift:,} are on a ticket's last event (they match the "
        "ticket's drifted status). The rest are independent event-level drift.",
        "",
        "**Illegal transitions by pair** (after normalising labels)",
        "",
    ]
    L += md_table(["from_status", "to_status", "events"],
                  [[f"`{f or '(empty)'}`", f"`{to}`", f"{n:,}"] for (f, to), n in illegal_pairs])
    L += ["", "**Ticket status mix** (labels normalised)", ""]
    L += md_table(["status", "tickets", "share"],
                  [[f"`{k}`", f"{status_mix.get(k, 0):,}", pct(int(status_mix.get(k, 0)), len(tk))]
                   for k in CLEAN_STATUSES])
    L += ["", "## Integrity checks (measured, should all be 0)", ""]
    L += md_table(["check", "violations"], [
        ["ticket `distributor_id` != customer's `distributor_id`", dist_mismatch],
        ["ticket `customer_id` != registration's `customer_id`", reg_mismatch],
        ["ticket `status` != last event's `to_status`", status_mismatch],
        ["ticket `version` != number of events", version_mismatch],
        ["`close_reason` set on a ticket that is not closed", reason_not_closed],
    ])
    L += ["", "## Reference vocabularies", "", "Clean statuses: " + ", ".join(f"`{s}`" for s in CLEAN_STATUSES), ""]
    L += md_table(["drifted label", "means"], [[f"`{k}`", f"`{v}`"] for k, v in DRIFT_TO_CLEAN.items()])
    L += ["", "Legal transitions (anything else is illegal):", ""]
    L += md_table(["from_status", "to_status", "condition"],
                  [[f"`{f or '(empty)'}`", f"`{to}`",
                    "only when the ticket's `close_reason` is set (cancel)" if (f, to) == CANCEL_TRANSITION
                    else "remote fix, no visit" if (f, to) == ("assigned", "resolved") else ""]
                   for f, to in sorted(LEGAL_TRANSITIONS, key=lambda p: (p[0] or "", p[1]))])
    L += ["", "Other columns: `priority` in " + ", ".join(f"`{p}`" for p in PRIORITY_WEIGHTS)
          + "; `channel` in " + ", ".join(f"`{c}`" for c in CHANNEL_WEIGHTS)
          + f"; technicians `TECH0001`-`TECH{N_TECHNICIANS:04d}` (each belongs to one distributor); "
          "event `actor` is `system`, `distributor_agent`, `customer` or a technician ID."]
    CARD_PATH.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")


# =============================================================================
# Main
# =============================================================================
def main() -> None:
    Faker.seed(SEED)
    random.seed(SEED)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    distributors = make_distributors()
    customers, duplicate_pairs, customer_lookup = make_customers(distributors)
    products = make_products()
    registrations, registration_lookup = make_warranty_registrations(customer_lookup, products)
    service_tickets, ticket_internal = make_service_tickets(
        registration_lookup, customer_lookup, products, distributors)
    ticket_events = make_ticket_events(ticket_internal)

    tables = {
        "distributors": distributors,
        "customers": customers,
        "products": products,
        "warranty_registrations": registrations,
        "service_tickets": service_tickets,
        "ticket_events": ticket_events,
        "duplicate_pairs": duplicate_pairs,
    }
    for name in CSV_FILES:
        path = RAW_DIR / f"{name}.csv"
        tables[name].to_csv(path, index=False, lineterminator="\n", encoding="utf-8")
        print(f"{len(tables[name]):>7,} rows -> {path.relative_to(DATA_DIR.parent)}")

    write_data_card()
    print(f"answer key -> {CARD_PATH.relative_to(DATA_DIR.parent)}")


if __name__ == "__main__":
    main()
