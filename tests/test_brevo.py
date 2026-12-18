"""Exercise the actual REST adapter with no external network."""

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.client import RemoteDisconnected
import json
import ssl
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest

from brevo import BrevoClient, MAX_BYTES
from email_service import DeliveryEvent, RefreshError, Submission
from email_templates import infrastructure_test
from server import CONFIG

ID = "<mail.1@relay.example.com>"
SENDER = "sender@example.com"
RECIPIENT = "admin@example.com"


def send():
    return BrevoClient(CONFIG["email"]).send(uuid4(), SENDER, RECIPIENT, infrastructure_test())


def test_request(wire, response, email_env):
    conn = wire.return_value
    conn.getresponse.return_value = response(201, {"messageId": ID})
    key = uuid4()
    mail = infrastructure_test()
    client = BrevoClient(CONFIG["email"] | {"sender_name": "Démonstration"})
    assert client.send(key, SENDER, RECIPIENT, mail) == Submission("accepted", None, 201, ID)
    assert wire.call_args.args == ("api.brevo.com",)
    assert wire.call_args.kwargs["timeout"] == 10
    context = wire.call_args.kwargs["context"]
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    assert conn.request.call_args.args == ("POST", "/v3/smtp/email")
    params = conn.request.call_args.kwargs
    assert params["headers"] == {"api-key": email_env, "Accept": "application/json",
                                 "Content-Type": "application/json"}
    assert json.loads(params["body"].decode()) == {
        "sender": {"name": "Démonstration", "email": SENDER}, "to": [{"email": RECIPIENT}],
        "subject": mail.subject, "htmlContent": mail.html,
        "headers": {"idempotencyKey": str(key)}, "tags": [key.hex],
    }
    conn.close.assert_called_once()


@pytest.mark.parametrize("data", [
    b"not JSON", b"\xff", b"x" * (MAX_BYTES + 1), None, [], {}, {"messageId": 1},
    b'{"messageId":"<a@one>","messageId":"<b@two>"}',
    {"messageId": ""}, {"messageId": "<one@host>\n"}, {"messageId": "no brackets"},
    {"messageId": ID, "messageIds": [ID]}, {"messageId": "<" + "a" * 255 + "@host>"},
])
def test_ambiguous_acceptance(wire, response, data):
    wire.return_value.getresponse.return_value = response(201, data)
    assert send() == Submission("uncertain", "invalid_response", 201)


@pytest.mark.parametrize("status,code,outcome,category", [
    (200, None, "uncertain", "unexpected_status"), (202, None, "uncertain", "unexpected_status"),
    (302, None, "uncertain", "unexpected_status"), (307, None, "uncertain", "unexpected_status"),
    (400, "duplicate_parameter", "uncertain", "duplicate"),
    (409, "duplicate_request", "uncertain", "duplicate"),
    (400, "invalid_parameter", "permanent_failure", "rejected"),
    (401, None, "permanent_failure", "authentication"), (403, None, "permanent_failure", "authentication"),
    (408, None, "uncertain", "unexpected_status"), (500, None, "uncertain", "provider_error"),
    (503, None, "uncertain", "provider_error"),
])
def test_errors_and_no_redirects(wire, response, email_env, status, code, outcome, category, capsys, caplog):
    wire.return_value.getresponse.return_value = response(
        status, {"code": code, "message": email_env}, Location="https://invalid.example.com/")
    result = send()
    assert result == Submission(outcome, category, status)
    assert email_env not in repr(result) + str(capsys.readouterr()) + caplog.text
    wire.assert_called_once()
    wire.return_value.request.assert_called_once()


@pytest.mark.parametrize("headers,delay", [
    ({}, 0), ({"x-sib-ratelimit-reset": "8", "Retry-After": "1"}, 8),
    ({"x-sib-ratelimit-reset": "5", "Retry-After": "60"}, 60),
    ({"Retry-After": "999"}, 999), ({"Retry-After": "bad"}, None),
])
def test_rate_limits(wire, response, headers, delay):
    wire.return_value.getresponse.return_value = response(429, {}, **headers)
    assert send() == Submission("temporary_failure", "rate_limit", 429, retry_after=delay)


def test_retry_date(wire, response):
    when = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=45), usegmt=True)
    wire.return_value.getresponse.return_value = response(429, {}, **{"Retry-After": when})
    assert 40 <= send().retry_after <= 45


def test_response_read_timeout_retains_status(wire, response):
    reply = response(201)
    reply.read.side_effect = TimeoutError()
    wire.return_value.getresponse.return_value = reply
    assert send() == Submission("uncertain", "timeout", 201)


@pytest.mark.parametrize("stage,error,expected", [
    ("connect", ConnectionRefusedError, Submission("temporary_failure", "connect")),
    ("connect", TimeoutError, Submission("temporary_failure", "connect")),
    ("connect", ssl.SSLCertVerificationError, Submission("permanent_failure", "tls")),
    ("request", TimeoutError, Submission("uncertain", "timeout")),
    ("request", OSError, Submission("uncertain", "transport")),
    ("getresponse", RemoteDisconnected, Submission("uncertain", "transport")),
    ("getresponse", TimeoutError, Submission("uncertain", "timeout")),
])
def test_transport_failures(wire, email_env, stage, error, expected, caplog, capsys):
    getattr(wire.return_value, stage).side_effect = error(email_env)
    assert send() == expected
    assert email_env not in caplog.text + str(capsys.readouterr())
    wire.return_value.close.assert_called_once()


