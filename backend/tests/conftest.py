"""Shared pytest fixtures for the CRFA backend."""

import tempfile
from pathlib import Path

import pytest

from crfa.db import get_connection, init_db


@pytest.fixture
def db_conn():
    """A connection to a fresh, isolated temp database with the full schema.

    The temp file is removed automatically after the test.
    """
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "crfa_test.db"
        init_db(db_path)
        conn = get_connection(db_path)
        try:
            yield conn
        finally:
            conn.close()
