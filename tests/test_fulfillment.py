"""Offline Stripe and Brevo with a disposable database schema and storage."""

from base64 import b64decode
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest

from email_service import Submission
from fake_stripe import purchase, event, confirm
from fulfillment import Fulfillment
from test_admin import send as admin_action
from test_authentication import race
from test_email_service import age_claim
from test_http import serve, Client, product_headers
from test_lifecycle import linked, restart
from test_payments import post_event


def jobs(app):
    with app.connect() as conn:
        return conn.execute("""
            SELECT q.*, m.status, m.attempt_count FROM purchase_fulfillment q
            LEFT JOIN email_messages m USING(operation_id) ORDER BY payment_id, audience DESC
        """).fetchall()


def test_catalog_change_between_upload_and_checkout(app, mail, stripe_sessions, monkeypatch, clock):
    """Follow the same historical purchase through checkout, restart and both receipts."""
    monkeypatch.setenv("LOCAL_ADMIN_ENABLED", "1")
    monkeypatch.setattr(Client, "mail", mail, raising=False)
    owner = "returning@example.com"
    with serve(app) as client:
        product = next(p for c in client.request("/api/catalog")["categories"]
                       for p in c["products"] if p["code"] == "security")
        client.sign_in(owner)
        headers = product_headers()
        assert client.post("/api/diagnostic", headers=headers)
        uploaded = client.post("/api/upload", headers=headers | {"Idempotency-Key": str(uuid4())},
                               body=Path("samples/security-v1.json").read_bytes())
        report = uploaded["report_id"]
        path = "/api/reports/" + report
        admin_action(Client(client.port), "update_product", code="security", name="New title",
                     description="Withdrawn", price_minor=1299, active=False)
        client.post("/api/diagnostic", 409, headers=headers)
        client.post(path + "/checkout", headers={"Idempotency-Key": str(uuid4())})
        _, params = stripe_sessions.requests[0]
        price = params["line_items"][0]["price_data"]
        assert price["unit_amount"] == product["price_minor"] == 5000
        assert price["product_data"]["name"] == product["name"]
        client.post(path + "/download", 403)
        delivery = event(stripe_sessions.paid(report))
        post_event(client, delivery)
        repair = client.post(path + "/download")

    monkeypatch.delenv("LOCAL_ADMIN_ENABLED")
    clock.advance(app.config["auth"]["resend_cooldown_seconds"] + 1)
    recovered = restart(app)
    with serve(recovered) as client:
        client.request("/api/admin", 404)
        post_event(client, delivery)
        client.sign_in(owner)
        assert client.post(path + "/download") == repair

    receipts = []

    def capture(client, key, sender, recipient, message):
        receipts.append(message)
        return Submission("accepted", http_status=201, provider_id=f"<{key}@example.com>")

    monkeypatch.setattr("brevo.BrevoClient.send", capture)
    worker = Fulfillment(recovered)
    assert worker.run_once() and worker.run_once()
    assert not Fulfillment(restart(recovered)).run_once()
    assert sorted(m.kind for m in receipts) == ["purchase_administrator", "purchase_customer"]
    for message in receipts:
        assert product["name"] + " (version 1)" in message.text
        assert "USD 50.00" in message.text
        with ZipFile(BytesIO(message.attachment[1])) as archive:
            assert archive.read(f"repair-{report}.sql") == repair


def test_receipts_after_duplicate_events_and_restart(app, token, report, stripe_sessions, wire, response):
    second = app.upload(token, uuid4(), Path("samples/security-v1.json").read_bytes(),
                        ("security", 1))["report_id"]
    expected = {}
    for ref in (report, second):
        app.checkout(token, ref, uuid4())
        notification = event(stripe_sessions.paid(ref))
        for _ in range(2):
            app.payments.webhook(*notification)
        expected[ref] = app.download(token, ref)
    assert expected[report] != expected[second]
    with app.connect() as conn:
        owner = conn.execute("SELECT email FROM customers").fetchone()["email"]
    conn = wire.return_value
    conn.getresponse.side_effect = [response(201, {"messageId": f"<{i}@example.com>"}) for i in range(4)]
    worker = Fulfillment(restart(app))
    for _ in range(4):
        assert worker.run_once()
    assert not Fulfillment(restart(app)).run_once()
    assert [j["status"] for j in jobs(app)] == ["accepted"] * 4
    seen = set()
    for call in conn.request.call_args_list:
        payload = json.loads(call.kwargs["body"])
        target, = payload["to"]
        recipient = target["email"]
        body = payload["htmlContent"]
        ref, = [ref for ref in expected if ref in body]
        seen.add((recipient, ref))
        assert owner in body and "Customer #1001" in body and "USD 50.00" in body and "2026-01-01" in body
        assert app.summary(token, ref)["product_name"] in body
        assert ("six-digit" in body) == (recipient == owner)
        attachment, = payload["attachment"]
        assert attachment["name"] == f"repair-{ref}.zip"
        with ZipFile(BytesIO(b64decode(attachment["content"]))) as archive:
            assert archive.namelist() == [f"repair-{ref}.sql"]
            assert archive.read(archive.namelist()[0]) == expected[ref]
    assert seen == {(address, ref) for address in (owner, "admin@example.com") for ref in expected}


