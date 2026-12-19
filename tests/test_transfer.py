"""Verify the transition of legacy reports, including interrupted and contested claims."""

from concurrent.futures import ThreadPoolExecutor
import json
from uuid import uuid4
from hashlib import sha256

import psycopg
import pytest

import sessions
from fake_stripe import confirm
from sessions import RequestError
from test_authentication import EMAIL, browser, count, race
from test_concurrency import wait_for_blocked
from test_http import serve
from test_migrations import insert_purchase


def legacy(app, sample, *, paid=True, token=None):
    with app.connect() as conn:
        token = token or sessions.create_guest(conn)
        report = insert_purchase(conn, sample, guest_token=token, paid=paid, storage=app.storage)
    return token, report


def snapshot(app):
    with app.connect() as conn:
        reports = conn.execute("SELECT * FROM reports ORDER BY id").fetchall()
        files = conn.execute("SELECT * FROM report_files ORDER BY id").fetchall()
        payments = conn.execute("SELECT * FROM payment_attempts ORDER BY id").fetchall()
    physical = {f["storage_key"]: app.storage.read(f) for f in files if f["state"] == "available"}
    return reports, files, payments, physical


def test_http_transfer_all_and_only_proven_reports(app, clock, sample, mail):
    guest, paid = legacy(app, sample)
    _, expired = legacy(app, sample, token=guest, paid=False)
    other, private = legacy(app, sample)
    clock.advance(60)
    app.maintenance.run_once()
    _, recent = legacy(app, sample, token=guest, paid=False)
    before, *artifacts = snapshot(app)
    with serve(app) as client:
        client.cookie = "guest=" + guest
        client.post("/api/auth/start", changed=True)
        client.post("/api/auth/request", body=json.dumps(dict(email=EMAIL)).encode())
        assert snapshot(app) == (before, *artifacts)
        clock.advance(3)
        client.post("/api/auth/verify", changed=True,
                    body=json.dumps(dict(email=EMAIL, code=mail[EMAIL])).encode())
        assert "guest=" not in client.cookie
        listing = client.request("/api/status")
        assert listing["customer_id"] == 1001
        assert {row["report_id"] for row in listing["reports"]} == {str(paid), str(expired), str(recent)}
        current, *after = snapshot(app)
        assert after == artifacts
        for old, new in zip(before, current):
            if old["public_id"] == private:
                assert new == old
            else:
                assert new == dict(old, customer_id=1001, guest_session_id=None,
                                   original_guest_id=old["guest_session_id"], transferred_at=clock.value)
        with app.connect() as conn:
            with pytest.raises(RequestError):
                sessions.owner(conn, guest)
            assert sessions.owner(conn, other)
        prefix = "/api/reports/"
        assert client.request(prefix + str(paid) + "/results")["issues"]
        assert client.post(prefix + str(paid) + "/download").startswith(b"-- Database Repair")
        key = next(r["upload_key"] for r in before if r["public_id"] == paid)
        replay = client.post("/api/upload", body=sample, headers={"Idempotency-Key": str(key)})
        assert replay["report_id"] == str(paid)
        client.post("/api/upload", 409, body=sample, headers={
            "Idempotency-Key": str(key), "X-Diagnostic-Product": "fragmentation", "X-Diagnostic-Version": "2"})
        client.request(prefix + str(private), 404)
        assert client.request(prefix + str(expired))["files"] == dict(upload="deleted", repair="deleted")
        client.post(prefix + str(expired) + "/results", 403)
        assert client.request(prefix + str(recent))["seconds_remaining"] == 57
        client.post(prefix + str(recent) + "/checkout", headers={"Idempotency-Key": str(uuid4())})
        confirm(app, recent)
        assert client.request(prefix + str(recent))["provider"] == "stripe"
        assert client.request(prefix + str(paid))["provider"] == "simulated"
        client.cookie = "guest=" + guest
        client.request(prefix + str(paid) + "/results", 401)


@pytest.mark.parametrize("reason", ["missing", "absent_at_request", "expired", "revoked", "swapped"])
def test_no_transfer_without_same_active_cookie(app, mail, sample, clock, reason):
    guest, report = legacy(app, sample)
    other, _ = legacy(app, sample)
    if reason == "expired":
        clock.advance(90 * 86400 - 1)
    cookies = browser()
    app.auth.request(EMAIL, *cookies, None if reason == "absent_at_request" else guest)
    if reason == "revoked":
        with app.connect() as conn:
            conn.execute("UPDATE guest_sessions SET revoked_at = %s", (clock.value,))
    clock.advance(1)
    attempted = {"missing": None, "swapped": other}.get(reason, guest)
    original = snapshot(app)
    login = app.auth.verify(EMAIL, mail[EMAIL], *cookies, attempted)
    assert not login.guest_revoked
    token = login.token
    assert not app.history(token)["reports"]
    with pytest.raises(RequestError) as denied:
        app.download(token, report)
    assert denied.value.status == 404
    assert snapshot(app) == original


