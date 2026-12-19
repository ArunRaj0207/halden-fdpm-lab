"""Connection helper. Reads SUPABASE_DB_URL from the environment only (no .env parsing
here) and never prints it: connection errors are reported without host or password."""
import os
import sys

import psycopg


def connect(autocommit=False):
    url = os.environ.get("SUPABASE_DB_URL", "").strip()
    if not url:
        sys.exit("SUPABASE_DB_URL is not set in the environment "
                 "(on the Mac: uv run --env-file .env python week02-data/rbac/run_steps.py)")
    try:
        # prepare_threshold=None: Supabase's transaction pooler does not support
        # server-side prepared statements.
        return psycopg.connect(url, autocommit=autocommit, prepare_threshold=None)
    except psycopg.OperationalError as e:
        state = getattr(e, "sqlstate", None) or "n/a"
        sys.exit(f"could not connect using SUPABASE_DB_URL ({type(e).__name__}, sqlstate {state}; "
                 "details hidden because they can contain the host)")
