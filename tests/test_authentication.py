"""Real, isolated PostgreSQL, controlled time and offline verification mail."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
from secrets import token_urlsafe
from threading import Barrier, Event

from psycopg import sql
import pytest

from authentication import Authentication, canonical_email, code_digest, secret_key
from email_config import EmailConfigurationError
from email_service import Submission
from server import CONFIG, validate_config
from sessions import RequestError, token_hash

EMAIL = "first@example.com"


def browser():
    return token_urlsafe(32), token_urlsafe(32)


def count(app, table):
    with app.connect() as conn:
        return conn.execute(sql.SQL("SELECT count(*) AS n FROM {}").format(sql.Identifier(table))).fetchone()["n"]


def race(*operations):
    ready = Barrier(len(operations))

    def run(operation):
        ready.wait(10)
        try:
            return operation()
        except RequestError as error:
            return error.status

    with ThreadPoolExecutor(len(operations)) as pool:
        return [future.result(timeout=20) for future in [pool.submit(run, op) for op in operations]]


@pytest.mark.parametrize("change", [
    {"code_lifetime_seconds": True}, {"code_lifetime_seconds": 61}, {"code_lifetime_seconds": 86401},
    {"resend_cooldown_seconds": 0}, {"resend_cooldown_seconds": 3601}, {"unknown": 1},
    {"max_attempts": 11}, {"max_attempts": 0}, {"browser_requests_per_hour": 101},
    {"email_requests_per_hour": 0}, {"app_requests_per_hour": 1001},
    {"absolute_seconds": 3600}, {"inactivity_seconds": "0"},
])
def test_auth_config(change):
    config = deepcopy(CONFIG)
    config["auth"].update(change)
    with pytest.raises(RuntimeError):
        validate_config(config)


@pytest.mark.parametrize("key", [None, "", "a" * 64, "short", " " + "b" * 63])
def test_secret_required(monkeypatch, key):
    if key is None:
        monkeypatch.delenv("APP_SECRET_KEY")
    else:
        monkeypatch.setenv("APP_SECRET_KEY", key)
    with pytest.raises(RuntimeError, match="APP_SECRET_KEY"):
        secret_key()


@pytest.mark.parametrize("email", [" first@example.com", "a@b.c\n", "a..b@test.com",
                                   "first@exämple.com", "K@example.com", 4, None])
def test_ascii_address(email):
    with pytest.raises(RequestError):
        canonical_email(email)


def test_verified_ids_returning_aliases_and_hmac(app, mail, clock, monkeypatch, capsys, caplog):
    cookies = browser()
    monkeypatch.setattr("authentication.secrets.randbelow", lambda n: 19)
    result = app.auth.request(EMAIL.upper(), *cookies)
    assert count(app, "customers") == 0
    code = mail[EMAIL]
    assert code == "000019"
    with app.connect() as conn:
        row = conn.execute("SELECT * FROM verification_challenges").fetchone()
        assert row["code_digest"] == code_digest(secret_key(), row["id"], EMAIL, code)
        assert row["code_digest"] != sha256(code.encode()).digest()
        assert row["code_digest"] != code_digest(secret_key(), row["id"], "other@example.com", code)
        assert row["browser_hash"] == token_hash(cookies[0])
        assert row["binding_hash"] == token_hash(cookies[1])
        for table in ("verification_challenges", "email_messages", "email_delivery_attempts"):
            saved = conn.execute(sql.SQL("SELECT * FROM {}").format(sql.Identifier(table))).fetchall()
            assert all(code != value for record in saved for value in record.values())
            assert all(token not in str(saved) for token in cookies)
    assert code not in str((result, app.auth.pending(*cookies), capsys.readouterr(), caplog.text))
    first = Authentication(app).verify(EMAIL, code, *cookies).token
    assert first not in cookies and app.history(first)["customer_id"] == 1001
    with pytest.raises(RequestError):
        app.auth.verify(EMAIL, code, *cookies)
    for email, expected in [(EMAIL, 1001), ("first+x@example.com", 1002), ("f.irst@example.com", 1003)]:
        clock.advance(60)
        cookies = browser()
        app.auth.request(email, *cookies)
        token = app.auth.verify(email.upper(), mail[email], *cookies).token
        assert token != first and app.history(token)["customer_id"] == expected
    assert count(app, "customers") == 3


def test_attempts_expiration_and_supersession(app, mail, clock):
    cookies = browser()
    app.auth.request(EMAIL, *cookies)
    first = mail[EMAIL]
    clock.advance(59.999)
    with pytest.raises(RequestError) as denied:
        Authentication(app).request(EMAIL.upper(), *browser())
    assert denied.value.status == 429
    clock.advance(0.001)
    app.auth.request(EMAIL, *cookies)
    second = mail[EMAIL]
    assert first != second
    for binding in (browser(), (cookies[0], token_urlsafe(32)), (token_urlsafe(32), cookies[1])):
        with pytest.raises(RequestError):
            app.auth.verify(EMAIL, second, *binding)
    for invalid in (123456, "", "1234567", "１２３４５６", "1" * 5):
        with pytest.raises(RequestError):
            app.auth.verify(EMAIL, invalid, *cookies)
    for attempt in range(1, 6):
        with pytest.raises(RequestError):
            Authentication(app).verify(EMAIL, first, *cookies)
        with app.connect() as conn:
            rows = conn.execute("SELECT * FROM verification_challenges ORDER BY created_at").fetchall()
            assert rows[0]["invalidated_at"] and rows[0]["operation_id"] != rows[1]["operation_id"]
            assert rows[1]["failed_attempts"] == attempt
            assert bool(rows[1]["invalidated_at"]) == (attempt == 5)
    with pytest.raises(RequestError):
        app.auth.verify(EMAIL, second, *cookies)
    clock.advance(60)
    app.auth.request(EMAIL, *cookies)
    clock.advance(600)
    with pytest.raises(RequestError):
        app.auth.verify(EMAIL, mail[EMAIL], *cookies)
    assert count(app, "customers") == count(app, "customer_sessions") == 0


def test_rolling_limits_persist_and_precede_email(app, mail, clock):
    cookies = browser()
    for _ in range(5):
        app.auth.request(EMAIL, *cookies)
        clock.advance(60)
    auth = Authentication(app)
    with pytest.raises(RequestError) as limited:
        auth.request(EMAIL.upper(), *browser())
    assert limited.value.status == 429
    auth.settings["browser_requests_per_hour"] = 5
    with pytest.raises(RequestError) as limited:
        auth.request("new@example.com", cookies[0], token_urlsafe(32))
    assert limited.value.status == 429
    auth.settings["app_requests_per_hour"] = 5
    with pytest.raises(RequestError) as limited:
        auth.request("other@example.com", *browser())
    assert limited.value.status == 429
    assert count(app, "email_messages") == count(app, "verification_challenges") == 5
    clock.advance(3300)
    auth.request(EMAIL, *cookies)
    assert count(app, "email_messages") == 6


def test_concurrent_requests_and_single_use(app, mail):
    cookies = browser()
    request = lambda: app.auth.request(EMAIL, *cookies)
    assert race(request, request).count(429) == 1
    assert count(app, "email_messages") == 1
    verify = lambda: app.auth.verify(EMAIL, mail[EMAIL], *cookies)
    assert race(verify, verify).count(400) == 1
    assert count(app, "customers") == count(app, "customer_sessions") == 1


def test_concurrent_registration(app, mail, clock):
    a, b = browser(), browser()
    app.auth.request(EMAIL, *a)
    first = mail[EMAIL]
    clock.advance(60)
    app.auth.request(EMAIL.upper(), *b)
    tokens = race(lambda: app.auth.verify(EMAIL, first, *a).token,
                  lambda: app.auth.verify(EMAIL, mail[EMAIL], *b).token)
    assert tokens[0] != tokens[1]
    assert {app.history(token)["customer_id"] for token in tokens} == {1001}
    assert count(app, "customers") == 1 and count(app, "customer_sessions") == 2


def test_absolute_session_cap(app, token, clock):
    for _ in range(7):
        clock.advance(86399)
        app.diagnostic(token)
    clock.advance(7)
    for action in (app.history, app.diagnostic):
        with pytest.raises(RequestError) as denied:
            action(token)
        assert denied.value.status == 401


@pytest.mark.parametrize("missing", ["BREVO_API_KEY", "SENDER_EMAIL"])
def test_missing_mail_configuration(app, email_env, monkeypatch, missing):
    monkeypatch.delenv(missing)
    with pytest.raises(EmailConfigurationError):
        app.auth.request(EMAIL, *browser())
    assert count(app, "email_messages") == count(app, "verification_challenges") == 0


@pytest.mark.parametrize("outcome,category,attempts", [
    ("permanent_failure", "rejected", 1), ("temporary_failure", "connect", 3),
    ("uncertain", "timeout", 1),
])
def test_delivery_eligibility(app, email_env, clock, monkeypatch, outcome, category, attempts):
    cookies = browser()
    seen = []

    def send(client, operation, sender, recipient, email):
        seen.append(operation)
        return Submission(outcome, category)

    monkeypatch.setattr("brevo.BrevoClient.send", send)
    monkeypatch.setattr("authentication.secrets.randbelow", lambda n: 33)
    monkeypatch.setattr("email_service.time.sleep", clock.advance)
    if outcome == "uncertain":
        assert app.auth.request(EMAIL, *cookies)["uncertain"]
        assert Authentication(app).verify(EMAIL, "000033", *cookies)
    else:
        with pytest.raises(RequestError) as failure:
            app.auth.request(EMAIL, *cookies)
        assert failure.value.status == 503
        with pytest.raises(RequestError):
            app.auth.verify(EMAIL, "000033", *cookies)
        assert count(app, "customers") == 0
    assert len(seen) == attempts and len(set(seen)) == 1
    with app.connect() as conn:
        row = conn.execute("SELECT created_at, expires_at FROM verification_challenges").fetchone()
        assert (row["expires_at"] - row["created_at"]).total_seconds() == 600


@pytest.mark.parametrize("interrupt", [False, True])
def test_verification_during_submit_and_recovery(app, email_env, monkeypatch, interrupt):
    cookies = browser()
    held, release = Event(), Event()

    def send(client, operation, sender, recipient, email):
        held.set()
        assert release.wait(15)
        if interrupt:
            raise InterruptedError
        return Submission("accepted", http_status=201, provider_id=f"<{operation}@example.com>")

    monkeypatch.setattr("brevo.BrevoClient.send", send)
    monkeypatch.setattr("authentication.secrets.randbelow", lambda n: 17)
    with ThreadPoolExecutor(1) as pool:
        work = pool.submit(app.auth.request, EMAIL, *cookies)
        try:
            assert held.wait(10)
            with app.connect() as conn:
                conn.execute("SELECT * FROM verification_challenges FOR UPDATE NOWAIT")
                assert conn.execute("SELECT pg_try_advisory_xact_lock(5, 1) AS ok").fetchone()["ok"]
            with pytest.raises(RequestError) as pending:
                app.auth.verify(EMAIL, "000017", *cookies)
            assert pending.value.status == 409
        finally:
            release.set()
        if interrupt:
            with pytest.raises(InterruptedError):
                work.result()
            with app.connect() as conn:
                conn.execute("""UPDATE email_messages SET created_at = created_at - interval '6 minutes',
                                updated_at = updated_at - interval '6 minutes'""")
                conn.execute("""UPDATE email_delivery_attempts SET started_at = started_at - interval '6 minutes'""")
        else:
            work.result()
    assert Authentication(app).verify(EMAIL, "000017", *cookies)
    assert count(app, "email_delivery_attempts") == 1


@pytest.mark.parametrize("stage", ["create", "claim", "status"])
def test_interrupted_submission_uses_only_committed_mail_state(app, mail, monkeypatch, stage):
    cookies = browser()

    def interrupted(*args):
        raise InterruptedError

    monkeypatch.setattr("authentication.secrets.randbelow", lambda n: 8)
    monkeypatch.setattr(app.auth.store, stage, interrupted)
    with pytest.raises(InterruptedError):
        app.auth.request(EMAIL, *cookies)
    restarted = Authentication(app)
    if stage == "status":
        assert restarted.verify(EMAIL, mail[EMAIL], *cookies).token
        assert count(app, "email_delivery_attempts") == 1
    else:
        assert not mail and not restarted.pending(*cookies)
        with pytest.raises(RequestError):
            restarted.verify(EMAIL, "000008", *cookies)
        assert count(app, "customers") == count(app, "email_delivery_attempts") == 0
    with pytest.raises(RequestError) as limited:
        restarted.request(EMAIL, *cookies)
    assert limited.value.status == 429


def test_late_provider_response_cannot_revive_superseded_code(app, mail, clock, monkeypatch):
    from brevo import BrevoClient

    original = BrevoClient.send
    held, release = Event(), Event()
    cookies = browser()

    def delayed(*args):
        result = original(*args)
        if not held.is_set():
            held.set()
            assert release.wait(15)
        return result

    monkeypatch.setattr(BrevoClient, "send", delayed)
    with ThreadPoolExecutor(1) as pool:
        older = pool.submit(app.auth.request, EMAIL, *cookies)
        try:
            assert held.wait(10)
            first = mail[EMAIL]
            clock.advance(60)
            app.auth.request(EMAIL, *cookies)
        finally:
            release.set()
        with pytest.raises(RequestError) as rejected:
            older.result()
        assert rejected.value.status == 409
    with pytest.raises(RequestError):
        app.auth.verify(EMAIL, first, *cookies)
    assert app.auth.verify(EMAIL, mail[EMAIL], *cookies).token
