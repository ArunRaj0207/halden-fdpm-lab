"""Day 2 Hour 2: prove the offset-pagination bug against the mock CRM.

Pages through /v1/customers with page numbers (newest first). After page
INSERT_AFTER_PAGE, inserts NEW_CUSTOMERS through POST /v1/customers using a
second API key, then keeps paging. Reports duplicates and misses.

Run the server with chaos OFF so only the pagination bug shows:
  CHAOS_500=0 CHAOS_503=0 LATENCY_MS=0-0 uv run uvicorn mock_crm.app:app \
      --app-dir week01-integrations --port 8000 --no-access-log
Then: uv run python week01-integrations/experiments/offset_bug.py
"""
import collections
import time

import httpx

BASE = "http://localhost:8000"
READER = {"X-API-Key": "dev-key-1"}
WRITER = {"X-API-Key": "dev-key-2"}  # separate key, so inserts don't use the reader's rate limit
PAGE_SIZE = 100
INSERT_AFTER_PAGE = 10
NEW_CUSTOMERS = 50
PAUSE_S = 2.1  # stays under 30 requests/minute for the reader key


def get_page(client: httpx.Client, page: int) -> dict:
    while True:
        r = client.get(f"{BASE}/v1/customers", params={"page": page, "page_size": PAGE_SIZE}, headers=READER)
        if r.status_code == 429:
            time.sleep(int(r.headers.get("X-RateLimit-Reset", "5")))
            continue
        r.raise_for_status()
        return r.json()


def main() -> None:
    seen = collections.Counter()
    inserted: list[str] = []
    with httpx.Client(timeout=30) as client:
        start_total = get_page(client, 1)["total"]
        page = 1
        while True:
            body = get_page(client, page)
            rows = body["data"]
            if not rows:
                break
            seen.update(r["customer_id"] for r in rows)
            print(f"page {page:3}: {rows[0]['customer_id']} .. {rows[-1]['customer_id']}")
            if page == INSERT_AFTER_PAGE:
                print(f"--- inserting {NEW_CUSTOMERS} customers (about 1 minute: the writer key is rate-limited too) ---")
                while len(inserted) < NEW_CUSTOMERS:
                    r = client.post(
                        f"{BASE}/v1/customers",
                        json={"full_name": f"Mid-sync Customer {len(inserted)}", "distributor_id": "DIST01"},
                        headers=WRITER,
                    )
                    if r.status_code == 429:
                        time.sleep(int(r.headers.get("X-RateLimit-Reset", "5")))
                        continue
                    r.raise_for_status()
                    inserted.append(r.json()["customer_id"])
                print(f"--- inserted {len(inserted)} customers after page {page} ---")
            page += 1
            time.sleep(PAUSE_S)

    duplicates = {cid: n for cid, n in seen.items() if n > 1}
    missed_new = [cid for cid in inserted if cid not in seen]
    print()
    print(f"customers at start: {start_total}, inserted mid-sync: {len(inserted)}")
    print(f"rows received: {sum(seen.values())}, distinct customers seen: {len(seen)}")
    print(f"seen twice: {len(duplicates)}")
    print(f"new customers never seen: {len(missed_new)} of {len(inserted)}")


if __name__ == "__main__":
    main()
