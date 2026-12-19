import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rlslib import connect, fixed_state, reset  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def rls_fixed_state():
    """Build the FIXED state once for the session; roll everything back at the end."""
    conn = connect(autocommit=True)
    fixed_state(conn)
    yield
    reset(conn)
    conn.close()


@pytest.fixture
def db():
    """Per-test connection. Each test runs inside one transaction that is rolled back."""
    conn = connect(autocommit=False)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()
