"""Steps 3-4: ticket sync + retries that obey the server + client-side throttle.

- Retries transient failures (timeouts, transport errors, 429, 5xx).
- Wait before a retry: X-RateLimit-Reset on 429, Retry-After on 503,
  otherwise exponential backoff with full jitter.
- Token bucket: 25 requests/minute, burst 1. Every HTTP attempt takes a token.
Still no checkpoints. Non-retryable errors crash with their traceback.
"""
import json
import random
import time
from collections import Counter
from pathlib import Path

import duckdb
import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

BASE_URL = "http://localhost:8000"
API_KEY = "dev-key-1"
PAGE_SIZE = 100
TIMEOUT_S = 10.0
MAX_ATTEMPTS = 8
RATE_PER_MIN = 25  # stays under the server's 30/min
MAX_JITTER_S = 0.5
DB_PATH = Path(__file__).parent / "sync.duckdb"
ITEMS_KEY = "data"  # list of tickets in the response body

UPSERT_SQL = """
INSERT INTO tickets (ticket_id, version, payload) VALUES (?, ?, ?)
ON CONFLICT (ticket_id) DO UPDATE
SET version = excluded.version, payload = excluded.payload
WHERE excluded.version > tickets.version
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


def main() -> None:
    started = time.monotonic()
    con = duckdb.connect(str(DB_PATH))
    con.execute(
        "CREATE TABLE IF NOT EXISTS tickets ("
        "ticket_id VARCHAR PRIMARY KEY, version BIGINT, payload JSON)"
    )

    client = httpx.Client(
        base_url=BASE_URL,
        headers={"X-API-Key": API_KEY},
        timeout=httpx.Timeout(TIMEOUT_S),
    )
    cursor, page, total = None, 0, 0

    while True:
        body = fetch_page(client, cursor)

        tickets = body[ITEMS_KEY]
        rows = [(str(t["ticket_id"]), t["version"], json.dumps(t)) for t in tickets]
        con.executemany(UPSERT_SQL, rows)  # one statement per row, so in-page duplicates are fine

        page += 1
        total += len(tickets)
        print(f"page {page}: {len(tickets)} tickets, running total {total}")
        print(f"  {_retry_summary()}")  # every page, so it survives a crash

        cursor = body.get("next_cursor")
        if cursor is None:
            break

    count, distinct = con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT ticket_id) FROM tickets"
    ).fetchone()
    con.close()
    elapsed_min = (time.monotonic() - started) / 60
    print(f"pages = {page}, elapsed = {elapsed_min:.1f} min")
    print(f"COUNT(*) = {count}, COUNT(DISTINCT ticket_id) = {distinct}")
    print(f"token wait = {bucket.waited_s:.1f}s")
    print(_retry_summary())


if __name__ == "__main__":
    main()
