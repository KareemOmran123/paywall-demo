"""Stripe outcomes under real PostgreSQL locks, temporary storage and mocked SDK calls."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4
import json
import os

import psycopg
import pytest

import catalog
from conftest import customer_token
from fake_stripe import confirm, event, signed
from sessions import RequestError
from test_concurrency import concurrent
from test_http import Client, serve, session_time
from test_lifecycle import linked, restart


def attempts(app):
    with app.connect() as conn:
        return conn.execute("SELECT * FROM payment_attempts ORDER BY id").fetchall()


def ledger(app):
    with app.connect() as conn:
        return conn.execute("SELECT * FROM payment_events ORDER BY received_at,event_id").fetchall()


@pytest.fixture
def opened(app, report, token, stripe_sessions):
    key = uuid4()
    url = app.checkout(token, report, key)["url"]
    obj, = stripe_sessions.objects.values()
    assert url == obj["url"]
    return key, obj


def test_committed_before_network_and_original_terms(app, report, token, stripe_sessions, monkeypatch):
    with app.connect() as conn:
        catalog.update_product(conn, "fragmentation", "Changed", "New price", 7321, True)
    create = stripe_sessions.create

    def inspect(params, options):
        with app.connect() as conn:
            assert conn.execute("SELECT * FROM reports FOR UPDATE NOWAIT").fetchone()["paid_at"] is None
            row = conn.execute("SELECT * FROM payment_attempts FOR UPDATE NOWAIT").fetchone()
            assert row["status"] == "pending" and row["external_checkout_id"] is None
            assert options["idempotency_key"] == str(row["stripe_key"])
        return create(params, options)

    monkeypatch.setattr(stripe_sessions, "create", inspect)
    key = uuid4()
    first = app.checkout(token, report, key)
    for retry in (key, uuid4()):
        assert first == app.checkout(token, report, retry)
    (_, params), = stripe_sessions.requests
    assert params["line_items"] == [{"quantity": 1, "price_data": {
        "unit_amount": 5000, "currency": "usd", "product_data": {"name": "Index Fragmentation Analysis"}}}]
    assert params["mode"] == "payment" and params["allowed_payment_method_types"] == ["card"]
    assert "payment_method_types" not in params
    assert params["customer_email"].endswith("@example.com")
    assert params["metadata"]["report_id"] == report and params["metadata"]["customer_id"] == "1001"
    assert params["success_url"] == f"http://127.0.0.1:8000/checkout-return#success/{report}"
    assert params["cancel_url"] == f"http://127.0.0.1:8000/checkout-return#cancel/{report}/{key}"
    row, = attempts(app)
    assert (row["checkout_expires_at"] - row["created_at"]).total_seconds() == 1920
    assert row["livemode"] is False


def test_no_configuration_no_fallback(app, token, report):
    app.payments.provider = None
    with pytest.raises(RequestError) as exc:
        app.checkout(token, report, uuid4())
    assert exc.value.status == 503
    assert not attempts(app) and not app.summary(token, report)["paid"]


@pytest.mark.parametrize("late", [61, 121, 86401])
def test_lost_create_reply_recovers_after_restart(app, report, token, clock, stripe_sessions,
                                                 monkeypatch, late):
    create = stripe_sessions.create

    def lose(*args, **kwargs):
        create(*args, **kwargs)
        raise TimeoutError("private")

    with monkeypatch.context() as patch:
        patch.setattr(stripe_sessions, "create", lose)
        with pytest.raises(RequestError) as exc:
            app.checkout(token, report, uuid4())
    assert exc.value.status == 503 and "private" not in str(exc.value)
    assert app.summary(token, report)["payment_status"] == "uncertain"
    clock.advance(late)
    service = restart(app)
    assert all(service.storage.read(f) for f in linked(app).values())
    stripe_sessions.paid(report)
    service.payments.run_once()
    row, = attempts(app)
    assert row["status"] == "succeeded" and row["external_checkout_id"] in stripe_sessions.objects
    assert len(stripe_sessions.objects) == 1
    assert len(stripe_sessions.requests) == (1 if late >= 120 else 2)
    assert all(key == str(row["stripe_key"]) for key, _ in stripe_sessions.requests)


def test_crash_before_provider_request(app, report, token, clock, monkeypatch, stripe_sessions):
    with monkeypatch.context() as scope:
        scope.setattr(app.payments, "reconcile", lambda *args: (_ for _ in ()).throw(InterruptedError()))
        with pytest.raises(InterruptedError):
            app.checkout(token, report, uuid4())
    assert attempts(app)[0]["status"] == "pending" and not stripe_sessions.requests
    clock.advance(25)
    service = restart(app)
    service.payments.run_once()
    assert service.summary(token, report)["payment_status"] == "open"
    assert service.checkout(token, report, uuid4())["url"] and len(stripe_sessions.objects) == 1


def test_late_payment_and_independent_cleanup(app, token, report, clock, sample, stripe_sessions):
    other = app.upload(token, uuid4(), sample)["report_id"]
    clock.advance(59.999)
    app.checkout(token, report, uuid4())
    activity = session_time(app)
    clock.advance(61)
    service = restart(app)
    history = {r["report_id"]: r for r in service.history(token)["reports"]}
    assert history[report]["reserved"] and not history[report]["purchasable"]
    assert set(history[report]["files"].values()) == {"available"}
    assert set(history[other]["files"].values()) == {"deleted"}
    assert not history[report]["seconds_remaining"]
    stripe_sessions.paid(report)
    service.payments.run_once()
    assert service.summary(token, report)["paid"]
    assert session_time(app) == activity
    with app.connect() as conn:
        saved = conn.execute("SELECT * FROM reports WHERE public_id=%s", (report,)).fetchone()
        assert saved["paid_at"] > saved["unpaid_deadline"] > attempts(app)[0]["created_at"]
        assert not saved["cleanup_authorized_at"]
    clock.advance(5000)
    assert restart(service).download(token, report)
    with pytest.raises(RequestError):
        service.download(token, other)


def test_cancellation_confirmed_and_old_redirect_cannot_cancel_retry(app, token, report, opened,
                                                                   stripe_sessions):
    key, obj = opened
    other = customer_token(app)
    with pytest.raises(RequestError) as exc:
        app.cancel_checkout(other, report, key)
    assert exc.value.status == 404
    assert app.cancel_checkout(token, report, uuid4())["reserved"]
    assert not stripe_sessions.expirations
    result = app.cancel_checkout(token, report, key)
    assert result["payment_status"] == "cancelled" and result["purchasable"]
    assert obj["status"] == "expired" and len(stripe_sessions.lookups) == 3
    app.checkout(token, report, uuid4())
    assert app.cancel_checkout(token, report, key)["reserved"]
    assert len(stripe_sessions.expirations) == 1
    assert [r["status"] for r in attempts(app)] == ["cancelled", "pending"]


@pytest.mark.parametrize("paid", [True, False])
def test_ambiguous_cancellation_retains_files_until_terminal_state(app, token, report, opened,
                                                                 clock, stripe_sessions, monkeypatch, paid):
    key, obj = opened

    def timeout(*args, **kwargs):
        raise TimeoutError()

    clock.advance(61)
    with monkeypatch.context() as scope:
        scope.setattr(stripe_sessions, "expire", timeout)
        with pytest.raises(RequestError):
            app.cancel_checkout(token, report, key)
    app.maintenance.run_once()
    assert all(app.storage.read(f) for f in linked(app).values())
    assert app.summary(token, report)["payment_status"] == "cancelling"
    if paid:
        stripe_sessions.paid(report)
    clock.advance(11)
    service = restart(app)
    service.payments.run_once()
    service.maintenance.run_once()
    assert service.summary(token, report)["paid"] is paid
    assert all(app.storage.path(f).exists() == paid for f in linked(app).values())
    assert obj["status"] == ("complete" if paid else "expired")


def test_expiry_requires_provider_and_preserves_snapshot(app, token, report, opened, clock):
    _, obj = opened
    clock.advance(2000)
    with app.connect() as conn:
        original = conn.execute("SELECT result FROM reports").fetchone()
    app.payments.webhook(*event(obj, "checkout.session.expired"))
    assert app.summary(token, report)["reserved"]
    app.maintenance.run_once()
    assert all(app.storage.read(f) for f in linked(app).values())
    obj.update(status="expired", url=None)
    app.payments.webhook(*event(obj, "checkout.session.expired"))
    app.maintenance.run_once()
    assert attempts(app)[0]["status"] == "expired"
    assert not app.summary(token, report)["purchasable"]
    assert all(not app.storage.path(f).exists() for f in linked(app).values())
    with app.connect() as conn:
        assert conn.execute("SELECT result FROM reports").fetchone() == original


def failed_event(obj):
    return event(dict(id=obj["payment_intent"], object="payment_intent", amount=obj["amount_total"],
                      currency=obj["currency"], metadata=obj["metadata"], livemode=False),
                 "payment_intent.payment_failed")


def test_decline_retry_success_and_stale_events(app, token, report, opened, stripe_sessions, clock):
    key, obj = opened
    obj["payment_intent"] = "pi_" + uuid4().hex
    app.payments.webhook(*failed_event(obj))
    clock.advance(100)
    app.maintenance.run_once()
    preview = app.summary(token, report)
    assert preview["payment_issue"] == "card_failed" and preview["reserved"]
    assert app.checkout(token, report, key)["url"] == obj["url"]
    assert len(stripe_sessions.requests) == 1
    confirm(app, report)
    original = attempts(app)
    clock.advance(1)
    app.payments.webhook(*failed_event(obj))
    app.payments.webhook(*event(obj, "checkout.session.expired"))
    app.payments.webhook(*event(obj, "checkout.session.async_payment_failed"))
    assert attempts(app) == original and original[0]["status"] == "succeeded"
    assert len(ledger(app)) == 5
    assert app.download(token, report)


def test_completed_unpaid_still_locked(app, token, report, opened, clock, stripe_sessions):
    _, obj = opened
    obj.update(status="complete", url=None)
    app.payments.webhook(*event(obj))
    app.payments.webhook(*event(obj, "checkout.session.async_payment_failed"))
    clock.advance(75)
    app.maintenance.run_once()
    assert app.summary(token, report)["payment_status"] == "processing"
    for operation in (lambda: app.download(token, report), lambda: app.results(token, report, explicit=False)):
        with pytest.raises(RequestError) as exc:
            operation()
        assert exc.value.status == 403
    app.payments.webhook(*event(stripe_sessions.paid(report), "checkout.session.async_payment_succeeded"))
    assert app.download(token, report)


@pytest.mark.parametrize("field,value", [
    ("amount_total", 1), ("currency", "cad"), ("mode", "subscription"), ("livemode", True),
    ("id", "cs_test_mismatch"), ("client_reference_id", "wrong"), ("payment_intent", None),
    ("customer_id", "1002"), ("attempt_id", "2"), ("report_id", "wrong"), ("reference", "wrong"),
])
def test_mismatched_retrieval_never_grants_or_releases(app, token, report, opened, clock,
                                                       stripe_sessions, field, value):
    obj = stripe_sessions.paid(report)
    delivery = event(obj)
    if field in obj["metadata"]:
        obj["metadata"][field] = value
    else:
        obj[field] = value
    with pytest.raises(RequestError) as exc:
        app.payments.webhook(*delivery)
    assert exc.value.status == 503
    clock.advance(121)
    app.maintenance.run_once()
    preview = app.summary(token, report)
    assert preview["reserved"] and not preview["paid"] and preview["payment_issue"] == "mismatch"
    assert ledger(app)[0]["status"] == "retry"
    assert all(app.storage.read(f) for f in linked(app).values())


def test_signed_unknown_or_inconsistent_event_is_inert(app, token, report, opened, stripe_sessions):
    _, obj = opened
    before = attempts(app)
    for mutation in [{"id": "cs_test_unknown"}, {"metadata": {}}, {"currency": "eur"}, {"amount_total": 7}]:
        app.payments.webhook(*event(obj | mutation))
    assert attempts(app) == before and len(stripe_sessions.lookups) == 1
    assert len(ledger(app)) == 4 and all(r["status"] == "ignored" for r in ledger(app))
    assert not app.summary(token, report)["paid"]


def test_duplicate_and_concurrent_delivery(app, report, opened, token, stripe_sessions):
    delivery = event(stripe_sessions.paid(report))
    concurrent(lambda: app.payments.webhook(*delivery))
    first = ledger(app)
    saved = attempts(app)
    assert len(first) == 1 and first[0]["status"] == "processed"
    assert first[0]["attempt_id"] == saved[0]["id"]
    assert len(saved) == 1 and saved[0]["status"] == "succeeded"
    count = len(stripe_sessions.lookups)
    app.payments.webhook(*delivery)
    assert first == ledger(app) and saved == attempts(app) and len(stripe_sessions.lookups) == count
    assert app.summary(token, report)["paid"]


def test_loss_of_paid_artifact_preserves_payment(app, report, token, opened):
    app.storage.path(linked(app)["repair"]).unlink()
    confirm(app, report)
    row, = attempts(app)
    assert row["status"] == "succeeded" and row["issue"] == "file_unavailable"
    assert app.results(token, report, explicit=False)["issues"]
    with pytest.raises(RequestError) as exc:
        app.download(token, report)
    assert exc.value.status == 409 and linked(app)["repair"]["state"] == "missing"


def test_webhook_vs_cleanup_during_network(app, token, report, opened, stripe_sessions, clock, monkeypatch):
    arrived, release = Event(), Event()
    retrieve = stripe_sessions.retrieve

    def pause(identity):
        arrived.set()
        assert release.wait(10)
        return retrieve(identity)

    monkeypatch.setattr(stripe_sessions, "retrieve", pause)
    clock.advance(60)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(confirm, app, report)
        try:
            assert arrived.wait(10)
            assert not app.maintenance.authorize(attempts(app)[0]["report_id"])
            app.maintenance.run_once()
            assert all(app.storage.read(f) for f in linked(app).values())
        finally:
            release.set()
        future.result()
    assert app.summary(token, report)["paid"]


def test_database_guards(app, token, report, opened, sample, clock):
    other = app.upload(token, uuid4(), sample)["report_id"]
    app.checkout(token, other, uuid4())
    with app.connect() as conn:
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute("""
                INSERT INTO payment_attempts (report_id, provider, customer_id, status, idempotency_key,
                    amount_minor, currency, stripe_key, livemode, return_origin, checkout_expires_at,
                    created_at, next_check_at, retry_count, processing)
                SELECT report_id, provider, customer_id, status, gen_random_uuid(), amount_minor, currency,
                    gen_random_uuid(), false, return_origin, checkout_expires_at, created_at, next_check_at,
                    0, false FROM payment_attempts LIMIT 1
            """)
        for change in ["livemode=true", "customer_id=1002", "external_checkout_id='cs_test_changed'",
                       "stripe_key=gen_random_uuid()", "checkout_expires_at=created_at"]:
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute("UPDATE payment_attempts SET " + change)
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute("UPDATE payment_attempts SET external_payment_id='pi_duplicate'")
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute("UPDATE reports SET cleanup_authorized_at=unpaid_deadline")
            conn.execute("UPDATE report_files SET state='pending',cleanup_authorized_at="
                         "(SELECT unpaid_deadline FROM reports WHERE id=report_id)")
            conn.execute("SET CONSTRAINTS ALL IMMEDIATE")


WEBHOOK = "/api/stripe/webhook"


def post_event(client, delivery, status=200, **kwargs):
    body, signature = delivery
    headers = {"Origin": None, "X-Demo-Action": None, "Stripe-Signature": signature}
    return client.post(WEBHOOK, status, body=body, headers=headers, **kwargs)


def test_http_signature_and_body_boundary(app, opened, stripe_sessions):
    _, obj = opened
    body, signature = event(obj)
    with serve(app) as client:
        post_event(client, (body, None), 400)
        post_event(client, (body, "invalid"), 400)
        post_event(client, (body + b" ", signature), 400)
        post_event(client, (body, signature), 400, duplicate="Stripe-Signature")
        post_event(client, signed(b"{"), 400)
        post_event(client, event(obj, livemode=True), 400)
        post_event(client, event(obj | {"livemode": True}), 400)
        post_event(client, (b"x" * (256 * 1024 + 1), signature), 413)
        post_event(client, event({"id": "ch_unused"}, "charge.refunded"))
        client.post(WEBHOOK + "/", 403, headers={"Origin": None})
        client.post(WEBHOOK, 403, headers={"Host": "foreign.example"})
        client.request(WEBHOOK, 404)
        assert not ledger(app) and len(stripe_sessions.lookups) == 1
        assert post_event(client, (body, signature)) == {"received": True}
        assert attempts(app)[0]["status"] == "pending"


def test_http_retry_after_lookup_failure(app, report, token, opened, stripe_sessions, monkeypatch, capsys):
    obj = stripe_sessions.paid(report)
    delivery = event(obj)
    marker = os.environ["STRIPE_SECRET_KEY"]

    def outage(*args):
        raise TimeoutError(marker)

    with serve(app) as client:
        with monkeypatch.context() as scope:
            scope.setattr(stripe_sessions, "retrieve", outage)
            reply = post_event(client, delivery, 503)
        assert marker not in str(reply) and marker not in str(capsys.readouterr())
        assert ledger(app)[0]["status"] == "retry" and app.summary(token, report)["reserved"]
        assert post_event(client, delivery) == post_event(client, delivery) == {"received": True}
    row, = ledger(app)
    assert row["status"] == "processed" and row["processed_at"]
    assert marker not in str(row) and "metadata" not in str(row)
    assert app.summary(token, report)["paid"]


def test_http_return_and_checkout_isolation(app, report, token, stripe_sessions, clock):
    path = "/api/reports/" + report
    key = {"Idempotency-Key": str(uuid4())}
    with serve(app) as client:
        client.post(path + "/checkout", 401, headers=key)
        client.post(path + "/cancel", 401, headers=key)
        client.cookie = "customer=" + token
        client.post(path + "/pay", 404, headers=key)
        client.post("/api/reports/" + str(uuid4()) + "/checkout", 404, headers=key)
        client.post(path + "/checkout", 400)
        for values in [{"amount": 1}, {"return_url": "https://other.example"}, {"quantity": 2},
                       {"product_id": "security"}, {"discount": 99}]:
            client.post(path + "/checkout", 400, headers=key, body=json.dumps(values).encode())
        for change in ({"Origin": None}, {"Sec-Fetch-Site": "cross-site"}, {"X-Demo-Action": None}):
            for action in ("/checkout", "/cancel"):
                client.post(path + action, 403, headers=key | change)
        assert not attempts(app) and not stripe_sessions.requests
        assert client.post(path + "/checkout", headers=key)["url"]
        activity = session_time(app)
        clock.advance(62)
        cross = {"Sec-Fetch-Site": "cross-site"}
        client.request("/checkout-return", headers=cross)
        client.request("/api/status", 403, headers=cross)
        client.request("/checkout-return?success=true", 404)
        client.post(path + "/pay", 404, headers=key)
        client.request(path + "/results", 403)
        client.post(path + "/download", 403)
        preview = client.request("/api/status")["reports"][0]
        assert preview["reserved"] and not preview["paid"] and preview["payment_status"] == "open"
        for private in ["cs_test_", "pi_", "stripe_key", "example.com", "checkout.stripe.com", "issues\": ["]:
            assert private not in json.dumps(preview)
        other = Client(client.port)
        other.cookie = "customer=" + customer_token(app)
        for action in ("/checkout", "/cancel", "/results", "/download"):
            other.post(path + action, 404, headers=key)
        cancelled = client.post(path + "/cancel", headers=key)
        assert not cancelled["purchasable"] and cancelled["payment_status"] == "cancelled"
        assert session_time(app) == activity
        app.maintenance.run_once()
        assert all(f["state"] == "deleted" for f in linked(app).values())


@pytest.mark.parametrize("amount", [49, 100_000_000])
def test_out_of_range_price_cannot_strand_reservation(app, token, sample, stripe_sessions, amount):
    with app.connect() as conn:
        catalog.update_product(conn, "fragmentation", "Example", "USD", amount, True)
    report = app.upload(token, uuid4(), sample)["report_id"]
    with pytest.raises(RequestError, match="price"):
        app.checkout(token, report, uuid4())
    assert not stripe_sessions.requests and not attempts(app)


def test_worker_resolves_interrupted_delivery(app, report, token, opened, stripe_sessions, clock, monkeypatch):
    delivery = event(stripe_sessions.paid(report))
    with monkeypatch.context() as scope:
        def interrupt(*args):
            raise psycopg.OperationalError()

        scope.setattr(app.payments, "_apply", interrupt)
        with pytest.raises(psycopg.OperationalError):
            app.payments.webhook(*delivery)
    assert ledger(app)[0]["status"] == "received" and not app.summary(token, report)["paid"]
    clock.advance(61)
    service = restart(app)
    service.payments.run_once()
    assert ledger(service)[0]["status"] == "processed" and service.summary(token, report)["paid"]


def test_unlinked_intent_cannot_override_session(app, report, token, opened, stripe_sessions):
    _, obj = opened
    original = attempts(app)
    app.payments.webhook(*failed_event(obj | {"payment_intent": "pi_unrelated"}))
    assert ledger(app)[0]["status"] == "ignored"
    assert attempts(app) == original
    assert app.summary(token, report)["payment_status"] == "open"


def test_unknown_expired_creation_stays_protected(app, token, report, clock, monkeypatch, stripe_sessions):
    def timeout(*args, **kwargs):
        raise TimeoutError()

    monkeypatch.setattr(stripe_sessions, "create", timeout)
    with pytest.raises(RequestError):
        app.checkout(token, report, uuid4())
    clock.advance(2500)
    service = restart(app)
    service.payments.run_once()
    assert service.summary(token, report)["reserved"]
    assert attempts(service)[0]["retry_count"] == 2
    assert all(service.storage.read(f) for f in linked(app).values())


@pytest.mark.parametrize("rollback", [False, True])
def test_loss_during_reservation_commit(app, token, report, monkeypatch, stripe_sessions, rollback):
    from test_lifecycle import lose_commit_response

    key = uuid4()
    with monkeypatch.context() as scope:
        scope.setattr(app, "connect", lose_commit_response(app.connect, rollback=rollback))
        with pytest.raises(psycopg.OperationalError):
            app.checkout(token, report, key)
    assert not stripe_sessions.requests and bool(attempts(app)) is not rollback
    assert app.checkout(token, report, key)["url"]
    assert len(stripe_sessions.objects) == len(attempts(app)) == 1


def test_worker_retries_timed_out_delivery_without_redelivery(app, opened, report, token,
                                                             stripe_sessions, monkeypatch, clock):
    delivery = event(stripe_sessions.paid(report))

    def timeout(identity):
        raise TimeoutError()

    with monkeypatch.context() as scope:
        scope.setattr(stripe_sessions, "retrieve", timeout)
        with pytest.raises(RequestError) as rejected:
            app.payments.webhook(*delivery)
    assert rejected.value.status == 503 and ledger(app)[0]["status"] == "retry"
    restarted = restart(app)
    clock.advance(9)
    restarted.payments.run_once()
    assert not restarted.summary(token, report)["paid"]
    clock.advance(1)
    restarted.payments.run_once()
    assert restarted.download(token, report)
    assert ledger(app)[0]["status"] == "processed"
    saved = attempts(app)
    app.payments.webhook(*delivery)
    assert attempts(app) == saved and len(saved) == 1


def test_expire_reply_lost_requires_fresh_retrieval(app, opened, token, report, stripe_sessions,
                                                   monkeypatch, clock):
    key, obj = opened
    expire = stripe_sessions.expire

    def lose_reply(*args, **kwargs):
        expire(*args, **kwargs)
        raise TimeoutError()

    monkeypatch.setattr(stripe_sessions, "expire", lose_reply)
    clock.advance(61)
    result = app.cancel_checkout(token, report, key)
    assert stripe_sessions.lookups == [obj["id"]] * 3
    assert result["payment_status"] == "cancelled" and not result["reserved"]
    assert all(app.storage.read(f) for f in linked(app).values())
    restart(app)
    assert all(f["state"] == "deleted" for f in linked(app).values())


def reject_create(*args, **kwargs):
    import stripe
    raise stripe.InvalidRequestError("private@example.com", "allowed_payment_method_types",
                                     http_status=400, headers={"request-id": "req_example123"})


def test_rejected_create_terminal_new_key_and_safe_logs(app, token, report, stripe_sessions,
                                                       monkeypatch, caplog, clock):
    key = uuid4()
    with monkeypatch.context() as scope:
        scope.setattr(stripe_sessions, "create", reject_create)
        with pytest.raises(RequestError) as rejection:
            app.checkout(token, report, key)
    assert rejection.value.status == 409
    assert "private@example.com" not in caplog.text + str(rejection.value)
    for detail in ("400", "InvalidRequestError", "allowed_payment_method_types", "req_example123"):
        assert detail in caplog.text
    first, = attempts(app)
    assert first["failure_code"] == "stripe_rejected" and first["next_check_at"] is None
    assert first["status"] == "failed" and first["rejection_request_id"] == "req_example123"
    clock.advance(22)
    app.payments.run_once()
    with pytest.raises(RequestError):
        app.checkout(token, report, key)
    assert not stripe_sessions.requests and app.summary(token, report)["purchasable"]
    assert app.checkout(token, report, uuid4()) == app.checkout(token, report, uuid4())
    assert len(stripe_sessions.objects) == 1
    assert attempts(app)[1]["stripe_key"] != first["stripe_key"]
    confirm(app, report)
    assert [r["status"] for r in attempts(app)] == ["failed", "succeeded"]


def test_validation_after_ambiguous_create_is_not_proof(app, token, report, stripe_sessions,
                                                       monkeypatch, clock):
    create = stripe_sessions.create

    def lost(*args, **kwargs):
        create(*args, **kwargs)
        raise TimeoutError()

    with monkeypatch.context() as scope:
        for response in (lost, reject_create):
            scope.setattr(stripe_sessions, "create", response)
            with pytest.raises(RequestError) as error:
                app.checkout(token, report, uuid4())
            assert error.value.status == 503
    clock.advance(130)
    app.maintenance.run_once()
    assert all(app.storage.read(f) for f in linked(app).values())
    assert app.summary(token, report)["reserved"]
    stripe_sessions.paid(report)
    app.payments.run_once()
    assert app.summary(token, report)["paid"] and len(attempts(app)) == 1


def test_owner_legacy_recovery(app, token, report, clock, monkeypatch, stripe_sessions):
    from recover_checkout import close_rejected
    with monkeypatch.context() as scope:
        def stop(*args):
            raise InterruptedError()
        scope.setattr(app.payments, "reconcile", stop)
        with pytest.raises(InterruptedError):
            app.checkout(token, report, uuid4())
    ref = attempts(app)[0]["stripe_key"]
    with app.connect() as conn:
        conn.execute("UPDATE payment_attempts SET create_calls=NULL")
        assert not close_rejected(conn, ref, "req_example")
    clock.advance(2000)
    app.payments.run_once()
    assert not stripe_sessions.requests and attempts(app)[0]["status"] == "pending"
    with app.connect() as conn:
        assert not close_rejected(conn, uuid4(), "req_example")
        assert close_rejected(conn, ref, "req_example")
        assert not close_rejected(conn, ref, "req_example")
    app.maintenance.run_once()
    assert all(f["state"] == "deleted" for f in linked(app).values())
    assert app.summary(token, report)["payment_issue"] == "stripe_rejected"


def test_owner_recovery_refuses_bound_session(app, opened, clock):
    from recover_checkout import close_rejected
    clock.advance(2000)
    with app.connect() as conn:
        conn.execute("UPDATE payment_attempts SET create_calls=NULL")
        assert not close_rejected(conn, attempts(app)[0]["stripe_key"], "req_example")
    assert attempts(app)[0]["status"] == "pending"


def test_confirmed_cached_rejection_after_timeout(app, token, report, monkeypatch, stripe_sessions, caplog):
    import stripe

    keys = []

    def cached(params, options):
        keys.append(options["idempotency_key"])
        if len(keys) == 1:
            raise TimeoutError("private@example.com")
        raise stripe.InvalidRequestError("secret body", "private@example.com", http_status=400,
                                         headers={"Idempotent-Replayed": "true", "request-id": "secret body"})

    monkeypatch.setattr(stripe_sessions, "create", cached)
    for status in (503, 409):
        with pytest.raises(RequestError) as exc:
            app.checkout(token, report, uuid4())
        assert exc.value.status == status
    assert keys[0] == keys[1] and attempts(app)[0]["status"] == "failed"
    assert "private@example.com" not in caplog.text and "secret body" not in caplog.text
