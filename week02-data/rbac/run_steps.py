"""Day 10 walkthrough: reset, migrate to a step, run pytest, three times.

    step 1: migrations 01-04  (Bug A and Bug B both present)
    step 2: migrations 01-05  (Bug A fixed)
    step 3: migrations 01-06  (Bug B fixed)

On the Mac:  uv run --env-file .env python week02-data/rbac/run_steps.py
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEPS = [("04", "Step 1: migrations 01-04 (transfer_region appends; can() reads the assignment cache)"),
         ("05", "Step 2: + 05 transfer_region replaces the grant"),
         ("06", "Step 3: + 06 can() reads service_tickets.technician_id, cache dropped")]

for to, title in STEPS:
    bar = "=" * 78
    print(f"\n{bar}\n{title}\n{bar}", flush=True)
    r = subprocess.run([sys.executable, str(HERE / "migrate.py"), "--reset", "--to", to])
    if r.returncode:
        sys.exit("migration failed; stopping")
    print(flush=True)
    subprocess.run([sys.executable, "-m", "pytest", str(HERE / "tests"), "-v", "--tb=short",
                    "-p", "no:cacheprovider"])
