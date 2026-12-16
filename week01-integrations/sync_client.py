"""Steps 3-5: ticket sync + server-aware retries + throttle + checkpoint/resume.

- Retries transient failures (timeouts, transport errors, 429, 5xx).
- Wait before a retry: X-RateLimit-Reset on 429, Retry-After on 503,
  otherwise exponential backoff with full jitter.
- Token bucket: 25 requests/minute, burst 1. Every HTTP attempt takes a token.
- Checkpoint: each page's tickets and the next cursor commit in one
  transaction; a re-run resumes after the last committed page.
  --reset clears the checkpoint (keeps the tickets) for a fresh run;
  --full also empties the tickets table for a clean re-sync.
- Reconciliation: after a finished sync, local distinct tickets must match
  the server's /health count, or the script exits with code 1.
- SYNC_DB (env, Day 7): DuckDB file to use; default week01-integrations/sync.duckdb.
  The chaos test points it at a fresh file so no old checkpoint can help.
"""
import argparse
import json
import os
import random
import sys
import time
import traceback
from collections import Counter
from datetime import datetime
from pathlib import Path

import duckdb
import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

# 127.0.0.1, not localhost: the local proxy in http_proxy doesn't bypass "localhost",
# so a stopped server would show up as a proxy 503 instead of a connection error.
BASE_URL = "http://127.0.0.1:8000"
API_KEY = "dev-key-1"
PAGE_SIZE = 100
TIMEOUT_S = 10.0
MAX_ATTEMPTS = 8
RATE_PER_MIN = 25  # stays under the server's 30/min
MAX_JITTER_S = 0.5
DB_PATH = Path(os.environ.get("SYNC_DB") or Path(__file__).parent / "sync.duckdb")
ITEMS_KEY = "data"  # list of tickets in the response body
SYNC_NAME = "tickets_full"

UPSERT_SQL = """
INSERT INTO tickets (ticket_id, version, payload) VALUES (?, ?, ?)
ON CONFLICT (ticket_id) DO UPDATE
SET version = excluded.version, payload = excluded.payload
WHERE excluded.version > tickets.version
"""

CHECKPOINT_SQL = """
INSERT INTO sync_state (sync_name, cursor, pages_done, status, updated_at)
VALUES (?, ?, ?, ?, ?)
ON CONFLICT (sync_name) DO UPDATE
SET cursor = excluded.cursor, pages_done = excluded.pages_done,
    status = excluded.status, updated_at = excluded.updated_at
"""

retry_counts: Counter[str] = Counter()
backoff = wait_random_exponential(multiplier=1, max=16)
last_wait_rule = "exponential"  # set by choose_wait, read by _log_retry


class TokenBucket:
    """1 token every 60/rate seconds, holding at most `capacity` tokens."""

    def __init__(self, rate_per_min: float, capacity: float = 1.0) -> None:
        self.interval = 60.0 / rate_per_min  # 2.4 s at 25/min
        self.capacity = capacity
        self.tokens = capacity
        self.last = time.monotonic()
        self.waited_s = 0.0

    def acquire(self) -> None:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.last) / self.interval)
        self.last = now
        if self.tokens < 1:
            delay = (1 - self.tokens) * self.interval
            time.sleep(delay)
            self.waited_s += delay
            self.tokens, self.last = 1.0, time.monotonic()
        self.tokens -= 1


bucket = TokenBucket(RATE_PER_MIN)


def _is_retryable(exc: BaseException) -> bool:
    # httpx.TimeoutException is a subclass of TransportError; both listed for clarity.
    if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code == 429 or 500 <= code <= 599  # 400/401/404/422 etc. fail fast
    return False


def _label(exc: BaseException) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return str(exc.response.status_code)
    return type(exc).__name__


def _header_seconds(resp: httpx.Response, name: str) -> float | None:
    try:
        return max(0.0, float(resp.headers[name]))
    except (KeyError, ValueError):  # missing, or not plain seconds
        return None


def choose_wait(state) -> float:
    """Server-told wait when there is one, else exponential backoff."""
    global last_wait_rule
    exc = state.outcome.exception()
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        header = {429: "X-RateLimit-Reset", 503: "Retry-After"}.get(code)
        secs = _header_seconds(exc.response, header) if header else None
        if secs is not None:
            last_wait_rule = header
            return secs + random.uniform(0, MAX_JITTER_S)
    last_wait_rule = "exponential"
    return backoff(state)


def _log_retry(state) -> None:
    label = _label(state.outcome.exception())
    retry_counts[label] += 1
    print(f"  retry: attempt {state.attempt_number} failed with {label}, "
          f"waiting {state.next_action.sleep:.1f}s ({last_wait_rule})")


def _retry_summary() -> str:
    return "retries: " + (", ".join(f"{k}={v}" for k, v in retry_counts.most_common()) or "none")


