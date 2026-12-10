"""Day 4, step 2: create N tickets with the Day 3 retry policy. Deliberately naive.

Same retry rules as sync_client.py: timeouts, transport errors, 429 and 5xx are
retried with server-told waits or exponential backoff, throttled to 25/min.
That policy was safe for GETs. This script tests whether it is safe for POSTs.

Each create carries a marker in tech_notes, "day4 <run_id> #<n>", so the
verify step can count how many tickets the server holds for each intended create.

Run from the repo root (server running with default chaos, incl. CHAOS_HANG):

    uv run python week01-integrations/create_client.py            # 500 creates, ~23 min
    uv run python week01-integrations/create_client.py --count 20 # smoke test

Exit code 1 if the server holds more (or fewer) tickets than intended.
"""
import argparse
import sys
import time
from collections import Counter
from datetime import datetime, timedelta

import httpx
from tenacity import (
    RetryError,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

BASE_URL = "http://127.0.0.1:8000"  # not localhost: see sync_client.py
API_KEY = "dev-key-1"
TIMEOUT_S = 10.0       # shorter than the server's 30 s hang, on purpose
MAX_ATTEMPTS = 6
RATE_PER_MIN = 25
TS_FORMAT = "%Y-%m-%d %H:%M:%S"

retry_counts: Counter[str] = Counter()
backoff = wait_random_exponential(multiplier=1, max=16)


class TokenBucket:
    """1 token every 60/rate seconds, burst 1 (same as sync_client.py)."""

    def __init__(self, rate_per_min: float) -> None:
        self.interval = 60.0 / rate_per_min
        self.tokens = 1.0
        self.last = time.monotonic()

    def acquire(self) -> None:
        now = time.monotonic()
        self.tokens = min(1.0, self.tokens + (now - self.last) / self.interval)
        self.last = now
        if self.tokens < 1:
            time.sleep((1 - self.tokens) * self.interval)
            self.tokens, self.last = 1.0, time.monotonic()
        self.tokens -= 1


bucket = TokenBucket(RATE_PER_MIN)


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code == 429 or 500 <= code <= 599
    return False


def _label(exc: BaseException) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return str(exc.response.status_code)
    return type(exc).__name__


def choose_wait(state) -> float:
    exc = state.outcome.exception()
    if isinstance(exc, httpx.HTTPStatusError):
        header = {429: "X-RateLimit-Reset", 503: "Retry-After"}.get(exc.response.status_code)
        if header:
            try:
                return max(0.0, float(exc.response.headers[header]))
            except (KeyError, ValueError):
                pass
    return backoff(state)


def _log_retry(state) -> None:
    label = _label(state.outcome.exception())
    retry_counts[label] += 1
    print(f"    retry: attempt {state.attempt_number} failed with {label}, "
          f"waiting {state.next_action.sleep:.1f}s")


@retry(
    stop=stop_after_attempt(MAX_ATTEMPTS),
    wait=choose_wait,
    retry=retry_if_exception(_is_retryable),
    before_sleep=_log_retry,
    reraise=True,
)
def create_ticket(client: httpx.Client, body: dict) -> dict:
    bucket.acquire()
    resp = client.post("/v1/tickets", json=body)
    resp.raise_for_status()
    return resp.json()


def server_ticket_count(client: httpx.Client) -> int:
    resp = client.get("/health")
    resp.raise_for_status()
    return resp.json()["rows"]["service_tickets"]


@retry(stop=stop_after_attempt(MAX_ATTEMPTS), wait=choose_wait,
       retry=retry_if_exception(_is_retryable), reraise=True)
def fetch_page(client: httpx.Client, since: str, cursor: str | None) -> dict:
    bucket.acquire()
    params = {"updated_since": since, "limit": 100}
    if cursor:
        params["cursor"] = cursor
    resp = client.get("/v1/tickets", params=params)
    resp.raise_for_status()
    return resp.json()


def tickets_per_marker(client: httpx.Client, since: str, prefix: str) -> Counter[str]:
    """Read every ticket changed since `since` and count our markers.

    Background churn also bumps old tickets past `since`, so this reads more
    than our creates; the marker filter keeps only ours. Churn can also move
    one of OUR tickets past the cursor mid-read, so it comes back twice: count
    distinct ticket_ids per marker, not rows, or that looks like a duplicate.
    """
    seen: dict[str, set[str]] = {}
    cursor = None
    while True:
        body = fetch_page(client, since, cursor)
        for t in body["data"]:
            note = t.get("tech_notes") or ""
            if note.startswith(prefix):
                seen.setdefault(note, set()).add(t["ticket_id"])
        cursor = body.get("next_cursor")
        if not cursor:
            return Counter({note: len(ids) for note, ids in seen.items()})


def main() -> None:
    parser = argparse.ArgumentParser(description="Create N tickets with naive retries.")
    parser.add_argument("--count", type=int, default=500)
    args = parser.parse_args()

    run_id = datetime.now().strftime("%H%M%S")
    prefix = f"day4 {run_id} #"
    since = (datetime.now() - timedelta(seconds=5)).strftime(TS_FORMAT)
    started = time.monotonic()

    client = httpx.Client(base_url=BASE_URL, headers={"X-API-Key": API_KEY},
                          timeout=httpx.Timeout(TIMEOUT_S))
    before = server_ticket_count(client)
    print(f"run {run_id}: server holds {before} tickets; creating {args.count}")

    ok, failed = 0, []
    for n in range(1, args.count + 1):
        body = {
            "customer_id": f"CUST{(n % 9000) + 1:05d}",
            "distributor_id": "DIST05",
            "issue_category": "not_cooling",
            "tech_notes": f"{prefix}{n:04d}",
        }
        try:
            t = create_ticket(client, body)
            ok += 1
            print(f"create #{n:04d}: {t['ticket_id']}")
        except (httpx.HTTPError, RetryError) as exc:
            failed.append(n)
            print(f"create #{n:04d}: GAVE UP after {MAX_ATTEMPTS} attempts ({_label(exc)})")

    after = server_ticket_count(client)
    new = after - before
    print("\n--- client's view ---")
    print(f"intended {args.count}, client believes created {ok}, gave up on {len(failed)}")
    print("retries: " + (", ".join(f"{k}={v}" for k, v in retry_counts.most_common()) or "none"))

    print("\n--- server's view ---")
    print(f"server tickets: {before} -> {after} (+{new})")
    print("reading tickets changed during the run to count each marker...")
    per_marker = tickets_per_marker(client, since, prefix)
    dupes = {m: c for m, c in per_marker.items() if c > 1}
    missing = args.count - len(per_marker)
    extra = sum(c - 1 for c in dupes.values())
    print(f"distinct creates found: {len(per_marker)}, missing: {missing}")
    print(f"creates with duplicates: {len(dupes)}, extra tickets: {extra}")
    for m, c in sorted(dupes.items()):
        print(f"  {m}: {c} copies")
    print(f"elapsed {(time.monotonic() - started) / 60:.1f} min")

    if extra or missing:
        sys.exit(1)


if __name__ == "__main__":
    main()
