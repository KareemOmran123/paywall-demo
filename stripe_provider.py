"""Stripe-hosted Checkout only. Never propagate SDK exceptions or log payloads."""

import json
import logging
import os
import re

import stripe

from sessions import RequestError


CHECKOUT_LIFETIME = 32 * 60


class ProviderError(Exception):
    """The provider outcome is unknown. Retain the reservation."""


class Mismatch(ProviderError):
    """Provider evidence conflicts with the reservation."""


class CreationRejected(ProviderError):
    def __init__(self, request_id, replayed):
        self.request_id = request_id
        self.replayed = replayed


def log_failure(operation, error):
    # Never format the exception, request, response body or arbitrary header values.
    status = getattr(error, "http_status", None)
    if type(status) is not int or not 100 <= status <= 599:
        status = None
    param = getattr(error, "param", None)
    if not isinstance(param, str) or not re.fullmatch(
            r"(?:allowed_payment_method_types|payment_method_types|mode|adaptive_pricing|customer_email|"
            r"client_reference_id|metadata|payment_intent_data|line_items|expires_at|success_url|cancel_url)"
            r"(?:\[(?:[0-9]+|price_data|product_data|name|currency|unit_amount|quantity|enabled|metadata)\])*", param):
        param = None
    request_id = getattr(error, "request_id", None)
    if not isinstance(request_id, str) or not re.fullmatch(r"req_[a-zA-Z0-9]{1,100}", request_id):
        request_id = None
    logging.getLogger(__name__).warning(
        "Stripe %s failed status=%s type=%s parameter=%s request_id=%s",
        operation, status, type(error).__name__, param, request_id)
    return request_id


def configured(server):
    secret = os.getenv("STRIPE_SECRET_KEY", "")
    public = os.getenv("STRIPE_PUBLISHABLE_KEY", "")
    webhook = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    port = server.get("port")
    if (server.get("host") != "127.0.0.1" or type(port) is not int or not 1 <= port <= 65535
            or not re.fullmatch(r"sk_test_[a-zA-Z0-9]{16,256}", secret)
            or public and not re.fullmatch(r"pk_test_[a-zA-Z0-9]{16,256}", public)
            or not re.fullmatch(r"whsec_[a-zA-Z0-9]{16,256}", webhook)
            or os.getenv("STRIPE_LOG") or stripe.log):
        return None
    logging.getLogger("stripe").disabled = True
    return StripeProvider(secret, webhook, f"http://127.0.0.1:{port}")


def metadata(attempt):
    return {"attempt_id": str(attempt["id"]), "report_id": str(attempt["public_id"]),
            "customer_id": str(attempt["customer_id"]), "reference": str(attempt["stripe_key"])}


def parameters(attempt):
    reference = metadata(attempt)
    base = attempt["return_origin"] + "/checkout-return#"
    return {
        "mode": "payment", "allowed_payment_method_types": ["card"],
        "adaptive_pricing": {"enabled": False},
        "customer_email": attempt["email"],
        "client_reference_id": reference["reference"],
        "metadata": reference, "payment_intent_data": {"metadata": reference},
        "line_items": [{"quantity": 1, "price_data": {
            "product_data": {"name": attempt["product_name"]},
            "unit_amount": attempt["amount_minor"], "currency": attempt["currency"].lower(),
        }}],
        "expires_at": int(attempt["checkout_expires_at"].timestamp()),
        "success_url": base + "success/" + reference["report_id"],
        "cancel_url": base + "cancel/" + reference["report_id"] + "/" + str(attempt["idempotency_key"]),
    }


