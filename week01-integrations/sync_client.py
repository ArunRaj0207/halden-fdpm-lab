"""Step 1: a deliberately NAIVE ticket sync.

No retries, no throttling, no error handling. Any HTTP error or bad
payload crashes the script with its traceback. That is the point.
"""
import json
from pathlib import Path

import duckdb
import httpx

BASE_URL = "http://localhost:8000"
API_KEY = "dev-key-1"
PAGE_SIZE = 100
DB_PATH = Path(__file__).parent / "sync.duckdb"
ITEMS_KEY = "data"  # list of tickets in the response body; adjust if the API uses another key

UPSERT_SQL = """
INSERT INTO tickets (ticket_id, version, payload) VALUES (?, ?, ?)
ON CONFLICT (ticket_id) DO UPDATE
SET version = excluded.version, payload = excluded.payload
WHERE excluded.version > tickets.version
"""


def main() -> None:
    con = duckdb.connect(str(DB_PATH))
    con.execute(
        "CREATE TABLE IF NOT EXISTS tickets ("
        "ticket_id VARCHAR PRIMARY KEY, version BIGINT, payload JSON)"
    )

    client = httpx.Client(base_url=BASE_URL, headers={"X-API-Key": API_KEY})
    cursor, page, total = None, 0, 0

    while True:
        params = {"limit": PAGE_SIZE}
        if cursor is not None:
            params["cursor"] = cursor
        resp = client.get("/v1/tickets", params=params)
        resp.raise_for_status()
        body = resp.json()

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
    con.close()


if __name__ == "__main__":
    main()