@pytest.mark.parametrize("known", [True, False])
def test_events_query(wire, response, known):
    key = uuid4()
    client = BrevoClient(CONFIG["email"])
    wire.return_value.getresponse.return_value = response(200, {"events": []})
    assert client.events(key, ID if known else None, SENDER, RECIPIENT) == []
    method, path = wire.return_value.request.call_args.args
    url = urlsplit(path)
    assert method == "GET" and url.path == "/v3/smtp/statistics/events"
    expected = {"messageId": [ID]} if known else {"tags": [json.dumps([key.hex])]}
    assert parse_qs(url.query) == expected | {"limit": ["100"], "sort": ["desc"], "days": ["30"]}
    assert "@" not in path and RECIPIENT not in path and wire.return_value.request.call_args.kwargs["body"] is None


@pytest.mark.parametrize("change", [
    {"date": "bad"}, {"date": "2025-01-01"}, {"messageId": "<other@provider>"},
    {"email": "other@example.com"}, {"from": "other@example.com"}, {"tag": "wrong"},
    {"event": []}, {"messageId": None},
])
def test_unrelated_or_invalid_event(wire, response, change):
    event = {"messageId": ID, "email": RECIPIENT, "event": "delivered", "date": "2026-01-02T01:02:03Z"}
    wire.return_value.getresponse.return_value = response(200, {"events": [event | change]})
    with pytest.raises(RefreshError):
        BrevoClient(CONFIG["email"]).events(uuid4(), ID, SENDER, RECIPIENT)


def delivery(**changes):
    return {"event": "delivered", "messageId": ID, "email": RECIPIENT,
            "date": "2026-01-02T06:32:03.123+05:30"} | changes


@pytest.mark.parametrize("rewritten", [
    "sender@brevosend.com", "relay@5000001.BrevoSend.com", "sender@5000001.t-sender-sib.com",
])
def test_rewritten_sender_with_exact_id_and_recipient(wire, response, rewritten):
    row = delivery() | {"from": rewritten}
    wire.return_value.getresponse.return_value = response(200, {"events": [row]})
    when = datetime(2026, 1, 2, 1, 2, 3, 123000, tzinfo=timezone.utc)
    assert BrevoClient(CONFIG["email"]).events(uuid4(), ID, SENDER, RECIPIENT) == [
        DeliveryEvent(ID, "delivered", when)]


@pytest.mark.parametrize("sender", [
    "sender@notbrevosend.com", "sender@brevosend.com.example.org", "sender@.brevosend.com",
    "sender@bad..brevosend.com", "sender@bad@brevosend.com", "sender@brevosend.com\n", None, [],
])
def test_reject_invalid_or_lookalike_sender(wire, response, sender):
    row = delivery() | {"from": sender}
    wire.return_value.getresponse.return_value = response(200, {"events": [row]})
    with pytest.raises(RefreshError):
        BrevoClient(CONFIG["email"]).events(uuid4(), ID, SENDER, RECIPIENT)


def test_empty_tag_only_when_id_known(wire, response):
    key = uuid4()
    client = BrevoClient(CONFIG["email"])
    wire.return_value.getresponse.return_value = response(200, {"events": [delivery(tag="")]})
    with pytest.raises(RefreshError):
        client.events(key, None, SENDER, RECIPIENT)
    assert client.events(key, ID, SENDER, RECIPIENT)[0].provider_id == ID


def test_exact_operation_tag_recovers_unknown_id(wire, response):
    key = uuid4()
    client = BrevoClient(CONFIG["email"])
    row = delivery() | {"from": "sender@5000001.brevosend.com"}
    for evidence in ({"tag": key.hex}, {"tag": json.dumps([key.hex])}, {"tag": [key.hex]},
                     {"tags": [key.hex]}, {"tag": key.hex, "tags": [key.hex]}):
        wire.return_value.getresponse.return_value = response(200, {"events": [row | evidence]})
        assert client.events(key, None, SENDER, RECIPIENT)[0].provider_id == ID

    # Learning an ID on the first row must never waive the tag on later rows.
    rows = [row | {"tag": key.hex}, row]
    wire.return_value.getresponse.return_value = response(200, {"events": rows})
    with pytest.raises(RefreshError, match="operation tag"):
        client.events(key, None, SENDER, RECIPIENT)


@pytest.mark.parametrize("known", [True, False])
def test_reject_entire_report_on_conflicting_evidence(wire, response, known):
    key = uuid4()
    row = delivery(tag=key.hex) | {"from": "sender@5000001.brevosend.com"}
    client = BrevoClient(CONFIG["email"])
    for change in (
        {"from": "sender@5000002.brevosend.com"},
        {"email": RECIPIENT.upper()}, {"email": RECIPIENT + " "},
        {"messageId": ID.upper()}, {"messageId": ID[1:-1]}, {"messageIds": [ID, "<other@host>"]},
        {"message-id": "<other@host>"}, {"messageId": "<other@host>", "event": "opened"},
        {"tag": key.hex + "-extra"}, {"tag": json.dumps([key.hex, "other"])},
        {"tags": ["other"]}, {"tags": [key.hex, "other"]}, {"tags": [key.hex, key.hex]},
        {"tag": None}, {"tag": [], "tags": [key.hex]},
    ):
        wire.return_value.getresponse.return_value = response(200, {"events": [row, row | change]})
        with pytest.raises(RefreshError):
            client.events(key, ID if known else None, SENDER, RECIPIENT)


@pytest.mark.parametrize("report", [
    {"unexpected": []}, {"events": None}, {"events": [None]},
    b'{"events":[{"messageId":"<a@one>","messageId":"<b@two>"}]}',
])
def test_malformed_event_report(wire, response, report):
    wire.return_value.getresponse.return_value = response(200, report)
    with pytest.raises(RefreshError, match="report"):
        BrevoClient(CONFIG["email"]).events(uuid4(), ID, SENDER, RECIPIENT)
