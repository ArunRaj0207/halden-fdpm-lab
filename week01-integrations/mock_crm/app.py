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
    CHURN_EVERY_S  seconds between churn rounds, 0 = off  default 10 (Day 5)

Webhooks (Day 5): every status change (churn or POST /admin/emit) becomes a
ticket.updated event, POSTed by one background sender, in order, to:
    WEBHOOK_URL     default "http://127.0.0.1:8001/webhooks/halden"
    WEBHOOK_SECRET  HMAC-SHA256 key over f"{timestamp}.{raw_body}"   default "dev-webhook-secret"
Headers: X-Halden-Timestamp (unix seconds), X-Halden-Signature (hex).
Delivery: 10 s timeout; on timeout, connection error or non-2xx, retry up to 3
times (backoff 1 s, 2 s, 4 s + jitter), then log it DEAD and move on. Retries
re-sign with a fresh timestamp but keep the same event_id and body.
Failure dials, all off by default:
    WEBHOOK_DUP      1 = queue every event twice (same event_id)
    WEBHOOK_SHUFFLE  N = hold up to N events and send them in random order
                     (1/true = 10; flushes early after 0.5 s with no new event)
    WEBHOOK_BAD_SIG  probability that an attempt carries a corrupted signature

Test-only endpoints, no API key / rate limit / latency / chaos (like /health):
    POST /admin/emit?n=1000&tickets=100   n status changes spread over `tickets` tickets
    GET  /admin/ticket_state?ids=TKT1,TKT2   ticket_id, status, version (max 1000 ids)
    GET  /admin/webhook_stats             sender counters and queue size
    POST /admin/churn?every_s=N           (Day 7) change the churn interval at
                                          runtime; 0 = off. Takes effect at once.

Day 6:
    GET /v1/customers/{customer_id}   one customer, 404 if missing. Normal /v1
                   endpoint: auth, rate limit, latency and chaos all apply.
    POST /admin/bsp/send   test-only stand-in for a WhatsApp provider (BSP); no
                   API key / latency / chaos. Body {"to", "header", "body",
                   "ticket_id"}. header > 60 chars or body > 1024 chars -> 422.
                   Accepted messages are kept in memory -> 200 with a message_id.
        BSP_FAIL_RATE  probability that a valid send returns 500 instead
                       (nothing stored)                       default 0
    GET  /admin/bsp/sent                  count of accepted messages + last 20

Idempotency (Day 4): POST /v1/tickets accepts an optional Idempotency-Key
header. Same key + same body -> the stored response, 200, Idempotent-Replayed:
true, nothing created. Same key + different body -> 422. Keys live in memory
for 24 hours and, like everything else here, vanish on restart.

