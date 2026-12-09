"""Step 2: naive ticket sync + retries with tenacity.

Retries transient failures (timeouts, transport errors, 429, 5xx) with
exponential backoff and full jitter. Still no throttling, no Retry-After
handling, no checkpoints. Non-retryable errors crash with their traceback.
"""
import json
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
DB_PATH = Path(__file__).parent / "sync.duckdb"
ITEMS_KEY = "data"  # list of tickets in the response body

UPSERT_SQL = """
INSERT INTO tickets (ticket_id, version, payload) VALUES (?, ?, ?)
ON CONFLICT (ticket_id) DO UPDATE
SET version = excluded.version, payload = excluded.payload
WHERE excluded.version > tickets.version
"""

retry_counts: Counter[str] = Counter()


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


def _log_retry(state) -> None:
    label = _label(state.outcome.exception())
    retry_counts[label] += 1
    print(f"  retry: attempt {state.attempt_number} failed with {label}, "
          f"waiting {state.next_action.sleep:.2f}s")


@retry(
    stop=stop_after_attempt(6),
    wait=wait_random_exponential(multiplier=1, max=16),
    retry=retry_if_exception(_is_retryable),
    before_sleep=_log_retry,
    reraise=True,
)
def fetch_page(client: httpx.Client, cursor: str | None) -> dict:
    params = {"limit": PAGE_SIZE}
    if cursor is not None:
        params["cursor"] = cursor
    resp = client.get("/v1/tickets", params=params)
    resp.raise_for_status()
    return resp.json()


def main() -> None:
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

        cursor = body.get("next_cursor")
        if cursor is None:
            break

    count, distinct = con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT ticket_id) FROM tickets"
    ).fetchone()
    print(f"COUNT(*) = {count}, COUNT(DISTINCT ticket_id) = {distinct}")
    summary = ", ".join(f"{k}={v}" for k, v in retry_counts.most_common())
    print(f"retries: {summary or 'none'}")
    con.close()


if __name__ == "__main__":
    main()