def validate(session, attempt):
    """Check the authoritative Session against the committed terms before any effect."""
    if not isinstance(session, dict):
        raise Mismatch()
    identity = session.get("id")
    intent = session.get("payment_intent")
    if (session.get("object") != "checkout.session" or session.get("livemode") is not False
            or session.get("mode") != "payment" or not isinstance(identity, str)
            or not re.fullmatch(r"cs_test_[a-zA-Z0-9_]{1,247}", identity)
            or attempt["external_checkout_id"] not in (None, identity)
            or session.get("client_reference_id") != str(attempt["stripe_key"])
            or session.get("metadata") != metadata(attempt)
            or type(session.get("amount_total")) is not int
            or session["amount_total"] != attempt["amount_minor"]
            or session.get("currency") != attempt["currency"].lower()
            or type(session.get("created")) is not int
            or type(session.get("expires_at")) is not int
            or not 0 < session["created"] < session["expires_at"]
            or session["expires_at"] != int(attempt["checkout_expires_at"].timestamp())
            or session.get("status") not in ("open", "complete", "expired")
            or session.get("payment_status") not in ("paid", "unpaid")
            or session["payment_status"] == "paid" and (session["status"] != "complete" or not intent)
            or intent is not None and (not isinstance(intent, str)
                                       or not re.fullmatch(r"pi_[a-zA-Z0-9_]{1,252}", intent))
            or attempt["external_payment_id"] not in (None, intent)):
        raise Mismatch()


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


class StripeProvider:
    def __init__(self, key, webhook, origin):
        self.origin = origin
        self._webhook = webhook
        client = stripe.StripeClient(key, stripe_version="2026-10-28.endive",
                                     http_client=stripe.RequestsClient(timeout=(3, 5)),
                                     max_network_retries=0)
        self._sessions = client.v1.checkout.sessions

    def event(self, body, signature):
        try:
            stripe.WebhookSignature.verify_header(body, signature, self._webhook, tolerance=300)
            event = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
            obj = event["data"]["object"]
            if (event["object"] != "event" or event["livemode"] is not False
                    or obj.get("livemode", False) is not False
                    or not re.fullmatch(r"evt_[a-zA-Z0-9_]{1,251}", event["id"])
                    or not re.fullmatch(r"[a-z0-9_.]{1,128}", event["type"])
                    or not re.fullmatch(r"[a-zA-Z0-9_]{1,255}", obj["id"])):
                raise ValueError
            return event["id"], event["type"], obj
        except (stripe.SignatureVerificationError, ValueError, KeyError, TypeError,
                AttributeError, RecursionError, OverflowError):
            raise RequestError(400, "Invalid Stripe event.") from None

    def _request(self, operation, *args, **kwargs):
        try:
            return getattr(self._sessions, operation)(*args, **kwargs).to_dict()
        except (stripe.StripeError, OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError) as error:
            request_id = log_failure(operation, error)
            rejected = (isinstance(error, stripe.InvalidRequestError) and error.http_status == 400
                        or isinstance(error, stripe.AuthenticationError) and error.http_status == 401
                        or isinstance(error, stripe.PermissionError) and error.http_status == 403)
            if operation == "create" and rejected and error.code != "idempotency_key_in_use":
                headers = {key.lower(): value for key, value in error.headers.items()}
                if headers.get("stripe-should-retry") == "true":
                    raise ProviderError() from None
                replayed = headers.get("idempotent-replayed") == "true"
                raise CreationRejected(request_id, replayed) from None
            raise ProviderError() from None

    def create(self, attempt):
        return self._request("create", parameters(attempt),
                             options={"idempotency_key": str(attempt["stripe_key"])})

    def retrieve(self, identity):
        return self._request("retrieve", identity)

    def expire(self, attempt):
        self._request("expire", attempt["external_checkout_id"],
                      options={"idempotency_key": "cancel-" + str(attempt["stripe_key"])})

    def recover(self, attempt):
        # Do not POST once the frozen expiry is too close for a new Session.
        # Look for one candidate in the original time window, then retrieve by ID.
        start = int(attempt["created_at"].timestamp())
        page = self._request("list", {"limit": 100,
                             "created": {"gte": start - 120, "lte": start + CHECKOUT_LIFETIME}})
        if not isinstance(page, dict) or not isinstance(page.get("data"), list) or page.get("has_more") is not False:
            raise ProviderError()
        matches = [s for s in page["data"] if isinstance(s, dict) and s.get("metadata") == metadata(attempt)]
        if len(matches) != 1:
            raise ProviderError()
        return matches[0]
