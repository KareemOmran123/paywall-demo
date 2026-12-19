"""Offline configuration, template and owner utility checks."""

from copy import deepcopy
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

import email_tool
from email_config import EmailConfigurationError, address, validate_email_settings
from email_templates import infrastructure_test, verification
from server import CONFIG, load_config, validate_config


def test_guest_config_needs_no_credentials():
    settings = load_config()
    validate_config(settings)
    with pytest.raises(EmailConfigurationError, match="BREVO_API_KEY"):
        email_tool.BrevoClient(settings["email"])
    del settings["email"]
    with pytest.raises(RuntimeError, match="email"):
        validate_config(settings)


@pytest.mark.parametrize("change", [
    {"sender_name": ""}, {"sender_name": " "}, {"sender_name": 3}, {"sender_name": "X\nBcc"},
    {"sender_name": "a" * 81}, {"timeout_seconds": 0}, {"timeout_seconds": 31},
    {"timeout_seconds": True}, {"max_attempts": 0}, {"max_attempts": 6}, {"max_attempts": "3"},
    {"retry_delays_seconds": [1]}, {"retry_delays_seconds": "12"}, {"retry_delays_seconds": [0, 1]},
    {"retry_delays_seconds": [1, True]}, {"retry_delays_seconds": [2, 2]},
    {"retry_delays_seconds": [3, 2]}, {"retry_delays_seconds": [1, 61]},
    {"max_retry_delay_seconds": 301}, {"max_retry_delay_seconds": 0}, {"event_days": 0},
    {"event_days": 91}, {"event_days": 1.5}, {"endpoint": "other"},
])
def test_email_config_rejected(change):
    settings = deepcopy(CONFIG)
    settings["email"].update(change)
    with pytest.raises(EmailConfigurationError):
        validate_config(settings)


def test_email_config_keys_and_bounds():
    settings = CONFIG["email"]
    for key in settings:
        with pytest.raises(EmailConfigurationError):
            validate_email_settings({k: v for k, v in settings.items() if k != key})
    validate_email_settings(dict(settings, max_attempts=1, retry_delays_seconds=[], event_days=1))
    validate_email_settings(dict(settings, max_attempts=5, timeout_seconds=30, event_days=90,
                                 retry_delays_seconds=[1, 2, 3, 300], max_retry_delay_seconds=300))


@pytest.mark.parametrize("bad", [
    None, 1, "", "abc", "a@localhost", "a@.example", "a@b-.org", "a@-b.org", ".a@b.org",
    "x..y@b.org", "a@b.org\n", "a@b.org\r\nBcc: other@example.com", "a@b.org,other@example.com",
    "A <a@b.org>", "a@b.\x00org", "a" * 65 + "@b.org", "a@" + "b" * 64 + ".org",
])
def test_one_validated_mailbox(bad):
    with pytest.raises(EmailConfigurationError):
        address(bad)
    assert address("Test+1@EXAMPLE.COM") == "Test+1@example.com"


@pytest.mark.parametrize("name,value", [
    ("BREVO_API_KEY", None), ("BREVO_API_KEY", " \n"), ("BREVO_API_KEY", "x\r\ny"),
    ("SENDER_EMAIL", None), ("SENDER_EMAIL", "bad"), ("ADMIN_EMAIL", None),
    ("ADMIN_EMAIL", "test@example.com\ncc"),
])
def test_check_private_inputs(email_env, name, value, monkeypatch, capsys):
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    assert email_tool.main(["check"]) == 1
    output = capsys.readouterr().out
    assert name in output and email_env not in output and "@" not in output


def test_templates():
    demo = infrastructure_test()
    assert "No action" in demo.text and "No action" in demo.html
    assert "Database Paywall Demo" in demo.subject and "code" not in demo.text
    item = verification("012345", 1, display_name='<A & "B">')
    assert '<A & "B">' in item.text
    assert "&lt;A &amp; &quot;B&quot;&gt;" in item.html and "<A" not in item.html
    for body in (item.text, item.html):
        assert "012345" in body and "1 minute." in body and "Database Paywall Demo" in body
    assert "012345" not in repr(item) and "012345" not in item.subject


@pytest.mark.parametrize("code,minutes", [
    ("12345", 5), ("1234567", 5), ("１２３４５６", 5), ("123456\n", 5), (123456, 5),
    ("12345x", 5), ("123456", 0), ("123456", True), ("123456", "5"), ("123456", 1441),
])
def test_bad_verification(code, minutes):
    with pytest.raises(ValueError):
        verification(code, minutes)
    with pytest.raises(ValueError):
        verification("012345", 5, display_name="a\nb")


def test_owner_check_and_id(wire, email_env, monkeypatch, capsys):
    store = Mock()
    monkeypatch.setattr(email_tool, "EmailStore", store)
    assert email_tool.main(["check"]) == 0
    assert email_env not in capsys.readouterr().out
    assert email_tool.main(["new-id"]) == 0
    assert UUID(capsys.readouterr().out.strip()).version == 4
    store.assert_not_called()
    wire.assert_not_called()


def test_no_accidental_send(wire, monkeypatch, capsys):
    store = Mock()
    monkeypatch.setattr(email_tool, "EmailStore", store)
    key = str(uuid4())
    for args in ([], ["send-test"], ["send-test", key], ["send-test", "bad", "--confirm"],
                 ["send-test", key, "--confirm", "other@example.com"]):
        assert email_tool.main(args) != 0
    for interactive, answer in ((False, "SEND"), (True, "no")):
        monkeypatch.setattr("sys.stdin.isatty", lambda: interactive)
        monkeypatch.setattr("builtins.input", lambda prompt: answer)
        assert email_tool.main(["send-test", key, "--confirm"]) != 0
    store.assert_not_called()
    wire.assert_not_called()
    assert "@" not in capsys.readouterr().out


def test_refresh_errors_distinguish_lookup_from_validation(wire, response, email_env, monkeypatch,
                                                          capsys, caplog):
    key = uuid4()
    store = Mock()
    identifier = "<mail.1@relay.example.com>"
    store.status.return_value = {"status": "accepted", "provider_id": identifier,
                                 "sender": "sender@example.com", "recipient": "admin@example.com"}
    monkeypatch.setattr(email_tool, "EmailStore", lambda **kwargs: store)
    private = email_env + " private provider text"
    event = {"messageId": identifier, "email": "other@example.com", "tag": key.hex,
             "event": "delivered", "date": "2026-01-02T01:02:03Z", "reason": private}
    for reply, expected in [
        (response(401, {"message": private}), "Provider lookup failed (HTTP 401)"),
        (TimeoutError(private), "Provider lookup failed"),
        (response(200, b"invalid"), "Event validation failed"),
        (response(200, {"events": [event]}), "Event validation failed (recipient)"),
    ]:
        wire.return_value.getresponse.side_effect = [reply]
        assert email_tool.main(["refresh", str(key)]) == 1
        out, err = capsys.readouterr()
        assert expected in out and "Do not resend" in out
        assert all(value not in out + err + caplog.text for value in (
            "@", email_env, key.hex, str(key), "private provider text", "Traceback"))
    store.reconcile.assert_not_called()
    assert [c.args[0] for c in wire.return_value.request.call_args_list] == ["GET"] * 4
