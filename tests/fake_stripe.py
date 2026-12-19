"""In-memory Stripe v1 SDK boundary. All credentials and provider IDs are ephemeral."""

from copy import deepcopy
import hmac
import json
import os
from threading import Lock
from time import time
from types import SimpleNamespace
from uuid import uuid4


def signed(body, age=0):
    now = int(time()) - age
    key = os.environ["STRIPE_WEBHOOK_SECRET"].encode()
    digest = hmac.digest(key, str(now).encode() + b"." + body, "sha256")
    return body, f"t={now},v1={digest.hex()}"


def event(obj, kind="checkout.session.completed", **changes):
    data = {"id": "evt_" + uuid4().hex, "type": kind, "object": "event", "livemode": False,
            "api_version": "2026-10-28.endive", "data": {"object": obj}}
    return signed(json.dumps(data | changes, indent=2).encode())


def response(data):
    return SimpleNamespace(to_dict=lambda: deepcopy(data))


class Sessions:
    def __init__(self):
        self.lock = Lock()
        self.objects = {}
        self.keys = {}
        self.requests = []
        self.lookups = []
        self.expirations = []

    def create(self, params, options):
        key = options["idempotency_key"]
        with self.lock:
            self.requests.append((key, params))
            if key in self.keys:
                original, session = self.keys[key]
                assert original == params
                return response(session)
            price = params["line_items"][0]["price_data"]
            identity = "cs_test_" + uuid4().hex
            obj = dict(id=identity, object="checkout.session", livemode=False,
                       client_reference_id=params["client_reference_id"], mode=params["mode"],
                       metadata=params["metadata"], created=params["expires_at"] - 1920,
                       expires_at=params["expires_at"], amount_total=price["unit_amount"],
                       currency=price["currency"], status="open", payment_status="unpaid",
                       payment_intent=None, url="https://checkout.stripe.com/c/pay/" + identity)
            self.keys[key] = (deepcopy(params), deepcopy(obj))
            self.objects[identity] = obj
            return response(obj)

    def retrieve(self, identity):
        self.lookups.append(identity)
        return response(self.objects[identity])

    def expire(self, identity, options):
        self.expirations.append((identity, options["idempotency_key"]))
        self.objects[identity].update(status="expired", url=None)
        return response(self.objects[identity])

    def list(self, params):
        return response({"data": list(self.objects.values()), "has_more": False})

    def paid(self, report_id):
        obj = next(o for o in reversed(self.objects.values())
                   if o["metadata"]["report_id"] == str(report_id) and o["status"] != "expired")
        obj.update(status="complete", payment_status="paid", url=None,
                   payment_intent=obj["payment_intent"] or "pi_" + uuid4().hex)
        return obj


def confirm(app, path):
    obj = app.payments.provider._sessions.paid(str(path).split("/")[-1])
    app.payments.webhook(*event(obj))


def purchase(app, token, report, key):
    assert app.checkout(token, report, key)["url"]
    confirm(app, report)
    return app.summary(token, report)["paid"]
