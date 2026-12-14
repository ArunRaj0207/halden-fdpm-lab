"""Day 5 webhook receiver, version 1: deliberately NAIVE.

Run from the repo root:

    uv run uvicorn webhooks.receiver:app --app-dir week01-integrations --host 127.0.0.1 --port 8001

What it does NOT do (on purpose, so the failure dials have something to break):
    - no signature or timestamp check (X-Halden-* headers are ignored)
    - no dedupe on event_id
    - no ordering: an older version overwrites a newer one
Every event is applied straight to ticket_status and appended to messages_sent
(one row = one WhatsApp message the customer would have received).

Env vars:
    RECEIVER_DB     DuckDB file      default week01-integrations/webhooks/halden_webhooks.duckdb
    SLOW_HANDLER_S  seconds to sleep AFTER applying the event, before replying
                    (timeout test: the work is done, the sender just isn't told)   default 0

The DB file persists between runs; delete it for a clean experiment.
DuckDB lets one process hold the file, so read state via GET /debug/state.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

import duckdb
from fastapi import FastAPI, Request

DB_PATH = Path(os.environ.get("RECEIVER_DB", Path(__file__).with_name("halden_webhooks.duckdb")))
try:
    SLOW_HANDLER_S = max(0.0, float(os.environ.get("SLOW_HANDLER_S", "0")))
except ValueError:
    raise RuntimeError(f"SLOW_HANDLER_S must be a number of seconds, got {os.environ.get('SLOW_HANDLER_S')!r}")

log = logging.getLogger("receiver")
if not log.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(_h)
log.setLevel(logging.INFO)
log.propagate = False

con: duckdb.DuckDBPyConnection | None = None
db_lock = threading.Lock()


def _locked(fn: Callable[[duckdb.DuckDBPyConnection], Any]) -> Any:
    with db_lock:
        return fn(con)


async def db(fn: Callable[[duckdb.DuckDBPyConnection], Any]) -> Any:
    return await asyncio.to_thread(_locked, fn)


SCHEMA = """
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
"""


@asynccontextmanager
async def lifespan(_: FastAPI):
    global con
    con = duckdb.connect(str(DB_PATH))
    con.execute(SCHEMA)
    log.info("receiver ready: db=%s slow_handler=%.1fs (NAIVE: no sig check, no dedupe, no ordering)",
             DB_PATH, SLOW_HANDLER_S)
    try:
        yield
    finally:
        con.close()


app = FastAPI(title="Halden webhook receiver v1 (naive)", lifespan=lifespan)


def _apply(c: duckdb.DuckDBPyConnection, e: dict[str, Any]) -> None:
    # Blind overwrite: whatever arrives last wins, even an older version.
    c.execute(
        "INSERT INTO ticket_status (ticket_id, status, version) VALUES (?, ?, ?) "
        "ON CONFLICT (ticket_id) DO UPDATE SET status = excluded.status, version = excluded.version",
        [e["ticket_id"], e["status"], e["version"]],
    )
    c.execute(
        "INSERT INTO messages_sent (event_id, ticket_id, status, version, body) VALUES (?, ?, ?, ?, ?)",
        [e["event_id"], e["ticket_id"], e["status"], e["version"],
         f"Halden: your service ticket {e['ticket_id']} is now '{e['status']}'."],
    )


@app.post("/webhooks/halden")
async def halden_webhook(request: Request):
    raw = await request.body()
    event = json.loads(raw)  # trusts the body completely
    await db(lambda c: _apply(c, event))
    if SLOW_HANDLER_S:
        await asyncio.sleep(SLOW_HANDLER_S)
    return {"ok": True}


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
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    tickets = await db(q)
    return {"tickets": tickets, "messages_total": sum(t["messages"] for t in tickets)}