@retry(
    stop=stop_after_attempt(MAX_ATTEMPTS),
    wait=choose_wait,
    retry=retry_if_exception(_is_retryable),
    before_sleep=_log_retry,
    reraise=True,
)
def fetch_page(client: httpx.Client, cursor: str | None) -> dict:
    bucket.acquire()  # runs on every attempt, retries included
    params = {"limit": PAGE_SIZE}
    if cursor is not None:
        params["cursor"] = cursor
    resp = client.get("/v1/tickets", params=params)
    resp.raise_for_status()
    return resp.json()


def save_page(con, tickets: list[dict], next_cursor: str | None, pages_done: int) -> None:
    """Tickets and checkpoint are saved together or not at all."""
    rows = [(str(t["ticket_id"]), t["version"], json.dumps(t)) for t in tickets]
    status = "running" if next_cursor is not None else "done"
    con.execute("BEGIN TRANSACTION")
    try:
        con.executemany(UPSERT_SQL, rows)  # one statement per row, so in-page duplicates are fine
        con.execute(CHECKPOINT_SQL, [SYNC_NAME, next_cursor, pages_done, status, datetime.now()])
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def load_checkpoint(con) -> tuple[str | None, int]:
    """(cursor, pages_done) to resume from, or (None, 0) for a fresh start."""
    row = con.execute(
        "SELECT cursor, pages_done, status FROM sync_state WHERE sync_name = ?", [SYNC_NAME]
    ).fetchone()
    if row and row[2] == "running":
        print(f"resuming from checkpoint after page {row[1]}")
        return row[0], row[1]
    return None, 0


def reconcile(client: httpx.Client, local: int) -> bool:
    """Compare local distinct tickets with the server's count. True if they match."""
    resp = client.get("/health")
    resp.raise_for_status()
    server = resp.json()["rows"]["service_tickets"]
    if local == server:
        print(f"reconciliation: local {local} vs server {server} -> OK")
        return True
    if local < server:
        print(f"reconciliation FAILED: missing {server - local} tickets; run with --full "
              "for a clean re-sync")
    else:
        print(f"reconciliation FAILED: local {local} vs server {server}, "
              f"{local - server} more locally than on the server")
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync tickets into sync.duckdb (or $SYNC_DB).")
    parser.add_argument("--reset", action="store_true",
                        help="clear the checkpoint (keeps tickets) and start from page 1")
    parser.add_argument("--full", action="store_true",
                        help="clear the checkpoint AND the tickets table for a clean re-sync")
    args = parser.parse_args()

    started = time.monotonic()
    con = duckdb.connect(str(DB_PATH))
    con.execute(
        "CREATE TABLE IF NOT EXISTS tickets ("
        "ticket_id VARCHAR PRIMARY KEY, version BIGINT, payload JSON)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS sync_state (sync_name VARCHAR PRIMARY KEY, "
        "cursor VARCHAR, pages_done INTEGER, status VARCHAR, updated_at TIMESTAMP)"
    )
    if args.full:
        con.execute("BEGIN TRANSACTION")
        con.execute("DELETE FROM sync_state WHERE sync_name = ?", [SYNC_NAME])
        con.execute("DELETE FROM tickets")
        con.execute("COMMIT")
        print("checkpoint and tickets cleared; full re-sync from page 1")
    elif args.reset:
        con.execute("DELETE FROM sync_state WHERE sync_name = ?", [SYNC_NAME])
        print("checkpoint cleared; starting from page 1")

    client = httpx.Client(
        base_url=BASE_URL,
        headers={"X-API-Key": API_KEY},
        timeout=httpx.Timeout(TIMEOUT_S),
    )
    cursor, page = load_checkpoint(con)
    total = 0  # tickets fetched in this run only

    while True:
        try:
            body = fetch_page(client, cursor)
        except Exception:
            print(f"sync stopped at page {page + 1}; re-run to resume", file=sys.stderr)
            traceback.print_exc()
            print(f"  {_retry_summary()}", file=sys.stderr)
            con.close()
            sys.exit(1)

        tickets = body[ITEMS_KEY]
        next_cursor = body.get("next_cursor")
        save_page(con, tickets, next_cursor, page + 1)

        page += 1
        total += len(tickets)
        print(f"page {page}: {len(tickets)} tickets, running total {total}")
        print(f"  {_retry_summary()}")  # every page, so it survives a crash

        cursor = next_cursor
        if cursor is None:
            break

    count, distinct = con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT ticket_id) FROM tickets"
    ).fetchone()
    con.close()
    elapsed_min = (time.monotonic() - started) / 60
    print(f"pages = {page} (status done), elapsed this run = {elapsed_min:.1f} min")
    print(f"COUNT(*) = {count}, COUNT(DISTINCT ticket_id) = {distinct}")
    print(f"token wait = {bucket.waited_s:.1f}s")
    print(_retry_summary())

    if not reconcile(client, distinct):
        sys.exit(1)


if __name__ == "__main__":
    main()