Order of checks per request (GET /health and /admin/* skip all of them):
    log wrapper -> auth (401) -> rate limit (429) -> latency -> chaos (500/503) -> handler
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import json
import logging
import math
import os
import random
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import duckdb
import httpx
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
try:
    CHURN_EVERY_S = max(0.0, float(os.environ.get("CHURN_EVERY_S", "10")))
except ValueError:
    raise RuntimeError(f"CHURN_EVERY_S must be a number of seconds, got {os.environ.get('CHURN_EVERY_S')!r}")

# ---- Webhooks (Day 5). 127.0.0.1, not localhost: the local proxy (LOG.md Day 3).
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"", "0", "false", "no", "off"}


def _shuffle_size(raw: str) -> int:
    raw = raw.strip().lower()
    if raw in _FALSE:
        return 0
    if raw in _TRUE:
        return 10
    try:
        n = int(raw)
    except ValueError:
        raise RuntimeError(f"WEBHOOK_SHUFFLE must be 0/1 or a buffer size >= 2, got {raw!r}")
    if n < 2:
        raise RuntimeError(f"WEBHOOK_SHUFFLE buffer size must be >= 2, got {n}")
    return n


WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "http://127.0.0.1:8001/webhooks/halden")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "dev-webhook-secret").encode()
WEBHOOK_TIMEOUT_S = 10.0
WEBHOOK_BACKOFF_S = (1.0, 2.0, 4.0)      # one entry per retry: 3 retries, 4 attempts in all
WEBHOOK_SHUFFLE_IDLE_S = 0.5
WEBHOOK_DUP = os.environ.get("WEBHOOK_DUP", "0").strip().lower() in _TRUE
WEBHOOK_SHUFFLE = _shuffle_size(os.environ.get("WEBHOOK_SHUFFLE", "0"))
WEBHOOK_BAD_SIG = _prob("WEBHOOK_BAD_SIG", 0.0)

# ---- BSP stand-in (Day 6)
BSP_FAIL_RATE = _prob("BSP_FAIL_RATE", 0.0)
BSP_HEADER_MAX = 60
BSP_BODY_MAX = 1024
BSP_SENT_SHOWN = 20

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

# Legal status path (Day 5). Churn and /admin/emit both go through
# _advance_many, which moves a ticket exactly one step and bumps version by 1.
STATUS_PATH = ("new", "assigned", "visit_scheduled", "in_progress", "resolved", "closed")
# Only tickets already on the path (and not closed) are picked. The CSV's dirty
# statuses ("CLOSED", "Resolved?", "awaiting_part", ...) are never touched.
PICKABLE = STATUS_PATH[:-1]


def next_status(status: str | None) -> str | None:
    if status == "closed":
        return "new"  # wrap; only an /admin/emit ticket set advances this far
    if status in PICKABLE:
        return STATUS_PATH[STATUS_PATH.index(status) + 1]
    return None       # off-path (dirty) status: leave it alone


def _as_int(v: Any) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _placeholders(n: int) -> str:
    return ",".join("?" * n)


def make_event(ticket_id: str, status: str, version: int) -> dict[str, Any]:
    return {
        "event_id": str(uuid.uuid4()),
        "type": "ticket.updated",
        "ticket_id": ticket_id,
        "status": status,
        "version": version,
        "occurred_at": datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z"),
    }


def _pick_tickets(c: duckdb.DuckDBPyConnection, k: int) -> list[str]:
    return [
        r[0] for r in c.execute(
            f"SELECT ticket_id FROM service_tickets WHERE status IN ({_placeholders(len(PICKABLE))}) "
            "ORDER BY random() LIMIT ?",
            [*PICKABLE, k],
        ).fetchall()
    ]


def _advance_many(c: duckdb.DuckDBPyConnection, ticket_ids: list[str]) -> list[dict[str, Any]]:
    """Advance each listed ticket one step, in list order; a ticket may appear
    many times. Returns one event per change, carrying status and version AFTER
    the change, in the order the changes happened. Call under db_lock."""
    if not ticket_ids:
        return []
    uniq = list(dict.fromkeys(ticket_ids))
    state = {
        tid: (status, _as_int(version))
        for tid, status, version in c.execute(
            f"SELECT ticket_id, status, version FROM service_tickets "
            f"WHERE ticket_id IN ({_placeholders(len(uniq))})",
            uniq,
        ).fetchall()
    }
    events: list[dict[str, Any]] = []
    for tid in ticket_ids:
        if tid not in state:
            continue
        status, version = state[tid]
        nxt = next_status(status)
        if nxt is None:
            continue
        state[tid] = (nxt, version + 1)
        events.append(make_event(tid, nxt, version + 1))
    touched = {e["ticket_id"] for e in events}
    ts = now_ts()
    c.executemany(
        """
        UPDATE service_tickets
        SET status = ?, version = ?, updated_at = ?,
            closed_at = CASE WHEN ? = 'closed' THEN ? WHEN ? = 'new' THEN NULL ELSE closed_at END
        WHERE ticket_id = ?
        """,
        [[st, str(v), ts, st, ts, st, tid]
         for tid, (st, v) in state.items() if tid in touched],
    )
    return events


def _churn(c: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    return _advance_many(c, _pick_tickets(c, CHURN_COUNT))


# Runtime churn interval (Day 7): starts at CHURN_EVERY_S, changed by
# POST /admin/churn. Setting the event wakes the loop so the new value applies
# at once instead of after the current sleep.
_churn_every_s = CHURN_EVERY_S
_churn_changed = asyncio.Event()


async def churn_loop() -> None:
    """One churn round every _churn_every_s seconds; 0 = paused until changed.
    A round already running when the interval changes still finishes."""
    if _churn_every_s <= 0:
        log.info("churn off (CHURN_EVERY_S=0)")
    while True:
        _churn_changed.clear()
        interval = _churn_every_s
        try:
            if interval <= 0:
                await _churn_changed.wait()
            else:
                await asyncio.wait_for(_churn_changed.wait(), interval)
            continue  # interval changed: start a fresh wait with the new value
        except asyncio.TimeoutError:
            pass      # the interval elapsed: churn
        try:
            enqueue_events(await db(_churn))
        except Exception:  # never let the churner die silently
            log.exception("churn failed")


# --------------------------------------------------------------------------
# Webhook sender (Day 5): one queue, one sender, so delivery order = change
# order unless a dial says otherwise. An event's retries finish before the
# next event goes, so one slow receiver stalls everything behind it.
# --------------------------------------------------------------------------

_wh_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
_wh_stats = {"events": 0, "queued": 0, "attempts": 0, "delivered": 0,
             "retries": 0, "dead": 0, "bad_sig_attempts": 0, "in_flight": 0}


def enqueue_events(events: list[dict[str, Any]]) -> None:
    for e in events:
        _wh_stats["events"] += 1
        for _ in range(2 if WEBHOOK_DUP else 1):
            _wh_queue.put_nowait(e)
            _wh_stats["queued"] += 1


def sign(timestamp: str, raw_body: bytes) -> str:
    """hex HMAC-SHA256 over f"{timestamp}.{raw_body}", keyed with WEBHOOK_SECRET."""
    return hmac.new(WEBHOOK_SECRET, timestamp.encode() + b"." + raw_body, hashlib.sha256).hexdigest()


async def _deliver(client: httpx.AsyncClient, event: dict[str, Any]) -> None:
    body = json.dumps(event, separators=(",", ":")).encode()  # these exact bytes are signed and sent
    attempts = len(WEBHOOK_BACKOFF_S) + 1
    for attempt in range(attempts):
        if attempt:
            _wh_stats["retries"] += 1
            await asyncio.sleep(WEBHOOK_BACKOFF_S[attempt - 1] + random.uniform(0, 0.25))
        ts = str(int(time.time()))
        sig = sign(ts, body)
        if WEBHOOK_BAD_SIG and random.random() < WEBHOOK_BAD_SIG:
            sig = sig[:-1] + ("0" if sig[-1] != "0" else "1")
            _wh_stats["bad_sig_attempts"] += 1
        _wh_stats["attempts"] += 1
        try:
            r = await client.post(
                WEBHOOK_URL,
                content=body,
                headers={"Content-Type": "application/json",
                         "X-Halden-Timestamp": ts, "X-Halden-Signature": sig},
            )
            if 200 <= r.status_code < 300:
                _wh_stats["delivered"] += 1
                return
            reason = f"HTTP {r.status_code}"
        except httpx.TimeoutException:
            reason = "timeout"
        except httpx.TransportError as exc:
            reason = type(exc).__name__
        log.info("WEBHOOK %s %s v%d attempt %d/%d failed: %s", event["event_id"][:8],
                 event["ticket_id"], event["version"], attempt + 1, attempts, reason)
    _wh_stats["dead"] += 1
    log.warning("WEBHOOK DEAD %s %s v%d after %d attempts", event["event_id"][:8],
                event["ticket_id"], event["version"], attempts)


async def webhook_sender() -> None:
    # trust_env=False: ignore http_proxy entirely for this local-only traffic.
    async with httpx.AsyncClient(timeout=WEBHOOK_TIMEOUT_S, trust_env=False) as client:
        while True:
            batch = [await _wh_queue.get()]
            if WEBHOOK_SHUFFLE:
                while len(batch) < WEBHOOK_SHUFFLE:
                    try:
                        batch.append(await asyncio.wait_for(_wh_queue.get(), WEBHOOK_SHUFFLE_IDLE_S))
                    except asyncio.TimeoutError:
                        break
                random.shuffle(batch)
            _wh_stats["in_flight"] = len(batch)
            for event in batch:
                try:
                    await _deliver(client, event)
                except Exception:
                    log.exception("webhook delivery crashed")
                _wh_stats["in_flight"] -= 1


@asynccontextmanager
async def lifespan(_: FastAPI):
    load_data()
    log.info(
        "mock_crm ready: keys=%d chaos_500=%.2f chaos_503=%.2f latency=%d-%dms "
        "chaos_hang=%.2f hang=%.0fs",
        len(API_KEYS), CHAOS_500, CHAOS_503, LATENCY_MIN_MS, LATENCY_MAX_MS,
        CHAOS_HANG, HANG_S,
    )
    log.info(
        "webhooks -> %s dup=%s shuffle=%d bad_sig=%.2f churn_every=%.0fs",
        WEBHOOK_URL, WEBHOOK_DUP, WEBHOOK_SHUFFLE, WEBHOOK_BAD_SIG, CHURN_EVERY_S,
    )
    log.info("bsp stand-in: fail_rate=%.2f", BSP_FAIL_RATE)
    tasks = [asyncio.create_task(churn_loop()), asyncio.create_task(webhook_sender())]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()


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
    if request.url.path == "/health" or request.url.path.startswith("/admin/"):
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


@app.get("/v1/customers/{customer_id}")
async def get_customer(customer_id: str):
    rows = await db(
        lambda c: rows_as_dicts(c.execute("SELECT * FROM customers WHERE customer_id = ?", [customer_id]))
    )
    if not rows:
        raise HTTPException(404, f"Customer {customer_id} not found")
    return rows[0]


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


# ---- test-only admin endpoints (Day 5): no auth, rate limit, latency or chaos

@app.post("/admin/emit")
async def admin_emit(
    n: int = Query(1, ge=1, le=100_000),
    tickets: int = Query(100, ge=1, le=5_000),
):
    """n status changes spread evenly over `tickets` random tickets, interleaved,
    so each ticket gets several changes in quick succession."""
    def q(c):
        ids = _pick_tickets(c, tickets)
        seq = [ids[i % len(ids)] for i in range(n)] if ids else []
        random.shuffle(seq)
        return len(ids), _advance_many(c, seq)

    k, events = await db(q)
    enqueue_events(events)
    return {"events": len(events), "tickets": k, "queue_size": _wh_queue.qsize()}


@app.get("/admin/ticket_state")
async def admin_ticket_state(ids: str):
    wanted = list(dict.fromkeys(t.strip() for t in ids.split(",") if t.strip()))
    if not wanted:
        raise HTTPException(400, "ids is empty")
    if len(wanted) > 1000:
        raise HTTPException(400, "at most 1000 ids per call")
    rows = await db(lambda c: c.execute(
        f"SELECT ticket_id, status, version FROM service_tickets "
        f"WHERE ticket_id IN ({_placeholders(len(wanted))})",
        wanted,
    ).fetchall())
    found = {tid for tid, _, _ in rows}
    return {
        "data": [{"ticket_id": t, "status": s, "version": _as_int(v)} for t, s, v in rows],
        "missing": [t for t in wanted if t not in found],
    }


@app.get("/admin/webhook_stats")
async def admin_webhook_stats():
    return {
        **_wh_stats,
        "queue_size": _wh_queue.qsize(),
        "dials": {"dup": WEBHOOK_DUP, "shuffle": WEBHOOK_SHUFFLE, "bad_sig": WEBHOOK_BAD_SIG},
        "churn_every_s": _churn_every_s,
    }


@app.post("/admin/churn")
async def admin_churn(every_s: float = Query(..., ge=0, le=86_400)):
    """Day 7: change the churn interval at runtime; 0 = off. Test-only, like
    /health: no API key, rate limit, latency or chaos."""
    global _churn_every_s
    _churn_every_s = every_s
    _churn_changed.set()
    log.info("churn interval set to %gs%s", every_s, " (off)" if every_s == 0 else "")
    return {"churn_every_s": every_s}


# ---- BSP stand-in (Day 6): a fake WhatsApp provider, test-only like /admin/*

class BspSendIn(BaseModel):
    to: str
    header: str
    body: str
    ticket_id: str


# Touched only on the event loop (no await between read and write), so no lock.
_bsp_sent: list[dict[str, Any]] = []


@app.post("/admin/bsp/send")
async def admin_bsp_send(msg: BspSendIn):
    # Validate first: a too-long message is the caller's bug, so it always gets
    # a 422, never a random 500. Lengths are in characters, not bytes.
    problems = []
    if len(msg.header) > BSP_HEADER_MAX:
        problems.append(f"header is {len(msg.header)} characters; the limit is {BSP_HEADER_MAX}")
    if len(msg.body) > BSP_BODY_MAX:
        problems.append(f"body is {len(msg.body)} characters; the limit is {BSP_BODY_MAX}")
    if problems:
        raise HTTPException(422, "Message rejected: " + "; ".join(problems))

    if BSP_FAIL_RATE and random.random() < BSP_FAIL_RATE:
        log.info("BSP FAIL (dial) to=%s ticket=%s", msg.to, msg.ticket_id)
        return JSONResponse({"detail": "BSP internal error"}, status_code=500)

    record = {
        "message_id": str(uuid.uuid4()),
        "accepted_at": now_ts(),
        **msg.model_dump(),
    }
    _bsp_sent.append(record)
    return {"message_id": record["message_id"], "status": "accepted"}


@app.get("/admin/bsp/sent")
async def admin_bsp_sent():
    return {"count": len(_bsp_sent), "last": _bsp_sent[-BSP_SENT_SHOWN:]}
