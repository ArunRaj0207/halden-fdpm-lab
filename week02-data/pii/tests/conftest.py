import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import piilib as P  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def pii_fixed_state():
    """Build Day 11 FIXED + Day 12 FIXED once per test module; remove both at the end
    (same contract as rls/tests/conftest.py). Module scope, so a combined Day 14 run of
    rls/tests and pii/tests cannot leave one suite running on the other's teardown."""
    conn = P.connect(autocommit=True)
    P.fixed_state(conn)
    yield
    P.pii_reset(conn)
    P.rlslib.reset(conn)
    conn.close()


@pytest.fixture
def db():
    """Per-test connection. Each test runs inside one transaction that is rolled back."""
    conn = P.connect(autocommit=False)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()
