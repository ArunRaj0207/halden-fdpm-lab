"""Day 5 webhook receiver, version 2: verify, store, ack, then process.

Run from the repo root (stop v1 first; same port):

    uv run uvicorn webhooks.receiver_v2:app --app-dir week01-integrations --host 127.0.0.1 --port 8001

Request path (POST /webhooks/halden), nothing else happens in the request:
    1. HMAC-SHA256 over f"{X-Halden-Timestamp}.{raw_body}" with WEBHOOK_SECRET,
       compared with hmac.compare_digest; timestamp must be within 300 s.
       Any failure -> 401 {"detail": "unauthorized"}. The reason is only logged
       and stored in the `rejected` table, never returned.
    2. INSERT INTO inbox ... ON CONFLICT (event_id) DO NOTHING. A conflict is a
       duplicate delivery: counted, otherwise ignored.
    3. 202.

Background worker: takes unprocessed inbox rows in arrival order (seq), and per
event, in ONE transaction: apply to ticket_status only if event.version is
newer than what is stored (append one messages_sent row only then; otherwise
count stale_skipped), and set processed_at.

Env vars:
    WEBHOOK_SECRET  default "dev-webhook-secret" (must match the mock)
    RECEIVER_DB     default week01-integrations/webhooks/halden_webhooks_v2.duckdb
                    (separate from v1's file, so the two runs don't mix)
    SLOW_HANDLER_S  seconds the WORKER sleeps before each event   default 0

GET /debug/state has v1's shape (compare.py works unchanged) plus counters:
inbox_pending, duplicates_ignored, stale_skipped, rejected_by_reason.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import threading
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any, Callable

import duckdb
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

DB_PATH = Path(os.environ.get("RECEIVER_DB", Path(__file__).with_name("halden_webhooks_v2.duckdb")))
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "dev-webhook-secret").encode()
TIMESTAMP_TOLERANCE_S = 300
WORKER_BATCH = 20
WORKER_IDLE_S = 0.2
try:
    SLOW_HANDLER_S = max(0.0, float(os.environ.get("SLOW_HANDLER_S", "0")))
except ValueError:
    raise RuntimeError(f"SLOW_HANDLER_S must be a number of seconds, got {os.environ.get('SLOW_HANDLER_S')!r}")

log = logging.getLogger("receiver_v2")
if not log.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(_h)
log.setLevel(logging.INFO)
log.propagate = False

# One connection, one lock, held only for the query (same pattern as the mock).
con: duckdb.DuckDBPyConnection | None = None
db_lock = threading.Lock()


def _locked(fn: Callable[[duckdb.DuckDBPyConnection], Any]) -> Any:
    with db_lock:
        return fn(con)


async def db(fn: Callable[[duckdb.DuckDBPyConnection], Any]) -> Any:
    return await asyncio.to_thread(_locked, fn)


SCHEMA = """
CREATE SEQUENCE IF NOT EXISTS inbox_seq;
CREATE TABLE IF NOT EXISTS inbox (
    event_id     VARCHAR PRIMARY KEY,
    seq          BIGINT DEFAULT nextval('inbox_seq'),   -- arrival order; received_at can tie
    ticket_id    VARCHAR NOT NULL,
    status       VARCHAR NOT NULL,
    version      BIGINT  NOT NULL,
    body         VARCHAR,
    received_at  TIMESTAMP DEFAULT current_timestamp,
    processed_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS ticket_status (
    ticket_id VARCHAR PRIMARY KEY,
    status    VARCHAR,
    version   BIGINT
);
CREATE TABLE IF NOT EXISTS messages_sent (
    event_id  VARCHAR,
    ticket_id VARCHAR,
    status    VARCHAR,
    version   BIGINT,
    body      VARCHAR,
    sent_at   TIMESTAMP DEFAULT current_timestamp
);
CREATE TABLE IF NOT EXISTS rejected (
    reason           VARCHAR,
    header_timestamp VARCHAR,
    received_at      TIMESTAMP DEFAULT current_timestamp
);
CREATE TABLE IF NOT EXISTS counters (
    name VARCHAR PRIMARY KEY,
    n    BIGINT NOT NULL
);
INSERT INTO counters VALUES ('duplicates_ignored', 0), ('stale_skipped', 0) ON CONFLICT DO NOTHING;
"""


# --------------------------------------------------------------------------
# Background worker: inbox -> ticket_status (+ messages_sent), one event per transaction
# --------------------------------------------------------------------------

def _fetch_batch(c: duckdb.DuckDBPyConnection) -> list[tuple]:
    return c.execute(
        "SELECT event_id, ticket_id, status, version FROM inbox "
        "WHERE processed_at IS NULL ORDER BY seq LIMIT ?",
        [WORKER_BATCH],
    ).fetchall()


def _process(c: duckdb.DuckDBPyConnection, event_id: str, ticket_id: str,
             status: str, version: int) -> str:
    """Apply (if newer) and mark processed, atomically. Returns "applied" or "stale"."""
    c.execute("BEGIN TRANSACTION")
    try:
        row = c.execute("SELECT version FROM ticket_status WHERE ticket_id = ?", [ticket_id]).fetchone()
        if row is None or version > row[0]:
            c.execute(
                "INSERT INTO ticket_status (ticket_id, status, version) VALUES (?, ?, ?) "
                "ON CONFLICT (ticket_id) DO UPDATE SET status = excluded.status, version = excluded.version",
                [ticket_id, status, version],
            )
            c.execute(
                "INSERT INTO messages_sent (event_id, ticket_id, status, version, body) VALUES (?, ?, ?, ?, ?)",
                [event_id, ticket_id, status, version,
                 f"Halden: your service ticket {ticket_id} is now '{status}'."],
            )
            outcome = "applied"
        else:
            c.execute("UPDATE counters SET n = n + 1 WHERE name = 'stale_skipped'")
            outcome = "stale"
        c.execute("UPDATE inbox SET processed_at = current_timestamp WHERE event_id = ?", [event_id])
        c.execute("COMMIT")
        return outcome
    except Exception:
        c.execute("ROLLBACK")
        raise


async def inbox_worker() -> None:
    while True:
        try:
            batch = await db(_fetch_batch)
            if not batch:
                await asyncio.sleep(WORKER_IDLE_S)
                continue
            for event_id, ticket_id, status, version in batch:
                if SLOW_HANDLER_S:
                    await asyncio.sleep(SLOW_HANDLER_S)
                outcome = await db(lambda c, a=(event_id, ticket_id, status, version): _process(c, *a))
                if outcome == "stale":
                    log.info("STALE %s %s v%d skipped", event_id[:8], ticket_id, version)
        except asyncio.CancelledError:
            raise
        except Exception:
            # Event stays unprocessed and is retried; a poison event would loop here.
            log.exception("inbox worker error; retrying in 1 s")
            await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global con
    con = duckdb.connect(str(DB_PATH))
    con.execute(SCHEMA)
    log.info("receiver v2 ready: db=%s slow_handler=%.1fs tolerance=%ds",
             DB_PATH, SLOW_HANDLER_S, TIMESTAMP_TOLERANCE_S)
    worker = asyncio.create_task(inbox_worker())
    try:
        yield
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker
        with db_lock:  # wait for any in-flight worker query before closing
            con.close()


app = FastAPI(title="Halden webhook receiver v2", lifespan=lifespan)


# --------------------------------------------------------------------------
# Request path: verify -> inbox -> 202. No processing here.
# --------------------------------------------------------------------------

def check_request(timestamp: str | None, signature: str | None, raw_body: bytes) -> str | None:
    """Return None if the request is authentic, else a reason (for the log only)."""
    if not timestamp or not signature:
        return "missing_headers"
    try:
        ts = int(timestamp)
    except ValueError:
        return "bad_timestamp"
    expected = hmac.new(WEBHOOK_SECRET, timestamp.encode() + b"." + raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), signature.strip().lower().encode()):
        return "bad_signature"
    if abs(time.time() - ts) > TIMESTAMP_TOLERANCE_S:
        return "timestamp_out_of_window"
    return None


@app.post("/webhooks/halden")
async def halden_webhook(request: Request):
    raw = await request.body()  # the exact bytes that were signed
    ts_header = request.headers.get("x-halden-timestamp")
    reason = check_request(ts_header, request.headers.get("x-halden-signature"), raw)
    if reason:
        log.warning("REJECTED %s (ts=%r, %d bytes)", reason, ts_header, len(raw))
        await db(lambda c: c.execute(
            "INSERT INTO rejected (reason, header_timestamp) VALUES (?, ?)", [reason, ts_header]))
        return JSONResponse({"detail": "unauthorized"}, status_code=401)

    try:
        e = json.loads(raw)
        row = [str(e["event_id"]), str(e["ticket_id"]), str(e["status"]), int(e["version"])]
    except (ValueError, KeyError, TypeError):
        # Authentic but malformed: the sender has a bug. Don't store it.
        log.warning("BAD BODY (signed, %d bytes): %r", len(raw), raw[:200])
        return JSONResponse({"detail": "bad request"}, status_code=400)

    def q(c):
        inserted = c.execute(
            "INSERT INTO inbox (event_id, ticket_id, status, version, body) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (event_id) DO NOTHING RETURNING event_id",
            [*row, raw.decode("utf-8", "replace")],
        ).fetchall()
        if not inserted:
            c.execute("UPDATE counters SET n = n + 1 WHERE name = 'duplicates_ignored'")
        return bool(inserted)

    if not await db(q):
        log.info("DUPLICATE %s %s v%d ignored", row[0][:8], row[1], row[3])
    return JSONResponse({"detail": "accepted"}, status_code=202)


@app.get("/debug/state")
async def debug_state():
    def q(c):
        cur = c.execute(
            """
            SELECT s.ticket_id, s.status, s.version,
                   count(m.event_id)          AS messages,
                   count(DISTINCT m.event_id) AS distinct_events,
                   min(m.version)             AS min_version_seen
            FROM ticket_status s
            LEFT JOIN messages_sent m USING (ticket_id)
            GROUP BY ALL
            ORDER BY s.ticket_id
            """
        )
        cols = [d[0] for d in cur.description]
        tickets = [dict(zip(cols, r)) for r in cur.fetchall()]
        pending = c.execute("SELECT count(*) FROM inbox WHERE processed_at IS NULL").fetchone()[0]
        counters = dict(c.execute("SELECT name, n FROM counters").fetchall())
        rejected = dict(c.execute(
            "SELECT reason, count(*) FROM rejected GROUP BY reason ORDER BY reason").fetchall())
        return tickets, pending, counters, rejected

    tickets, pending, counters, rejected = await db(q)
    return {
        "tickets": tickets,
        "messages_total": sum(t["messages"] for t in tickets),
        "inbox_pending": pending,
        "duplicates_ignored": counters.get("duplicates_ignored", 0),
        "stale_skipped": counters.get("stale_skipped", 0),
        "rejected_by_reason": rejected,
    }