def test_concurrent_guest_claims(app, sample, mail):
    guest, report = legacy(app, sample)
    legacy(app, sample, token=guest, paid=False)
    a, b = browser(), browser()
    other = "second@example.com"
    app.auth.request(EMAIL, *a, guest)
    app.auth.request(other, *b, guest)
    tokens = race(lambda: app.auth.verify(EMAIL, mail[EMAIL], *a, guest).token,
                  lambda: app.auth.verify(other, mail[other], *b, guest).token)
    assert sorted(len(app.history(t)["reports"]) for t in tokens) == [0, 2]
    assert count(app, "customers") == 2
    with app.connect() as conn:
        assert len(conn.execute("SELECT DISTINCT customer_id FROM reports").fetchall()) == 1


def test_transfer_rollback_retry_and_immutability(app, sample, mail, monkeypatch):
    guest, report = legacy(app, sample)
    cookies = browser()
    app.auth.request(EMAIL, *cookies, guest)
    before = snapshot(app)

    def fail(*args):
        raise psycopg.OperationalError

    with monkeypatch.context() as patch:
        patch.setattr(sessions, "issue", fail)
        with pytest.raises(psycopg.OperationalError):
            app.auth.verify(EMAIL, mail[EMAIL], *cookies, guest)
    assert count(app, "customers") == 0 and snapshot(app) == before
    with app.connect() as conn:
        assert sessions.owner(conn, guest)
    token = app.auth.verify(EMAIL, mail[EMAIL], *cookies, guest).token
    assert app.download(token, report)
    for statement in (
        "UPDATE reports SET guest_session_id = original_guest_id, customer_id = NULL",
        "UPDATE reports SET original_guest_id = NULL, transferred_at = NULL",
        "UPDATE reports SET customer_id = customer_id + 1",
        "UPDATE reports SET customer_id = NULL",
        "UPDATE reports SET unpaid_deadline = unpaid_deadline + interval '1 second'",
        "UPDATE reports SET result = result || '{\"extra\":true}'",
        "UPDATE reports SET paid_at = NULL",
    ):
        with pytest.raises(psycopg.errors.CheckViolation), app.connect() as conn:
            conn.execute(statement)


@pytest.mark.parametrize("expiry", ["guest", "code"])
def test_recheck_expiry_after_report_lock_wait(app, sample, mail, clock, expiry):
    guest, _ = legacy(app, sample)
    if expiry == "guest":
        clock.advance(90 * 86400 - 1)
    cookies = browser()
    app.auth.request(EMAIL, *cookies, guest)
    with ThreadPoolExecutor(1) as pool:
        with app.connect() as conn:
            conn.execute("SELECT id FROM reports FOR UPDATE")
            verify = pool.submit(app.auth.verify, EMAIL, mail[EMAIL], *cookies, guest)
            wait_for_blocked(conn, conn.info.backend_pid)
            clock.advance(1 if expiry == "guest" else 600)
        if expiry == "guest":
            assert not app.history(verify.result().token)["reports"]
        else:
            with pytest.raises(RequestError):
                verify.result()
            assert count(app, "customers") == 0
    with app.connect() as conn:
        assert conn.execute("SELECT guest_session_id FROM reports").fetchone()["guest_session_id"]
        assert not conn.execute("SELECT revoked_at FROM guest_sessions").fetchone()["revoked_at"]


def test_legacy_guest_digest_and_original_expiration(app, sample, clock):
    guest, _ = legacy(app, sample)
    with app.connect() as conn:
        row = conn.execute("SELECT * FROM guest_sessions").fetchone()
        assert row["expires_at"] == clock.value + sessions.LIFETIME
        assert row["token_hash"] == sha256(guest.encode()).digest()
        assert guest not in str(row)
        clock.advance(90 * 86400 - 0.001)
        assert sessions.owner(conn, guest) == row["id"]
        clock.advance(0.001)
        with pytest.raises(RequestError):
            sessions.owner(conn, guest)
        assert row == conn.execute("SELECT * FROM guest_sessions").fetchone()
