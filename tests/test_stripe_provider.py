"""Offline verification with real SDK serialization, signature checks and fictional keys."""

from datetime import datetime, timezone
import json
import os
from urllib.parse import parse_qs
from uuid import uuid4

import pytest
import stripe

from fake_stripe import event, signed
from server import CONFIG
from sessions import RequestError
import stripe_provider


@pytest.mark.parametrize("name,prefix", [
    ("STRIPE_SECRET_KEY", None), ("STRIPE_WEBHOOK_SECRET", None),
    ("STRIPE_SECRET_KEY", "sk_live_"), ("STRIPE_PUBLISHABLE_KEY", "pk_live_"),
    ("STRIPE_SECRET_KEY", "xx_"), ("STRIPE_WEBHOOK_SECRET", "invalid"),
    ("STRIPE_LOG", "debug"),
])
def test_unavailable_credentials(name, prefix, monkeypatch, capsys):
    if prefix is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, prefix + uuid4().hex)
    assert stripe_provider.configured(CONFIG["server"]) is None
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("settings", [
    {"host": "localhost"}, {"host": "127.0.0.1@external.example"},
    {"host": "0.0.0.0"}, {"port": False}, {"port": 65536}, {"port": "8000/evil"},
])
def test_bad_return_origin(settings):
    assert stripe_provider.configured(CONFIG["server"] | settings) is None


def test_sdk_version_and_offline_request_encoding(monkeypatch):
    assert stripe.VERSION == "16.1.0" and stripe.api_version == "2026-10-28.endive"
    provider = stripe_provider.configured(CONFIG["server"])
    attempt = dict(id=1, public_id=uuid4(), customer_id=1001, stripe_key=uuid4(),
                   email="owner@example.com", product_name="Historical name", amount_minor=4321,
                   currency="USD", checkout_expires_at=datetime.now(timezone.utc),
                   return_origin=provider.origin, idempotency_key=uuid4(),
                   external_checkout_id="cs_test_" + uuid4().hex)
    calls = []

    def request(self, method, url, headers, post_data=None, **kwargs):
        assert self._timeout == (3, 5)
        assert headers["Stripe-Version"] == stripe.api_version
        calls.append((method, url, headers.get("Idempotency-Key"), post_data))
        return json.dumps({"id": attempt["external_checkout_id"], "object": "checkout.session",
                           "metadata": {"customer_id": "1001"}}), 200, {}

    monkeypatch.setattr(stripe.RequestsClient, "request", request)
    assert provider.create(attempt)["metadata"] == {"customer_id": "1001"}
    provider.retrieve(attempt["external_checkout_id"])
    provider.expire(attempt)
    base = "https://api.stripe.com/v1/checkout/sessions"
    url = base + "/" + attempt["external_checkout_id"]
    assert [c[:3] for c in calls] == [
        ("post", base, str(attempt["stripe_key"])), ("get", url, None),
        ("post", url + "/expire", "cancel-" + str(attempt["stripe_key"]))]
    fields = parse_qs(calls[0][3])
    assert fields["line_items[0][price_data][unit_amount]"] == ["4321"]
    assert fields["allowed_payment_method_types[0]"] == ["card"]
    assert not any(k.startswith("payment_method_types") for k in fields)
    from stripe.params.checkout._session_create_params import SessionCreateParams
    assert {k.split("[")[0] for k in fields} <= SessionCreateParams.__annotations__.keys()
    assert fields["payment_intent_data[metadata][report_id]"] == [str(attempt["public_id"])]


@pytest.mark.parametrize("invalid", ["missing", "invalid", "tamper", "old", "syntax", "duplicate",
                                    "live", "object_live", "id", "shape", "encoding"])
def test_sdk_signed_rejection(invalid):
    provider = stripe_provider.configured(CONFIG["server"])
    obj = {"id": "cs_test_" + uuid4().hex, "livemode": invalid == "object_live"}
    body, sig = event(obj, livemode=invalid == "live")
    if invalid == "missing":
        sig = None
    if invalid == "invalid":
        sig = "invalid"
    if invalid == "tamper":
        body += b" "
    if invalid == "old":
        body, sig = signed(body, 400)
    if invalid == "syntax":
        body, sig = signed(b"{")
    if invalid == "duplicate":
        body, sig = signed(b'{"livemode":true,' + body[1:])
    if invalid == "id":
        body, sig = event(obj, id="bad")
    if invalid == "shape":
        body, sig = event([])
    if invalid == "encoding":
        body, sig = signed(b"\xff")
    with pytest.raises(RequestError) as exc:
        provider.event(body, sig)
    assert exc.value.status == 400
    assert os.environ["STRIPE_WEBHOOK_SECRET"] not in str(exc.value)


@pytest.mark.parametrize("version", ["2025-09-30.clover", "2026-10-28.endive", "2026-12-16.endive"])
def test_sdk_signature_with_v1_snapshot(version):
    provider = stripe_provider.configured(CONFIG["server"])
    obj = {"id": "cs_test_" + uuid4().hex, "livemode": False, "object": "checkout.session"}
    identity, kind, received = provider.event(*event(obj, api_version=version))
    assert identity.startswith("evt_") and kind == "checkout.session.completed"
    assert received == obj
