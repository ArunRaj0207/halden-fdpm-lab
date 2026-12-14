"""Day 5: how far has the naive receiver drifted from the mock CRM?

Run from the repo root, with both servers up:

    uv run python week01-integrations/webhooks/compare.py

Reads the receiver's view from GET /debug/state, then asks the mock for the
same tickets via GET /admin/ticket_state (test-only, no auth/chaos). Exits 1
if any local status differs from the server.

Env: MOCK_URL (default http://127.0.0.1:8000), RECEIVER_URL (default
http://127.0.0.1:8001). 127.0.0.1, not localhost: see LOG.md Day 3.
"""

from __future__ import annotations

import os
import statistics
import sys
from collections import Counter

import httpx

MOCK_URL = os.environ.get("MOCK_URL", "http://127.0.0.1:8000")
RECEIVER_URL = os.environ.get("RECEIVER_URL", "http://127.0.0.1:8001")
BATCH = 200


def main() -> int:
    with httpx.Client(timeout=30, trust_env=False) as http:
        stats = http.get(f"{MOCK_URL}/admin/webhook_stats").raise_for_status().json()
        local = http.get(f"{RECEIVER_URL}/debug/state").raise_for_status().json()["tickets"]
        server: dict[str, dict] = {}
        ids = [t["ticket_id"] for t in local]
        for i in range(0, len(ids), BATCH):
            r = http.get(f"{MOCK_URL}/admin/ticket_state", params={"ids": ",".join(ids[i:i + BATCH])})
            r.raise_for_status()
            server.update({row["ticket_id"]: row for row in r.json()["data"]})

    pending = stats["queue_size"] + stats["in_flight"]
    print(f"sender: events={stats['events']} attempts={stats['attempts']} delivered={stats['delivered']} "
          f"retries={stats['retries']} dead={stats['dead']} bad_sig_attempts={stats['bad_sig_attempts']} "
          f"dials={stats['dials']} churn_every_s={stats['churn_every_s']}")
    if pending:
        print(f"WARNING: {pending} deliveries still pending; some differences may just be in flight.")
    if not local:
        print("Receiver has seen no tickets.")
        return 0

    status_diff, behind, ahead, extra = [], [], [], []
    for t in local:
        s = server.get(t["ticket_id"])
        if s is None:
            continue
        if t["status"] != s["status"]:
            status_diff.append((t, s))
        if t["version"] < s["version"]:
            behind.append((t, s))
        elif t["version"] > s["version"]:
            ahead.append((t, s))
        # real changes the receiver could have known about, approx: server version - lowest version seen + 1
        expected = s["version"] - t["min_version_seen"] + 1
        extra.append(t["messages"] - expected)

    msgs = [t["messages"] for t in local]
    total = sum(msgs)
    distinct = sum(t["distinct_events"] for t in local)
    missing = [i for i in ids if i not in server]

    print()
    print(f"tickets seen by receiver : {len(local)}")
    print(f"status differs from server: {len(status_diff)}")
    print(f"version behind server     : {len(behind)}   (stale overwrite or lost/pending event)")
    print(f"version ahead of server   : {len(ahead)}   (should be 0)")
    if missing:
        print(f"unknown to server         : {len(missing)}")
    print()
    print(f"messages_sent rows        : {total}")
    print(f"distinct event_ids        : {distinct}   -> duplicate messages: {total - distinct}")
    print(f"messages minus real changes (approx): {sum(extra)}")
    print(f"messages per ticket       : min {min(msgs)}  median {statistics.median(msgs):g}  max {max(msgs)}")
    hist = Counter(msgs)
    print("  histogram (messages: tickets): " + ", ".join(f"{k}: {hist[k]}" for k in sorted(hist)))

    print("\ntop 10 tickets by messages:")
    print(f"  {'ticket':<11} {'msgs':>4} {'events':>6}  {'local':<22} {'server':<22}")
    for t in sorted(local, key=lambda t: -t["messages"])[:10]:
        s = server.get(t["ticket_id"], {"status": "?", "version": 0})
        print(f"  {t['ticket_id']:<11} {t['messages']:>4} {t['distinct_events']:>6}  "
              f"{t['status'] + ' v' + str(t['version']):<22} {s['status'] + ' v' + str(s['version']):<22}")

    if status_diff:
        print("\nsample status mismatches (local -> server):")
        for t, s in status_diff[:10]:
            print(f"  {t['ticket_id']}: {t['status']} v{t['version']}  ->  {s['status']} v{s['version']}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
