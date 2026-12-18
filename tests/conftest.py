"""All DDL is restricted to fresh random schemas on the verified test connection."""

from copy import deepcopy
from datetime import datetime, timezone, timedelta
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

import pytest
from psycopg import sql

from database import get_connection, TEST_SCHEMA, verify_connection
from migrate import migrate
from reports import Reports
from server import CONFIG
import sessions
from storage_files import disposable_root


def schema_ddl(conn, schema, *, drop=False):
    if not TEST_SCHEMA.fullmatch(schema):
        raise RuntimeError("Refusing non-disposable schema.")
    verify_connection(conn, "test")
    statement = "DROP SCHEMA {} CASCADE" if drop else "CREATE SCHEMA {}"
    conn.execute(sql.SQL(statement).format(sql.Identifier(schema)))


@pytest.fixture
def empty_schema():
    schema = "demo_test_" + uuid4().hex
    with get_connection("test") as conn:
        schema_ddl(conn, schema)
    try:
        yield schema
    finally:
        with get_connection("test") as conn:
            schema_ddl(conn, schema, drop=True)


@pytest.fixture
def schema(empty_schema):
    migrate("test", empty_schema)
    return empty_schema


class Clock:
    value = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def advance(self, seconds):
        self.value += timedelta(seconds=seconds)


@pytest.fixture
def clock(monkeypatch):
    timer = Clock()
    monkeypatch.setattr(sessions, "now", lambda conn: timer.value)
    return timer


@pytest.fixture
def root():
    path = Path(tempfile.gettempdir()) / ("paywall_test_" + uuid4().hex)
    disposable_root(path).mkdir()
    try:
        yield path
    finally:
        disposable_root(path)
        shutil.rmtree(path)


@pytest.fixture
def app(schema, root, clock):
    service = Reports(deepcopy(CONFIG), target="test", schema=schema, root=root)
    service.storage.diagnostic().write_bytes(b"-- test diagnostic")
    return service


@pytest.fixture
def token(app):
    return app.guest(None)


@pytest.fixture
def sample():
    return Path("samples/database_ouput.json").read_bytes()


@pytest.fixture
def report(app, token, sample):
    return app.upload(token, uuid4(), sample)["report_id"]
