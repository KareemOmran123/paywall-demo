"""All DDL is restricted to fresh random schemas on the verified test connection."""

from copy import deepcopy
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace
import secrets
import re
import shutil
import tempfile
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from psycopg import sql

from database import get_connection, TEST_SCHEMA, verify_connection
from migrate import migrate
from reports import Reports
from server import CONFIG
import sessions
from storage_files import disposable_root


@pytest.fixture(autouse=True)
def offline_email(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("Unexpected outbound HTTPS connection.")

    monkeypatch.setattr("http.client.HTTPSConnection.connect", refuse)
    monkeypatch.setattr("requests.Session.send", refuse)
    monkeypatch.delenv("STRIPE_LOG", raising=False)
    for name, prefix in (("STRIPE_SECRET_KEY", "sk_test_"), ("STRIPE_PUBLISHABLE_KEY", "pk_test_"),
                         ("STRIPE_WEBHOOK_SECRET", "whsec_")):
        monkeypatch.setenv(name, prefix + secrets.token_hex(24))
    monkeypatch.setenv("APP_SECRET_KEY", secrets.token_urlsafe(48))
    for name in ("BREVO_API_KEY", "SENDER_EMAIL", "ADMIN_EMAIL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def email_env(monkeypatch, offline_email):
    key = uuid4().hex
    monkeypatch.setenv("BREVO_API_KEY", key)
    monkeypatch.setenv("SENDER_EMAIL", "sender@example.com")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    return key


@pytest.fixture
def mail(monkeypatch, email_env):
    """Exercise EmailService and its real ledger, capturing only fictional test mail."""
    from email_service import Submission

    inbox = {}

    def send(client, operation, sender, recipient, email):
        inbox[recipient] = re.search(r"Enter ([0-9]{6}) ", email.text)[1]
        return Submission("accepted", http_status=201, provider_id=f"<{operation}@example.com>")

    monkeypatch.setattr("brevo.BrevoClient.send", send)
    return inbox


@pytest.fixture
def wire(monkeypatch, email_env):
    """Every provider exchange uses a mock before DNS or TLS."""
    factory = MagicMock()
    monkeypatch.setattr("brevo.HTTPSConnection", factory)
    return factory


@pytest.fixture
def response():
    import json

    def make(status=201, data=None, **headers):
        reply = MagicMock()
        reply.__enter__.return_value = reply
        reply.status = status
        reply.getheader.side_effect = headers.get
        reply.read.return_value = data if isinstance(data, bytes) else json.dumps(data).encode()
        return reply

    return make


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


def install_scripts(storage):
    for name in ("fragmentation-v1.sql", "fragmentation-v2.sql", "security-v1.sql"):
        shutil.copyfile(Path("storage/diagnostic_scripts") / name, storage.root / "diagnostic_scripts" / name)


@pytest.fixture
def stripe_sessions(monkeypatch):
    from fake_stripe import Sessions

    service = Sessions()
    client = SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(sessions=service)))
    monkeypatch.setattr("stripe.StripeClient", lambda *args, **kwargs: client)
    return service


@pytest.fixture
def app(schema, root, clock, stripe_sessions):
    service = Reports(deepcopy(CONFIG), target="test", schema=schema, root=root)
    install_scripts(service.storage)
    return service


def customer_token(app):
    """Seed a verified owner for report tests independent of email transport."""
    with app.connect() as conn:
        current = sessions.now(conn)
        customer = conn.execute("""
            INSERT INTO customers(email, created_at, verified_at) VALUES (%s,%s,%s) RETURNING id
        """, (uuid4().hex + "@example.com", current, current)).fetchone()
        return sessions.issue(conn, customer["id"], app.config["auth"], current)


@pytest.fixture
def token(app):
    return customer_token(app)


@pytest.fixture
def sample():
    return Path("samples/database_ouput.json").read_bytes()


@pytest.fixture
def report(app, token, sample):
    return app.upload(token, uuid4(), sample)["report_id"]
