import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from db import connect  # noqa: E402


@pytest.fixture
def db():
    """One connection per test; everything a test changes is rolled back."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


@pytest.fixture
def can(db):
    def _can(user_id, action, resource_type, resource_id):
        return db.execute("SELECT halden_rbac.can(%s, %s, %s, %s)",
                          (user_id, action, resource_type, resource_id)).fetchone()[0]
    return _can
