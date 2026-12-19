"""Real PostgreSQL transaction boundaries, simulated HTTPS only."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from threading import Barrier, Event
from unittest.mock import Mock
from uuid import uuid4

import psycopg
import pytest

from brevo import BrevoClient
from email_service import EmailService, RefreshError
from email_store import EmailStore
from email_templates import infrastructure_test, verification
import email_tool
from server import CONFIG

SENDER = "sender@example.com"
RECIPIENT = "admin@example.com"
ID = "<mail.1@relay.example.com>"


def restart(schema):
    settings = CONFIG["email"]
    return EmailService(EmailStore(target="test", schema=schema), BrevoClient(settings), settings, SENDER)


@pytest.fixture
def service(schema, wire, response):
    wire.return_value.getresponse.return_value = response(201, {"messageId": ID})
    return restart(schema)


@pytest.fixture
def key():
    return uuid4()


def submit(service, key):
    return service.submit(key, RECIPIENT, infrastructure_test())


def history(service):
    with service.store.connect() as conn:
        return conn.execute("SELECT * FROM email_delivery_attempts ORDER BY id").fetchall()


def test_accepted_replayed_conflicts_and_restart(service, key, schema, wire):
    first = submit(service, key)
    assert first["status"] == "accepted" and first["provider_id"] == ID
    assert first["created_at"] <= first["accepted_at"] <= first["updated_at"]
    assert first["delivered_at"] is None and first["accepted_at"].utcoffset().total_seconds() == 0
    assert submit(restart(schema), key) == first
    with pytest.raises(ValueError, match="Conflicting"):
        service.submit(key, RECIPIENT, verification("012345", 5))
    with pytest.raises(ValueError, match="Conflicting"):
        service.submit(key, "other@example.com", infrastructure_test())
    with pytest.raises(RuntimeError):
        service.submit(uuid4(), RECIPIENT + "\ncc", infrastructure_test())
    wire.return_value.request.assert_called_once()
    attempt, = history(service)
    assert attempt["outcome"] == "accepted" and attempt["http_status"] == 201


def test_provider_identifier_collision_never_links_messages(service, key, wire, response):
    first = submit(service, key)
    other = uuid4()
    second = submit(service, other)
    assert second["status"] == "uncertain" and second["provider_id"] is None
    assert second["error_category"] == "duplicate"
    wire.return_value.getresponse.return_value = response(200, {"events": [event("delivered", tag=other.hex)]})
    with pytest.raises(RefreshError):
        service.refresh(other)
    assert submit(service, key) == first
    assert submit(service, other) == second
    assert [c.args[0] for c in wire.return_value.request.call_args_list] == ["POST", "POST", "GET"]


def test_concurrent_duplicate_and_no_lock_during_send(service, schema, key, wire, response):
    started, release = Event(), Event()
    begin = Barrier(2)

    def pause():
        started.set()
        assert release.wait(15)
        return response(201, {"messageId": ID})

    def send():
        instance = restart(schema)
        begin.wait(10)
        return submit(instance, key)

    wire.return_value.getresponse.side_effect = pause
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(send) for _ in range(2)]
        try:
            assert started.wait(10)
            with service.store.connect() as conn:
                row = conn.execute("SELECT * FROM email_messages FOR UPDATE NOWAIT").fetchone()
                assert row["status"] == "submitting" and row["attempt_count"] == 1
                attempt = conn.execute("SELECT * FROM email_delivery_attempts FOR UPDATE NOWAIT").fetchone()
                assert attempt["outcome"] == "submitting" and not attempt["completed_at"]
            assert submit(service, key)["status"] == "submitting"
            with pytest.raises(RuntimeError, match="claimed"):
                service.store.claim(key, 1)
        finally:
            release.set()
        results = [future.result()["status"] for future in futures]
    assert "accepted" in results and set(results) <= {"recorded", "submitting", "accepted"}
    assert len(history(service)) == 1
    wire.return_value.request.assert_called_once()


def test_retries_same_key_body_and_no_lock(service, wire, key, monkeypatch, response):
    waits = []

    def sleep(seconds):
        with service.store.connect() as conn:
            row = conn.execute("SELECT * FROM email_messages FOR UPDATE NOWAIT").fetchone()
            assert row["status"] == "temporary_failure"
        assert submit(service, key)["status"] == "temporary_failure"
        waits.append(seconds)

    monkeypatch.setattr("email_service.time.sleep", sleep)
    conn = wire.return_value
    conn.connect.side_effect = [ConnectionRefusedError(), None, None]
    conn.getresponse.side_effect = [
        response(429, {}, **{"Retry-After": "8"}), response(201, {"messageId": ID})]
    assert submit(service, key)["status"] == "accepted"
    assert waits == [2, 8]
    calls = conn.request.call_args_list
    assert len(calls) == 2 and calls[0] == calls[1]
    assert json.loads(calls[0].kwargs["body"])["headers"]["idempotencyKey"] == str(key)
    attempts = history(service)
    assert [a["attempt_number"] for a in attempts] == [1, 2, 3]
    assert [a["error_category"] for a in attempts] == ["connect", "rate_limit", None]
    assert [a["retry_delay_seconds"] for a in attempts] == [2, 8, None]


@pytest.mark.parametrize("wait,expected", [("0", [2, 5]), ("61", [])])
def test_limits_and_exhaustion(service, schema, key, wire, response, wait, expected, monkeypatch):
    delays = []
    monkeypatch.setattr("email_service.time.sleep", delays.append)
    wire.return_value.getresponse.return_value = response(429, {}, **{"Retry-After": wait})
    result = submit(service, key)
    assert result["status"] == "temporary_failure"
    assert submit(restart(schema), key) == result
    assert delays == expected and result["attempt_count"] == 1 + len(expected)
    assert wire.return_value.request.call_count == result["attempt_count"]
    assert history(service)[-1]["retry_delay_seconds"] is None


@pytest.mark.parametrize("status,code,state", [
    (403, "permission_denied", "permanent_failure"), (400, "duplicate_parameter", "uncertain"),
    (502, None, "uncertain"), (201, None, "uncertain"),
])
def test_no_retry_and_no_sensitive_content(service, schema, key, email_env, wire, response,
                                         status, code, state, capsys, caplog):
    mail = verification("012345", 5)
    raw = {"code": code, "message": email_env + mail.text + mail.html}
    wire.return_value.getresponse.return_value = response(status, raw)
    row = service.submit(key, RECIPIENT, mail)
    assert row["status"] == state
    assert restart(schema).submit(key, RECIPIENT, mail) == row
    wire.return_value.request.assert_called_once()
    with service.store.connect() as conn:
        messages = conn.execute("SELECT * FROM email_messages").fetchall()
    saved = repr([v for row in messages + history(service) for v in row.values() if isinstance(v, str)])
    saved += caplog.text + str(capsys.readouterr())
    for sensitive in (email_env, mail.text, mail.html, mail.subject, "012345"):
        assert sensitive not in saved


def test_stop_before_claim_does_not_recreate_content(service, schema, key, monkeypatch, wire):
    monkeypatch.setattr(service.store, "claim", Mock(side_effect=KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        submit(service, key)
    assert submit(restart(schema), key)["status"] == "recorded"
    assert not history(service)
    wire.assert_not_called()


def age_claim(store):
    with store.connect() as conn:
        conn.execute("""
            UPDATE email_messages SET created_at = created_at - interval '5 minutes',
                updated_at = updated_at - interval '5 minutes'
        """)
        conn.execute("UPDATE email_delivery_attempts SET started_at = started_at - interval '5 minutes'")


@pytest.mark.parametrize("stage", ["connect", "getresponse"])
def test_process_interruption(service, key, schema, wire, stage):
    getattr(wire.return_value, stage).side_effect = KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        submit(service, key)
    assert service.store.status(key)["status"] == "submitting"
    age_claim(service.store)
    restarted = restart(schema)
    assert submit(restarted, key)["status"] == "uncertain"
    attempt, = history(service)
    assert attempt["error_category"] == "interrupted" and attempt["completed_at"]
    assert wire.return_value.request.call_count == (stage == "getresponse")


@pytest.mark.parametrize("committed", [True, False])
def test_finalize_outage(service, key, wire, schema, monkeypatch, committed):
    connect = service.store.connect
    calls = 0

    @contextmanager
    def fail_finalization():
        nonlocal calls
        calls += 1
        with connect() as conn:
            yield conn
            if calls == 3 and not committed:
                raise psycopg.OperationalError()
        if calls == 3:
            raise psycopg.OperationalError()

    monkeypatch.setattr(service.store, "connect", fail_finalization)
    result = submit(service, key)
    assert result["status"] == ("accepted" if committed else "uncertain")
    assert result["error_category"] == (None if committed else "finalization")
    assert result["provider_id"] == ID
    assert submit(restart(schema), key) == result
    wire.return_value.request.assert_called_once()
    assert len(history(service)) == 1


def test_sustained_finalize_outage(service, key, wire, schema, monkeypatch):
    monkeypatch.setattr(service.store, "finish", Mock(side_effect=psycopg.OperationalError()))
    with pytest.raises(psycopg.OperationalError):
        submit(service, key)
    restarted = restart(schema)
    age_claim(restarted.store)
    assert submit(restarted, key)["status"] == "uncertain"
    wire.return_value.request.assert_called_once()


def test_interrupted_backoff_stays_stopped(service, key, wire, response, schema, monkeypatch):
    monkeypatch.setattr("email_service.time.sleep", Mock(side_effect=KeyboardInterrupt))
    wire.return_value.getresponse.return_value = response(429)
    with pytest.raises(KeyboardInterrupt):
        submit(service, key)
    assert submit(restart(schema), key)["status"] == "temporary_failure"
    assert len(history(service)) == 1
    wire.return_value.request.assert_called_once()



def event(kind, second=1, **changes):
    return {"event": kind, "messageId": ID, "email": RECIPIENT, "from": SENDER,
            "date": f"2026-01-02T01:02:{second:02d}Z"} | changes


def test_refresh_progression(service, key, wire, response, schema):
    original = submit(service, key)
    attempt = history(service)

    def refresh(*rows):
        wire.return_value.getresponse.return_value = response(200, {"events": rows})
        return service.refresh(key)

    assert refresh() == original
    assert refresh(event("unknown"), event("requests")) == original
    deferred = refresh(event("deferred", 3), event("requests", 2))
    assert deferred["status"] == "deferred" and not deferred["delivered_at"]
    assert refresh(event("requests", 1), event("deferred", 3)) == deferred
    delivered = refresh(event("delivered", 4), event("deferred", 3), event("delivered", 4))
    assert delivered["status"] == "delivered"
    assert delivered["delivered_at"] >= delivered["accepted_at"] == original["accepted_at"]
    assert delivered["provider_event_at"] == datetime(2026, 1, 2, 1, 2, 4, tzinfo=timezone.utc)
    assert refresh(event("requests"), event("hardBounces")) == delivered
    assert submit(restart(schema), key) == delivered
    assert history(service) == attempt
    assert [c.args[0] for c in wire.return_value.request.call_args_list].count("POST") == 1


@pytest.mark.parametrize("kind", ["hardBounces", "blocked", "invalid", "error", "bounces"])
def test_confirmed_failure_and_late_events(service, key, wire, response, kind):
    submit(service, key)
    wire.return_value.getresponse.side_effect = [
        response(200, {"events": [event("softBounces")]}),
        response(200, {"events": [event(kind, 2), event("requests")]}),
        response(200, {"events": [event("deferred"), event("requests")]}),
    ]
    assert service.refresh(key)["status"] == "deferred"
    failed = service.refresh(key)
    assert failed["status"] == "delivery_failed" and not failed["delivered_at"]
    assert service.refresh(key) == submit(service, key) == failed
    assert len(history(service)) == 1


def test_failed_lookup_preserves_acceptance(service, key, wire, response):
    original = submit(service, key)
    attempts = history(service)
    for error in (TimeoutError(), response(429), response(401), response(200, b"invalid"),
                  response(200, {"events": [event("delivered", messageId="<other@provider>")]}),
                  response(200, {"events": [event("delivered")] * 100})):
        wire.return_value.getresponse.side_effect = [error]
        with pytest.raises(RefreshError):
            service.refresh(key)
        assert service.store.status(key) == original
    assert attempts == history(service)
    assert [c.args[0] for c in wire.return_value.request.call_args_list] == ["POST"] + ["GET"] * 6


@pytest.mark.parametrize("known", [True, False])
def test_rewritten_delivery_after_restart_is_all_or_nothing(service, schema, key, wire, response, known):
    conn = wire.return_value
    if not known:
        conn.getresponse.side_effect = [TimeoutError()]
    original = submit(service, key)
    assert original["status"] == ("accepted" if known else "uncertain")
    attempts = history(service)
    restarted = restart(schema)
    delivered = event("delivered", tag=key.hex) | {"from": "sender@5000001.brevosend.com"}
    request = event("requests", tag=key.hex)
    for conflict in ({"email": "other@example.com"}, {"messageId": "<other@provider>"},
                     {"tag": uuid4().hex}, {"tags": [key.hex, "other"]}):
        conn.getresponse.side_effect = [response(200, {"events": [delivered, request | conflict]})]
        with pytest.raises(RefreshError):
            restarted.refresh(key)
        assert restarted.store.status(key) == original

    conn.getresponse.side_effect = [response(200, {"events": [delivered, request]})]
    result = restarted.refresh(key)
    assert result["status"] == "delivered" and result["provider_id"] == ID
    assert result["sender"] == SENDER and result["attempt_count"] == 1
    assert restarted.refresh(key) == submit(restarted, key) == result
    assert history(service) == attempts
    assert [c.args[0] for c in conn.request.call_args_list] == ["POST"] + ["GET"] * 5


def test_uncertain_needs_unique_tag_and_recipient(service, schema, key, wire, response):
    sent = event("requests", tag=key.hex)
    wire.return_value.getresponse.side_effect = [
        TimeoutError(),
        response(200, {"events": []}),
        response(200, {"events": [event("delivered")]}),
        response(200, {"events": [sent, sent | {"messageId": "<other@provider>"}]}),
        response(200, {"events": [sent | {"email": "other@example.com"}]}),
        response(200, {"events": [sent]}),
        response(200, {"events": [event("delivered", 2)]}),
    ]
    original = submit(service, key)
    assert original["status"] == "uncertain" and not original["provider_id"]
    restarted = restart(schema)
    assert submit(restarted, key) == restarted.refresh(key) == original
    for _ in range(3):
        with pytest.raises(RefreshError):
            restarted.refresh(key)
        assert restarted.store.status(key) == original
    accepted = restarted.refresh(key)
    assert accepted["status"] == "accepted" and accepted["provider_id"] == ID
    assert restarted.refresh(key)["status"] == "delivered"
    attempt, = history(service)
    assert attempt["outcome"] == "uncertain" and attempt["error_category"] == "timeout"
    calls = wire.return_value.request.call_args_list
    assert [c.args[0] for c in calls] == ["POST"] + ["GET"] * 6
    assert key.hex in calls[1].args[1] and "messageId=" in calls[-1].args[1]


def test_concurrent_refresh_cannot_regress_delivery(service, key, response, wire):
    submit(service, key)
    started, release = Event(), Event()

    def slow():
        started.set()
        assert release.wait(10)
        return response(200, {"events": [event("deferred")]})

    wire.return_value.getresponse.side_effect = slow
    with ThreadPoolExecutor(1) as pool:
        late = pool.submit(service.refresh, key)
        try:
            assert started.wait(10)
            wire.return_value.getresponse.side_effect = [response(200, {"events": [event("delivered")]})]
            confirmed = service.refresh(key)
            assert confirmed["status"] == "delivered"
        finally:
            release.set()
        assert late.result() == confirmed


def test_owner_commands_simulated(service, key, wire, response, email_env, monkeypatch, capsys):
    # Substitute the verified disposable schema and mock transport before confirmation.
    monkeypatch.setattr(email_tool, "EmailStore", lambda **kwargs: service.store)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "SEND")
    args = ["send-test", str(key), "--confirm"]
    assert email_tool.main(args) == email_tool.main(args) == 0
    monkeypatch.delenv("BREVO_API_KEY")
    assert email_tool.main(["status", str(key)]) == 0
    monkeypatch.setenv("BREVO_API_KEY", email_env)
    wire.return_value.request.assert_called_once()
    payload = json.loads(wire.return_value.request.call_args.kwargs["body"])
    assert payload["to"] == [{"email": RECIPIENT}]
    assert payload["htmlContent"] == infrastructure_test().html
    wire.return_value.getresponse.return_value = response(200, {"events": [event("delivered")]})
    assert email_tool.main(["refresh", str(key)]) == 0
    output = capsys.readouterr().out
    assert "accepted" in output and "delivered" in output
    assert all(value not in output for value in (RECIPIENT, SENDER, ID, email_env, payload["htmlContent"]))


def test_schema_integrity(service, key):
    row = submit(service, key)
    with service.store.connect() as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute("INSERT INTO email_delivery_attempts (message_id, attempt_number) VALUES (-1, 1)")
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute("""
                INSERT INTO email_messages (operation_id, message_type, sender, recipient)
                SELECT operation_id, message_type, sender, recipient FROM email_messages
            """)
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute("INSERT INTO email_delivery_attempts (message_id, attempt_number) VALUES (%s, 1)",
                         (row["id"],))
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute("""
                INSERT INTO email_messages (operation_id, message_type, sender, recipient,
                                        provider_id, status, attempt_count, created_at, accepted_at)
                SELECT gen_random_uuid(), message_type, sender, recipient,
                       provider_id, status, attempt_count, created_at, accepted_at FROM email_messages
            """)
        for statement in (
            "UPDATE email_messages SET status='unknown'",
            "UPDATE email_messages SET status='delivered'",
            "UPDATE email_messages SET attempt_count=6",
            "UPDATE email_messages SET updated_at=created_at - interval '1 second'",
            "UPDATE email_messages SET accepted_at=created_at - interval '1 second'",
            """UPDATE email_messages SET status='delivered', provider_event_at=now(),
                   delivered_at=accepted_at - interval '1 second'""",
            "UPDATE email_delivery_attempts SET attempt_number=0",
            "UPDATE email_delivery_attempts SET outcome='unknown'",
            "UPDATE email_delivery_attempts SET completed_at=started_at - interval '1 second'",
            "UPDATE email_delivery_attempts SET http_status=700",
            "UPDATE email_delivery_attempts SET error_category='unfiltered'",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(statement)
    for statement in ("UPDATE email_messages SET attempt_count=2", "DELETE FROM email_delivery_attempts",
                      "UPDATE email_delivery_attempts SET attempt_number=2"):
        with pytest.raises(psycopg.errors.CheckViolation), service.store.connect() as conn:
            conn.execute(statement)
    assert service.store.status(key) == row
