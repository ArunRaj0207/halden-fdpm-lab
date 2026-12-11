"""Day 4: create N tickets with the Day 3 retry policy, with or without idempotency keys.

Same retry rules as sync_client.py: timeouts, transport errors, 429 and 5xx are
retried with server-told waits or exponential backoff, throttled to 25/min.
That policy was safe for GETs. This script tests whether it is safe for POSTs.

Each create carries a marker in tech_notes so the verify step can count how
many tickets the server holds for each intended create.

--key-mode (sends an Idempotency-Key header):
    none              no key (step 3: the duplicates baseline)
    uuid-per-attempt  a fresh uuid4 on EVERY attempt, retries included. Wrong on
                      purpose: the server sees each retry as a new request.
    business          sha256("<batch>|DIST05|not_cooling|<n>"), computed once per
                      logical create, outside the retry loop. Re-running the same
                      --batch reuses the same keys, so a re-sent batch creates nothing.

Markers: "day4 <run_id> #<n>" in none/uuid modes (one run), "day4 <batch> #<n>"
in business mode (the body must be identical across runs for the server's body
hash to match). Business mode counts duplicates across ALL runs of the batch.

Run from the repo root (server running with default chaos, incl. CHAOS_HANG):

    uv run python week01-integrations/create_client.py            # 500 creates, ~23 min
    uv run python week01-integrations/create_client.py --count 20 # smoke test
    uv run python week01-integrations/create_client.py --key-mode business --batch batch-A

Exit code 1 if the server holds more (or fewer) tickets than intended.
"""
import argparse
import hashlib
import json
import sys
import uuid
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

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
DISTRIBUTOR = "DIST05"
ISSUE = "not_cooling"
# business mode: first start time per batch, so verify can read back every run's
# tickets. Gitignored; delete it after restarting the server (which forgets everything).
BATCH_STATE = Path(__file__).parent / ".day04_batches.json"

retry_counts: Counter[str] = Counter()
replays = 0  # responses with Idempotent-Replayed: true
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
def create_ticket(client: httpx.Client, body: dict, key_mode: str,
                  business_key: str | None) -> dict:
    global replays
    bucket.acquire()
    headers = {}
    if key_mode == "uuid-per-attempt":
        headers["Idempotency-Key"] = str(uuid.uuid4())  # inside the retry: new key every attempt
    elif key_mode == "business":
        headers["Idempotency-Key"] = business_key       # same key on every attempt
    resp = client.post("/v1/tickets", json=body, headers=headers)
    resp.raise_for_status()
    if resp.headers.get("Idempotent-Replayed", "").lower() == "true":
        replays += 1
    return resp.json()


def business_key(batch: str, n: int) -> str:
    return hashlib.sha256(f"{batch}|{DISTRIBUTOR}|{ISSUE}|{n}".encode()).hexdigest()


def batch_since(batch: str, run_since: str) -> str:
    """Earliest start time recorded for this batch (recording this run if first)."""
    try:
        state = json.loads(BATCH_STATE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        state = {}
    first = min(state.get(batch, run_since), run_since)
    state[batch] = first
    BATCH_STATE.write_text(json.dumps(state, indent=2) + "\n")
    return first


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
    parser = argparse.ArgumentParser(description="Create N tickets, optionally with idempotency keys.")
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--key-mode", choices=["none", "uuid-per-attempt", "business"],
                        default="none")
    parser.add_argument("--batch", default="batch-A",
                        help="business mode: fixed batch name; re-running it reuses its keys")
    args = parser.parse_args()

    run_id = datetime.now().strftime("%H%M%S")
    since = (datetime.now() - timedelta(seconds=5)).strftime(TS_FORMAT)
    if args.key_mode == "business":
        prefix = f"day4 {args.batch} #"
        since = batch_since(args.batch, since)  # read back earlier runs of the batch too
    else:
        prefix = f"day4 {run_id} #"
    started = time.monotonic()

    client = httpx.Client(base_url=BASE_URL, headers={"X-API-Key": API_KEY},
                          timeout=httpx.Timeout(TIMEOUT_S))
    before = server_ticket_count(client)
    print(f"run {run_id}: key-mode {args.key_mode}"
          + (f", batch {args.batch}" if args.key_mode == "business" else "")
          + f"; server holds {before} tickets; creating {args.count}")

    ok, failed = 0, []
    for n in range(1, args.count + 1):
        body = {
            "customer_id": f"CUST{(n % 9000) + 1:05d}",
            "distributor_id": DISTRIBUTOR,
            "issue_category": ISSUE,
            "tech_notes": f"{prefix}{n:04d}",
        }
        key = business_key(args.batch, n) if args.key_mode == "business" else None  # once per create
        try:
            t = create_ticket(client, body, args.key_mode, key)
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
    print(f"server replays: {replays}")

    print("\n--- server's view ---")
    print(f"server tickets: {before} -> {after} (+{new})")
    scope = (f"every run of batch {args.batch} since {since}" if args.key_mode == "business"
             else "this run")
    print(f"reading tickets changed since {since} to count each marker ({scope})...")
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