def test_independent_concurrent_claims(app, token, report, email_env, monkeypatch):
    purchase(app, token, report, uuid4())
    sent = []

    def send(client, key, sender, recipient, message):
        with app.connect() as conn:
            assert conn.execute("SELECT status FROM email_messages WHERE operation_id=%s FOR UPDATE NOWAIT",
                                (key,)).fetchone()["status"] == "submitting"
        sent.append(key)
        return Submission("accepted", http_status=201, provider_id=f"<{key}@example.com>")

    monkeypatch.setattr("brevo.BrevoClient.send", send)
    worker = Fulfillment(app)
    race(*[worker.run_once for _ in range(6)])
    assert len(sent) == len(set(sent)) == 2
    assert not worker.run_once()


def test_retry_after_restart_and_uncertain_admin(app, token, report, email_env, monkeypatch):
    purchase(app, token, report, uuid4())
    app.config["email"]["retry_delays_seconds"] = [1, 2]
    outcomes = iter([Submission("temporary_failure", "connect"), Submission("uncertain", "timeout"),
                     Submission("temporary_failure", "connect"), Submission("temporary_failure", "connect")])
    monkeypatch.setattr("brevo.BrevoClient.send", lambda *args: next(outcomes))
    worker = Fulfillment(app)
    assert worker.run_once() and worker.run_once()
    assert app.download(token, report)
    assert [j["status"] for j in jobs(app)] == ["temporary_failure", "uncertain"]
    worker = Fulfillment(restart(app))
    import time
    for delay in (1, 2):
        time.sleep(delay)
        assert worker.run_once()
    assert not worker.run_once()
    assert [j["attempt_count"] for j in jobs(app)] == [3, 1]


def test_invalid_admin_and_interrupted_customer(app, token, report, email_env, monkeypatch):
    purchase(app, token, report, uuid4())
    monkeypatch.setenv("ADMIN_EMAIL", "invalid")
    worker = Fulfillment(app)

    def interrupt(*args):
        raise TimeoutError

    monkeypatch.setattr("brevo.BrevoClient.send", interrupt)
    with pytest.raises(TimeoutError):
        worker.run_once()
    assert worker.run_once()
    assert jobs(app)[1]["blocked_by"] == "configuration"
    assert not Fulfillment(restart(app)).run_once()
    assert jobs(app)[0]["status"] == "submitting"
    age_claim(worker.store)
    assert worker.run_once()
    assert jobs(app)[0]["status"] == "uncertain"
    assert not worker.run_once()
    assert app.download(token, report)


def test_no_mail_for_expired_or_open_checkout(app, token, report, stripe_sessions, clock):
    worker = Fulfillment(app)
    assert not worker.run_once()
    app.checkout(token, report, uuid4())
    assert not jobs(app)
    obj, = stripe_sessions.objects.values()
    obj.update(status="expired", url=None)
    clock.advance(2000)
    app.payments.run_once()
    app.maintenance.run_once()
    assert not jobs(app) and not worker.run_once()
    assert not app.history(token)["reports"][0]["purchasable"]


def test_changed_repair_is_never_sent(app, token, report, email_env):
    purchase(app, token, report, uuid4())
    app.storage.path(linked(app)["repair"]).write_bytes(b"wrong")
    worker = Fulfillment(app)
    assert worker.run_once() and worker.run_once()
    assert [j["blocked_by"] for j in jobs(app)] == ["repair", "repair"]
    assert app.results(token, report, explicit=True)


def test_recovery_new_browser_two_products(app, sample, clock, mail, monkeypatch):
    monkeypatch.setattr(Client, "mail", mail, raising=False)
    owner = "owner@example.com"
    with serve(app) as client:
        client.request("/api/account", 401)
        client.sign_in(owner)
        assert client.request("/api/account") == {"customer_id": 1001, "email": owner}
        paths = [client.upload(sample)]
        headers = product_headers() | {"Idempotency-Key": str(uuid4())}
        paths.append("/api/reports/" + client.post("/api/upload", headers=headers,
                     body=Path("samples/security-v1.json").read_bytes())["report_id"])
        for path in paths:
            client.post(path + "/checkout", headers={"Idempotency-Key": str(uuid4())})
            confirm(app, path)
        downloads = [client.post(path + "/download") for path in paths]
        expired = client.upload(sample)
    clock.advance(61)
    with serve(restart(app)) as client:
        client.sign_in(owner)
        assert len(client.request("/api/status")["reports"]) == 3
        assert [client.post(path + "/download") for path in paths] == downloads
        client.post(expired + "/results", 403)
        client.post(expired + "/download", 403)
        other = Client(client.port)
        other.sign_in()
        assert not other.request("/api/status")["reports"]
        for path in paths:
            other.post(path + "/results", 404)
            other.post(path + "/download", 404)
