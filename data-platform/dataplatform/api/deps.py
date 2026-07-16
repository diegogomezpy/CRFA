"""Shared API dependencies and error-status mapping."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator

from dataplatform import config
from dataplatform.db import get_connection, init_db

# DataError.code -> HTTP status. Anything unmapped is a 422 (unprocessable):
# the request was well-formed but could not be served (e.g. no snapshot found).
# 400s are malformed/invalid inputs.
HTTP_STATUS_BY_CODE: dict[str, int] = {
    "invalid_param": 400,
    "missing_param": 400,
}
DEFAULT_ERROR_STATUS = 422


def get_conn() -> Iterator[sqlite3.Connection]:
    """A read-only-style connection to the configured database (per request)."""
    init_db(config.DB_PATH)
    conn = get_connection(config.DB_PATH)
    try:
        yield conn
    finally:
        conn.close()
