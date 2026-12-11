"""Hostile mock of Halden's legacy CRM API.

Run from the repo root:

    uv run uvicorn mock_crm.app:app --app-dir week01-integrations --port 8000

Why not `week01-integrations.mock_crm.app:app`? Python module names cannot
contain hyphens, so that dotted path can never be imported. `--app-dir` puts
week01-integrations/ on sys.path, which makes `mock_crm` an ordinary package.
(Add --no-access-log if uvicorn's own access lines duplicate ours.)

Data: data/raw/customers.csv and data/raw/service_tickets.csv are loaded into
an in-memory DuckDB, every column as text, exactly as dirty as the CSVs are.
The CSVs are only read, never written. All changes live in memory and vanish
on restart.

Env vars (read once at startup; .env is NOT read):
    MOCK_API_KEYS  comma-separated valid keys   default "dev-key-1,dev-key-2"
    CHAOS_500      probability of a random 500  default 0.10
    CHAOS_503      probability of a random 503  default 0.05 (Retry-After: 3)
    LATENCY_MS     "min-max" or "n" ms delay    default "50-2000"
    CHAOS_HANG     probability that POST /v1/tickets saves the ticket and THEN
                   hangs before replying                default 0.05 (Day 4)
    HANG_S         how long that hang lasts, seconds    default 30

Idempotency (Day 4): POST /v1/tickets accepts an optional Idempotency-Key
header. Same key + same body -> the stored response, 200, Idempotent-Replayed:
true, nothing created. Same key + different body -> 422. Keys live in memory
for 24 hours and, like everything else here, vanish on restart.

Order of checks per request (GET /health skips all of them):
    log wrapper -> auth (401) -> rate limit (429) -> latency -> chaos (500/503) -> handler
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import logging
import math
import os
import random
import re
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import duckdb
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "data" / "raw"
CUSTOMERS_CSV = RAW_DIR / "customers.csv"
TICKETS_CSV = RAW_DIR / "service_tickets.csv"

TS_FORMAT = "%Y-%m-%d %H:%M:%S"
TS_REGEX = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}"
TS_PATTERN = re.compile(rf"^{TS_REGEX}$")

RATE_LIMIT = 30          # requests per key
RATE_WINDOW_S = 60.0     # rolling window
MAX_PAGE = 100
CHURN_EVERY_S = 10
CHURN_COUNT = 20
IDEMPOTENCY_TTL_S = 24 * 60 * 60


def _prob(name: str, default: float) -> float:
    raw = os.environ.get(name, str(default))
    try:
        return min(max(float(raw), 0.0), 1.0)
    except ValueError:
        raise RuntimeError(f"{name} must be a number between 0 and 1, got {raw!r}")


def _latency_range(raw: str) -> tuple[int, int]:
    try:
        if "-" in raw:
            lo, hi = (int(x.strip()) for x in raw.split("-", 1))
        else:
            lo = hi = int(raw.strip())
    except ValueError:
        raise RuntimeError(f"LATENCY_MS must look like '50-2000' or '100', got {raw!r}")
    if lo < 0 or hi < lo:
        raise RuntimeError(f"LATENCY_MS range is invalid: {raw!r}")
    return lo, hi


API_KEYS = {
    k.strip()
    for k in os.environ.get("MOCK_API_KEYS", "dev-key-1,dev-key-2").split(",")
    if k.strip()
}
CHAOS_500 = _prob("CHAOS_500", 0.10)
CHAOS_503 = _prob("CHAOS_503", 0.05)
LATENCY_MIN_MS, LATENCY_MAX_MS = _latency_range(os.environ.get("LATENCY_MS", "50-2000"))
CHAOS_HANG = _prob("CHAOS_HANG", 0.05)
try:
    HANG_S = max(0.0, float(os.environ.get("HANG_S", "30")))
except ValueError:
    raise RuntimeError(f"HANG_S must be a number of seconds, got {os.environ.get('HANG_S')!r}")

log = logging.getLogger("mock_crm")
if not log.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(_h)
log.setLevel(logging.INFO)
log.propagate = False


def now_ts() -> str:
    """The only way this app makes a timestamp: 'YYYY-MM-DD HH:MM:SS'."""
    return datetime.now().strftime(TS_FORMAT)


# --------------------------------------------------------------------------
# Database: one in-memory connection, one lock, held only for the query.
# --------------------------------------------------------------------------

con = duckdb.connect(":memory:")
db_lock = threading.Lock()


def _locked(fn: Callable[[duckdb.DuckDBPyConnection], Any]) -> Any:
    with db_lock:
        return fn(con)


async def db(fn: Callable[[duckdb.DuckDBPyConnection], Any]) -> Any:
    """Run fn(con) in a worker thread under the lock, so the event loop stays free."""
    return await asyncio.to_thread(_locked, fn)


def rows_as_dicts(cur: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _sql_path(p: Path) -> str:
    return "'" + str(p).replace("'", "''") + "'"


def load_data() -> None:
    for path in (CUSTOMERS_CSV, TICKETS_CSV):
        if not path.exists():
            raise RuntimeError(f"Missing data file: {path}")
    con.execute(
        f"CREATE TABLE customers AS SELECT * FROM "
        f"read_csv({_sql_path(CUSTOMERS_CSV)}, header=true, all_varchar=true)"
    )
    con.execute(
        f"CREATE TABLE service_tickets AS SELECT * FROM "
        f"read_csv({_sql_path(TICKETS_CSV)}, header=true, all_varchar=true)"
    )
    # Startup assertion: text sort == date sort only if every value is clean.
    # (Explicit check, not `assert`, so python -O can't strip it.)
    for table, col in (("customers", "created_at"), ("service_tickets", "updated_at")):
        bad = con.execute(
            f"SELECT count(*) FROM {table} "
            f"WHERE {col} IS NULL OR NOT regexp_full_match({col}, '{TS_REGEX}')"
        ).fetchone()[0]
        if bad:
            sample = con.execute(
                f"SELECT {col} FROM {table} "
                f"WHERE {col} IS NULL OR NOT regexp_full_match({col}, '{TS_REGEX}') LIMIT 3"
            ).fetchall()
            raise RuntimeError(
                f"{table}.{col}: {bad} values don't match 'YYYY-MM-DD HH:MM:SS', "
                f"e.g. {[s[0] for s in sample]}"
            )


def _next_id(c: duckdb.DuckDBPyConnection, table: str, col: str, prefix: str, width: int) -> str:
    n = c.execute(
        f"SELECT coalesce(max(TRY_CAST(substr({col}, {len(prefix) + 1}) AS BIGINT)), 0) FROM {table}"
    ).fetchone()[0]
    return f"{prefix}{n + 1:0{width}d}"


# --------------------------------------------------------------------------
# Background churn: data changes while you sync.
# --------------------------------------------------------------------------

def _churn(c: duckdb.DuckDBPyConnection) -> None:
    c.execute(
        """
        UPDATE service_tickets
        SET updated_at = ?,
            version = CAST(coalesce(TRY_CAST(version AS BIGINT), 0) + 1 AS VARCHAR)
        WHERE ticket_id IN (
            SELECT ticket_id FROM service_tickets ORDER BY random() LIMIT ?
        )
        """,
        [now_ts(), CHURN_COUNT],
    )


async def churn_loop() -> None:
    while True:
        await asyncio.sleep(CHURN_EVERY_S)
        try:
            await db(_churn)
        except Exception:  # never let the churner die silently
            log.exception("churn failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    load_data()
    log.info(
        "mock_crm ready: keys=%d chaos_500=%.2f chaos_503=%.2f latency=%d-%dms "
        "chaos_hang=%.2f hang=%.0fs",
        len(API_KEYS), CHAOS_500, CHAOS_503, LATENCY_MIN_MS, LATENCY_MAX_MS,
        CHAOS_HANG, HANG_S,
    )
    task = asyncio.create_task(churn_loop())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="Halden legacy CRM (mock)", lifespan=lifespan)


# --------------------------------------------------------------------------
# Hostility middleware
# --------------------------------------------------------------------------

_hits: dict[str, deque[float]] = defaultdict(deque)  # touched only on the event loop


def _key_tail(key: str | None) -> str:
    return key[-4:] if key else "----"


@app.middleware("http")
async def hostile(request: Request, call_next):
    start = time.perf_counter()
    key = request.headers.get("x-api-key")
    status = 500
    try:
        response = await _hostile_inner(request, call_next, key)
        status = response.status_code
        return response
    finally:
        ms = (time.perf_counter() - start) * 1000
        path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        log.info("%s %s %d %.0fms key=%s", request.method, path, status, ms, _key_tail(key))


async def _hostile_inner(request: Request, call_next, key: str | None):
    if request.url.path == "/health":
        return await call_next(request)

    # 1. Auth
    if not key or key not in API_KEYS:
        return JSONResponse({"detail": "Invalid or missing API key"}, status_code=401)

    # 2. Rate limit: rolling 60s window per key. Rejected requests don't consume a slot.
    now = time.monotonic()
    hits = _hits[key]
    while hits and now - hits[0] >= RATE_WINDOW_S:
        hits.popleft()
    if len(hits) >= RATE_LIMIT:
        reset = max(1, math.ceil(hits[0] + RATE_WINDOW_S - now))
        return JSONResponse(
            {"detail": "Rate limit exceeded"},
            status_code=429,
            headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset)},
        )
    hits.append(now)
    rl_headers = {"X-RateLimit-Remaining": str(RATE_LIMIT - len(hits))}

    # 3. Latency: before any DB lock is taken.
    if LATENCY_MAX_MS > 0:
        await asyncio.sleep(random.randint(LATENCY_MIN_MS, LATENCY_MAX_MS) / 1000)

    # 4. Chaos (the handler never runs, so a chaotic POST writes nothing).
    roll = random.random()
    if roll < CHAOS_500:
        return JSONResponse({"detail": "Internal Server Error"}, status_code=500, headers=rl_headers)
    if roll < CHAOS_500 + CHAOS_503:
        return JSONResponse(
            {"detail": "Service Unavailable"},
            status_code=503,
            headers={**rl_headers, "Retry-After": "3"},
        )

    # 5. Real handler
    response = await call_next(request)
    for k, v in rl_headers.items():
        response.headers[k] = v
    return response


# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------

@app.get("/health")
async def health():
    def q(c):
        return {
            "customers": c.execute("SELECT count(*) FROM customers").fetchone()[0],
            "service_tickets": c.execute("SELECT count(*) FROM service_tickets").fetchone()[0],
        }
    return {"status": "ok", "rows": await db(q)}


# ---- customers: offset pagination (deliberately fragile) -----------------

class CustomerIn(BaseModel):
    distributor_id: str | None = None
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None
    city: str | None = None
    pincode: str | None = None


@app.get("/v1/customers")
async def list_customers(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=MAX_PAGE),
):
    offset = (page - 1) * page_size

    def q(c):
        total = c.execute("SELECT count(*) FROM customers").fetchone()[0]
        # customer_id DESC only breaks exact ties, so page contents are repeatable
        # and any duplicates/skips you see come from inserts, not randomness.
        cur = c.execute(
            "SELECT * FROM customers ORDER BY created_at DESC, customer_id DESC "
            "LIMIT ? OFFSET ?",
            [page_size, offset],
        )
        return total, rows_as_dicts(cur)

    total, data = await db(q)
    return {"data": data, "page": page, "page_size": page_size, "total": total}


@app.post("/v1/customers", status_code=201)
async def create_customer(body: CustomerIn):
    def q(c):
        cid = _next_id(c, "customers", "customer_id", "CUST", 5)
        c.execute(
            "INSERT INTO customers (customer_id, distributor_id, full_name, phone, email, "
            "city, pincode, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [cid, body.distributor_id, body.full_name, body.phone, body.email,
             body.city, body.pincode, now_ts()],
        )
        return rows_as_dicts(c.execute("SELECT * FROM customers WHERE customer_id = ?", [cid]))[0]

    return await db(q)


# ---- tickets: cursor pagination ------------------------------------------

class TicketIn(BaseModel):
    customer_id: str
    registration_id: str | None = None
    distributor_id: str | None = None
    status: str = "new"
    priority: str = "medium"
    technician_id: str | None = None
    issue_category: str | None = None
    tech_notes: str | None = None


def encode_cursor(updated_at: str, ticket_id: str) -> str:
    return base64.urlsafe_b64encode(f"{updated_at}|{ticket_id}".encode()).decode()


def decode_cursor(cursor: str) -> tuple[str, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        updated_at, ticket_id = raw.split("|", 1)
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise HTTPException(400, "Invalid cursor")
    if not TS_PATTERN.match(updated_at) or not ticket_id:
        raise HTTPException(400, "Invalid cursor")
    return updated_at, ticket_id


@app.get("/v1/tickets")
async def list_tickets(
    updated_since: str | None = None,
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=MAX_PAGE),
):
    if updated_since is not None and not TS_PATTERN.match(updated_since):
        raise HTTPException(400, "updated_since must be 'YYYY-MM-DD HH:MM:SS'")

    where, params = [], []
    if updated_since is not None:
        where.append("updated_at >= ?")
        params.append(updated_since)
    if cursor is not None:
        c_upd, c_id = decode_cursor(cursor)
        where.append("(updated_at > ? OR (updated_at = ? AND ticket_id > ?))")
        params += [c_upd, c_upd, c_id]
    sql = "SELECT * FROM service_tickets"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY updated_at, ticket_id LIMIT ?"
    params.append(limit + 1)  # one extra row tells us whether another page exists

    data = await db(lambda c: rows_as_dicts(c.execute(sql, params)))
    next_cursor = None
    if len(data) > limit:
        data = data[:limit]
        last = data[-1]
        next_cursor = encode_cursor(last["updated_at"], last["ticket_id"])
    return {"data": data, "next_cursor": next_cursor}


@app.get("/v1/tickets/{ticket_id}")
async def get_ticket(ticket_id: str):
    rows = await db(
        lambda c: rows_as_dicts(c.execute("SELECT * FROM service_tickets WHERE ticket_id = ?", [ticket_id]))
    )
    if not rows:
        raise HTTPException(404, f"Ticket {ticket_id} not found")
    return rows[0]


# key -> (sha256 of the request body, the 201 response body, created_at monotonic).
# Read and written only inside db() calls, so db_lock guards it too: check-then-
# create is one atomic step, and two racing requests with one key can't both create.
_idempotency: dict[str, tuple[str, dict[str, Any], float]] = {}


def _body_hash(body: TicketIn) -> str:
    # Hash the parsed body in a canonical form (sorted keys, defaults filled in),
    # so the same request sent with different whitespace or key order still matches.
    canonical = json.dumps(body.model_dump(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


@app.post("/v1/tickets", status_code=201)
async def create_ticket(
    body: TicketIn,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
):
    body_hash = _body_hash(body) if idempotency_key else None

    def q(c):
        # Returns (outcome, row): "created", "replay" or "conflict".
        if idempotency_key:
            hit = _idempotency.get(idempotency_key)
            if hit and time.monotonic() - hit[2] < IDEMPOTENCY_TTL_S:
                stored_hash, stored_row, _ = hit
                if stored_hash != body_hash:
                    return "conflict", None
                return "replay", stored_row
            # Unknown or expired key: fall through and create.
        tid = _next_id(c, "service_tickets", "ticket_id", "TKT", 6)
        ts = now_ts()
        c.execute(
            "INSERT INTO service_tickets (ticket_id, customer_id, registration_id, distributor_id, "
            "status, priority, opened_at, updated_at, closed_at, close_reason, technician_id, "
            "issue_category, tech_notes, version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, '1')",
            [tid, body.customer_id, body.registration_id, body.distributor_id,
             body.status, body.priority, ts, ts, body.technician_id,
             body.issue_category, body.tech_notes],
        )
        row = rows_as_dicts(c.execute("SELECT * FROM service_tickets WHERE ticket_id = ?", [tid]))[0]
        if idempotency_key:
            # Same locked step as the insert, and BEFORE the hang below, so a
            # retry arriving while this request is still hanging finds the result.
            _idempotency[idempotency_key] = (body_hash, row, time.monotonic())
        return "created", row

    outcome, row = await db(q)
    if outcome == "conflict":
        raise HTTPException(422, "Idempotency-Key reused with a different request body")
    if outcome == "replay":
        log.info("IDEMPOTENT REPLAY key=%s -> %s", idempotency_key[:8], row["ticket_id"])
        return JSONResponse(row, status_code=200, headers={"Idempotent-Replayed": "true"})

    # Partial failure (Day 4): the ticket is already saved. Now go quiet, so a
    # client with a shorter timeout gives up without learning that it worked.
    if random.random() < CHAOS_HANG:
        log.info("CHAOS_HANG: %s saved, hanging %.0fs before replying", row["ticket_id"], HANG_S)
        await asyncio.sleep(HANG_S)
    return row
