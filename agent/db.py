"""Run read-only queries on the Snowflake warehouse and return JSON-friendly rows."""

import os
import re
import threading
from datetime import date, datetime, time
from decimal import Decimal

import snowflake.connector
from snowflake.connector import DictCursor
from snowflake.connector.errors import Error as SnowflakeError
from snowflake.connector.errors import ProgrammingError, ReauthenticationRequest

MAX_ROWS = 50
TIMEOUT_SECONDS = 10
SELECT_ONLY = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)


class QueryError(Exception):
    """The SQL failed in Snowflake; Claude can read the message and fix the query."""


class Blocked(QueryError):
    """The SQL isn't a read-only SELECT, so it was never sent."""


class WarehouseUnavailable(Exception):
    """Snowflake can't be reached or the settings are wrong; fixing the SQL won't help."""


_conn = None
_lock = threading.Lock()


def _settings() -> dict:
    """Build the conenction arguments from the SNOWFLAKE_* environment variables."""
    env = os.environ
    args = {
        "account": env["SNOWFLAKE_ACCOUNT"],
        "user": env["SNOWFLAKE_USER"],
        "role": env.get("SNOWFLAKE_ROLE"),
        "warehouse": env.get("SNOWFLAKE_WAREHOUSE"),
        "database": env.get("SNOWFLAKE_DATABASE", "RETAIL_DW"),
        "schema": env.get("SNOWFLAKE_SCHEMA", "ANALYTICS"),
        "client_session_keep_alive": True,
        "login_timeout": 20,
        "session_parameters": {
            "STATEMENT_TIMEOUT_IN_SECONDS": 60,
            "QUERY_TAG": "retail-agent",
        },
        "enable_server_session_keep_alive_auto_detection": False,
        "STATEMENT_TIMEOUT_IN_SECONDS": TIMEOUT_SECONDS,
    }

    from pathlib import Path

    if env.get("SNOWFLAKE_PRIVATE_KEY_FILE"):
        args["private_key"] = Path(env["SNOWFLAKE_PRIVATE_KEY_FILE"]).read_text()

    return {k: v for k, v in args.items() if v is not None and v != ""}


def _connection():
    """Return the shared connection, opening it on first use or after it dropped."""
    global _conn
    with _lock:
        if _conn is None or _conn.is_closed():
            try:
                _conn = snowflake.connector.connect(**_settings())
            except KeyError as missing:
                raise WarehouseUnavailable(
                    f"{missing.args[0]} is not set in .env"
                ) from None
            except SnowflakeError as error:
                raise WarehouseUnavailable(_message(error)) from error
        return _conn


def _reset() -> None:
    """Forget a broken connection so the next query opens a fresh one."""
    global _conn
    with _lock:
        if _conn is not None:
            try:
                _conn.close()
            except SnowflakeError:
                pass
        _conn = None


def _message(error: SnowflakeError) -> str:
    """Snowflake puts the useful part on later lines, so keep the whole message on one line."""
    return " ".join(str(getattr(error, "msg", None) or error).split())[:500]


def _plain(value: object) -> object:
    """Turn Snowflake values into JSON-friendly ones."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    return value


def run(sql: str, params: tuple | None = None, limit: int = MAX_ROWS) -> list[dict]:
    """Run one SELECT and return up to `limit` rows as dicts with lowercase column names"""

    if not SELECT_ONLY.match(sql):
        raise Blocked("Only a single read-only SELECT (or WITH ... SELECT) is allowed.")

    conn = _connection()

    try:
        with conn.cursor(DictCursor) as cur:
            cur.execute(sql, params)
            rows = cur.fetchmany(limit)
    except ReauthenticationRequest:
        _reset()
    except ProgrammingError as error:
        raise QueryError(_message(error)) from error
    except SnowflakeError as error:
        _reset()
        raise WarehouseUnavailable(_message(error)) from error

    return [{key.lower(): _plain(value) for key, value in row.items()} for row in rows]
