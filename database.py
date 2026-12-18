"""Verified, single-target connections for both the application and tests."""

import os
import re
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

load_dotenv(Path(__file__).parent / ".env", interpolate=False)

TARGETS = {
    "development": ("DATABASE_URL", "paywall_demo"),
    "test": ("DATABASE_URL_TEST", "paywall_demo_test"),
}
ROLE = "paywall_app"
TEST_SCHEMA = re.compile(r"demo_test_[0-9a-f]{32}")
# Recognize libpq's simple quoted and unquoted values before libpq collapses
# duplicate keywords. No service, options, multi-host or query overrides.
FIELD = re.compile(r"([a-z]+)\s*=\s*('(?:[^'\\]|\\.)*'|(?:[^\s'\\]|\\.)+)(?:\s+|$)")


def connection_parameters(target):
    if target not in TARGETS:
        raise RuntimeError("Choose development or test explicitly.")
    setting, name = TARGETS[target]
    value = (os.getenv(setting) or "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {setting}")
    invalid = RuntimeError(f"Unsafe or invalid {setting} configuration.")
    if "\x00" in value or any(key in os.environ for key in
                              ("PGSERVICE", "PGOPTIONS", "PGHOSTADDR")):
        raise invalid
    if value.startswith(("postgresql://", "postgres://")):
        if not re.fullmatch(r"postgres(?:ql)?://[^@/?#\s]+@[^@/?#\s]+/[\w]+", value):
            raise invalid
    else:
        position = 0
        seen = set()
        while position < len(value):
            match = FIELD.match(value, position)
            if not match or match[1] in seen:
                raise invalid
            seen.add(match[1])
            position = match.end()
        if seen - {"user", "password", "host", "port", "dbname"}:
            raise invalid
    try:
        params = conninfo_to_dict(value)
    except (psycopg.Error, ValueError):
        raise invalid from None
    if (params.keys() - {"user", "password", "host", "port", "dbname"}
            or params.get("dbname") != name or params.get("user") != ROLE
            or params.get("host") not in ("localhost", "127.0.0.1", "::1")
            or params.get("port", "5432") != "5432"):
        raise invalid
    # Pin the actual address even when the configured hostname is localhost.
    params.update(hostaddr="::1" if params["host"] == "::1" else "127.0.0.1",
                  port="5432", connect_timeout=5, options="-c timezone=UTC")
    return params


def verify_connection(conn, target):
    identity = conn.execute("""
        SELECT current_database() AS db, current_user AS actor,
               session_user AS login, host(inet_server_addr()) AS address,
               inet_server_port() AS port
    """).fetchone()
    if (target not in TARGETS or identity["db"] != TARGETS[target][1]
            or identity["actor"] != ROLE or identity["login"] != ROLE
            or identity["address"] not in ("127.0.0.1", "::1")
            or identity["port"] != 5432):
        raise RuntimeError("PostgreSQL identity or endpoint mismatch.")


def get_connection(target="development", schema="public"):
    """Use as a context manager. Verify before any application or test SQL."""
    if schema != "public" and (target != "test" or not TEST_SCHEMA.fullmatch(schema)):
        raise RuntimeError("Invalid database schema.")
    params = connection_parameters(target)
    try:
        conn = psycopg.connect(**params, row_factory=dict_row)
    except psycopg.Error:
        raise RuntimeError(f"Cannot connect to the {target} database.") from None
    try:
        verify_connection(conn, target)
        conn.execute(sql.SQL("SET search_path TO {}, pg_temp").format(sql.Identifier(schema)))
        if conn.execute("SELECT current_schema() AS name").fetchone()["name"] != schema:
            raise RuntimeError("Requested schema is unavailable.")
        return conn
    except Exception:
        conn.close()
        raise
