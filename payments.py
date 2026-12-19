"""Short transactions around Stripe I/O. Every reservation belongs to one report."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4
import re

from lifecycle import files, inspect_file, report_lock
import sessions
from sessions import RequestError
from stripe_provider import CHECKOUT_LIFETIME, CreationRejected, Mismatch, ProviderError, metadata, validate


EVENTS = {"checkout.session.completed", "checkout.session.expired",
          "checkout.session.async_payment_succeeded", "checkout.session.async_payment_failed",
          "payment_intent.payment_failed"}


def purchase_error():
    return RequestError(409, "Purchase unavailable. Check this report or upload a new diagnostic output.")


def unavailable():
    return RequestError(503, "Stripe sandbox unavailable. Check report history and retry.")


def eligibility(conn, storage, report):
    if report["cleanup_authorized_at"]:
        return "cleanup"
    if sessions.now(conn) >= report["unpaid_deadline"]:
        return "expired"
    if report["publication"] != "ready":
        return "unavailable"
    if not intact(conn, storage, report["id"]):
        return "unavailable"


def intact(conn, storage, parent):
    valid = [inspect_file(conn, storage, file) is not None for file in files(conn, parent)]
    return len(valid) == 2 and all(valid)


def attempt_row(conn, identity):
    return conn.execute("""
        SELECT p.*, r.public_id, r.product_name, c.email
        FROM payment_attempts p JOIN reports r ON r.id=p.report_id AND r.customer_id=p.customer_id
        JOIN customers c ON c.id=p.customer_id
        WHERE p.id=%s AND p.provider='stripe'
    """, (identity,)).fetchone()


def finish_event(conn, event_id, status, reason=None):
    if event_id:
        conn.execute("""
            UPDATE payment_events SET status=%s, reason=%s, processed_at=%s
            WHERE event_id=%s AND processed_at IS NULL
        """, (status, reason, None if status == "retry" else sessions.now(conn), event_id))


class Payments:
    def __init__(self, app, provider):
        self.app = app
        self.provider = provider

    def reserve(self, conn, report, key):
        """Caller locked the authenticated session, request key and report, in order."""
        prior = conn.execute("""
            SELECT report_id, status, provider FROM payment_attempts WHERE idempotency_key=%s
        """, (key,)).fetchone()
        if prior and (prior["report_id"] != report["id"] or prior["provider"] != "stripe"):
            raise RequestError(409, "Purchase unavailable.")
        if report["paid_at"] or prior and prior["status"] != "pending":
            raise purchase_error()
        if not self.provider:
            raise unavailable()
        pending = conn.execute("""
            SELECT id, cancel_requested_at FROM payment_attempts
            WHERE report_id=%s AND provider='stripe' AND status='pending'
        """, (report["id"],)).fetchone()
        if pending:
            if pending["cancel_requested_at"]:
                raise purchase_error()
            return pending["id"], False

        # The USD catalog supports positive integers beyond Stripe's card range.
        if not 50 <= report["price_minor"] <= 99_999_999:
            raise RequestError(409, "This price is outside the Stripe USD payment range.")
        failure = eligibility(conn, self.app.storage, report)
        now = sessions.now(conn)
        if not failure and now >= report["unpaid_deadline"]:
            failure = "expired"
        row = conn.execute("""
            INSERT INTO payment_attempts
                (report_id, customer_id, provider, idempotency_key, stripe_key, amount_minor,
                 currency, status, failure_code, created_at, updated_at, completed_at, livemode,
                 return_origin, checkout_expires_at, next_check_at, retry_count, processing, create_calls)
            VALUES (%s,%s,'stripe',%s,%s,%s,%s,%s,%s,%s,%s,%s,false,%s,%s,%s,0,false,0) RETURNING id
        """, (report["id"], report["customer_id"], key, uuid4(), report["price_minor"],
              report["currency"], "failed" if failure else "pending", failure, now, now,
              now if failure else None, self.provider.origin, now + timedelta(seconds=CHECKOUT_LIFETIME),
              None if failure else now + timedelta(seconds=20))).fetchone()
        return (None, False) if failure else (row["id"], True)

    def _bind(self, attempt, now):
        if attempt["create_calls"] is not None and now + timedelta(minutes=30) < attempt["checkout_expires_at"]:
            # Commit the call count before transmission. A validation error on
            # a retry alone cannot rule out an earlier successful creation.
            with self.app.connect() as conn:
                report_lock(conn, attempt["report_id"])
                claim = conn.execute("""
                    UPDATE payment_attempts SET create_calls=create_calls+1
                    WHERE id=%s AND status='pending' AND external_checkout_id IS NULL
                    RETURNING create_calls
                """, (attempt["id"],)).fetchone()
                if not claim:
                    return attempt_row(conn, attempt["id"])
            try:
                created = self.provider.create(attempt)
            except CreationRejected as error:
                with self.app.connect() as conn:
                    report_lock(conn, attempt["report_id"])
                    timestamp = sessions.now(conn)
                    closed = conn.execute("""
                        UPDATE payment_attempts SET status='failed', failure_code='stripe_rejected',
                            completed_at=%s, updated_at=%s, next_check_at=NULL, issue=NULL,
                            rejection_request_id=%s
                        WHERE id=%s AND status='pending' AND external_checkout_id IS NULL
                          AND external_payment_id IS NULL AND (create_calls=1 OR %s)
                    """, (timestamp, timestamp, error.request_id, attempt["id"], error.replayed)).rowcount
                if closed:
                    raise RequestError(409, "Stripe rejected Checkout. Check history before starting again.") from None
                raise ProviderError() from None
        else:
            created = self.provider.recover(attempt)
        validate(created, attempt)
        with self.app.connect() as conn:
            report_lock(conn, attempt["report_id"])
            current = attempt_row(conn, attempt["id"])
            validate(created, current)
            if current["external_checkout_id"] is None:
                conn.execute("""
                    UPDATE payment_attempts SET external_checkout_id=%s, checkout_created_at=%s,
                        updated_at=%s WHERE id=%s
                """, (created["id"], datetime.fromtimestamp(created["created"], timezone.utc),
                      sessions.now(conn), current["id"]))
                current = attempt_row(conn, current["id"])
            return current

    def _retry(self, attempt, reason, event_id):
        with self.app.connect() as conn:
            report_lock(conn, attempt["report_id"])
            now = sessions.now(conn)
            delay = min(300, 10 * 2 ** min(attempt["retry_count"], 5))
            conn.execute("""
                UPDATE payment_attempts SET issue=%s, updated_at=%s, retry_count=retry_count+1,
                    next_check_at=%s WHERE id=%s AND status='pending'
            """, (reason, now, now + timedelta(seconds=delay), attempt["id"]))
            finish_event(conn, event_id, "retry", reason)

    def reconcile(self, identity, *, event_id=None, failed_intent=None, cancel=False):
        """A creation reply, event payload or return URL never authorizes fulfillment."""
        with self.app.connect() as conn:
            attempt = attempt_row(conn, identity)
            now = sessions.now(conn)
            if attempt["status"] != "pending":
                finish_event(conn, event_id, "processed")
                return {}
        try:
            if not self.provider:
                raise ProviderError()
            if not attempt["external_checkout_id"]:
                attempt = self._bind(attempt, now)
                if attempt["status"] != "pending":
                    return {}
            session = self.provider.retrieve(attempt["external_checkout_id"])
            validate(session, attempt)
            if failed_intent and session.get("payment_intent") != failed_intent:
                # A failed Intent can be unlinked from an open Checkout.
                # An unverified hint cannot change the reservation or entitlement.
                with self.app.connect() as conn:
                    finish_event(conn, event_id, "ignored", "mismatch")
                return {}
            if cancel and attempt["cancel_requested_at"] and session["status"] == "open":
                # A payment can win even when the expire call times out.
                try:
                    self.provider.expire(attempt)
                except ProviderError:
                    pass
                session = self.provider.retrieve(attempt["external_checkout_id"])
                validate(session, attempt)
                if session["status"] == "open":
                    raise ProviderError()
            return self._apply(attempt, session, event_id, failed_intent, now)
        except ProviderError as error:
            self._retry(attempt, "mismatch" if isinstance(error, Mismatch) else "uncertain", event_id)
            raise unavailable() from None

    def _apply(self, attempt, session, event_id, failed_intent, lookup_started):
        with self.app.connect() as conn:
            report = report_lock(conn, attempt["report_id"])
            current = attempt_row(conn, attempt["id"])
            if current["status"] != "pending":
                finish_event(conn, event_id, "processed")
                return {}
            if event_id and conn.execute("""
                SELECT processed_at FROM payment_events WHERE event_id=%s FOR UPDATE
            """, (event_id,)).fetchone()["processed_at"]:
                return {}
            validate(session, current)
            now = sessions.now(conn)
            status = "pending"
            issue = None
            response = {}
            if session["status"] == "complete" and session["payment_status"] == "paid":
                status = "succeeded"
                if not intact(conn, self.app.storage, report["id"]):
                    issue = "file_unavailable"
                conn.execute("UPDATE reports SET paid_at=%s, updated_at=%s WHERE id=%s",
                             (now, now, report["id"]))
            elif session["status"] == "expired" and session["payment_status"] == "unpaid":
                status = "cancelled" if current["cancel_requested_at"] else "expired"
            elif session["status"] == "open" and not current["cancel_requested_at"]:
                url = session.get("url")
                if (not isinstance(url, str) or not url.startswith("https://checkout.stripe.com/")
                        or not url.isascii() or not url.isprintable()):
                    raise Mismatch()
                if failed_intent or current["issue"] == "card_failed":
                    issue = "card_failed"
                if current["checkout_expires_at"] > now:
                    response["url"] = url
            pending = status == "pending"
            delay = 10 if current["cancel_requested_at"] or session["status"] == "complete" else 60
            conn.execute("""
                UPDATE payment_attempts SET status=%s, external_payment_id=%s, processing=%s,
                    completed_at=%s, reconciled_at=%s, updated_at=%s, issue=%s,
                    retry_count=0, next_check_at=%s WHERE id=%s
            """, (status, session.get("payment_intent"), pending and session["status"] == "complete",
                  None if pending else now, now, now, issue,
                  now + timedelta(seconds=delay) if pending else None, current["id"]))
            if status == "succeeded":
                conn.execute("""
                    INSERT INTO purchase_fulfillment (payment_id, audience)
                    VALUES (%s, 'customer'), (%s, 'administrator')
                """, (current["id"], current["id"]))
            # A fresh retrieval also resolves earlier verified notifications left
            # unfinished by a timeout or a crash. Never rewrite a completed event.
            conn.execute("""
                UPDATE payment_events SET processed_at=%s,
                    status=CASE WHEN object_id IN (%s,%s) THEN 'processed' ELSE 'ignored' END,
                    reason=CASE WHEN object_id IN (%s,%s) THEN NULL ELSE 'mismatch' END
                WHERE attempt_id=%s AND processed_at IS NULL AND (received_at <= %s OR event_id=%s)
            """, (now, session["id"], session.get("payment_intent"),
                  session["id"], session.get("payment_intent"), current["id"], lookup_started, event_id))
            return response

    def run_once(self):
        if not self.provider:
            return
        with self.app.connect() as conn:
            due = conn.execute("""
                SELECT id FROM payment_attempts WHERE next_check_at <= %s
                ORDER BY next_check_at LIMIT 4
            """, (sessions.now(conn),)).fetchall()
        for row in due:
            try:
                self.reconcile(row["id"], cancel=True)
            except RequestError:
                # A failed provider lookup already recorded its own backoff.
                continue

    def webhook(self, body, signature):
        if not self.provider:
            raise unavailable()
        event_id, kind, obj = self.provider.event(body, signature)
        if kind not in EVENTS:
            return
        failure = kind == "payment_intent.payment_failed"
        if (obj.get("object") != ("payment_intent" if failure else "checkout.session")
                or not obj["id"].startswith("pi_" if failure else "cs_test_")
                or obj.get("livemode") is not False):
            raise RequestError(400, "Invalid payment event.")
        with self.app.connect() as conn:
            conn.execute("""
                INSERT INTO payment_events(event_id, event_type, object_id, received_at, status)
                VALUES (%s,%s,%s,%s,'received') ON CONFLICT DO NOTHING
            """, (event_id, kind, obj["id"], sessions.now(conn)))
            event = conn.execute("SELECT * FROM payment_events WHERE event_id=%s FOR UPDATE",
                                 (event_id,)).fetchone()
            if event["processed_at"]:
                return
            if (event["event_type"], event["object_id"]) != (kind, obj["id"]):
                raise RequestError(400, "Invalid event replay.")
            # Metadata is only a lookup hint for an as-yet unbound failed Intent.
            if failure:
                fields = obj.get("metadata")
                hint = fields.get("reference") if isinstance(fields, dict) else None
                if not isinstance(hint, str) or not re.fullmatch("[a-f0-9-]{36}", hint):
                    hint = None
                linked = conn.execute("""
                    SELECT id FROM payment_attempts WHERE provider='stripe'
                    AND (external_payment_id=%s OR (external_payment_id IS NULL
                         AND external_checkout_id IS NOT NULL AND stripe_key::text=%s))
                    ORDER BY external_payment_id NULLS LAST LIMIT 1
                """, (obj["id"], hint)).fetchone()
            else:
                linked = conn.execute("""
                    SELECT id FROM payment_attempts WHERE provider='stripe' AND external_checkout_id=%s
                """, (obj["id"],)).fetchone()
            if not linked:
                finish_event(conn, event_id, "ignored", "unrelated")
                return
            attempt = attempt_row(conn, linked["id"])
            amount = obj.get("amount" if failure else "amount_total")
            if (obj.get("metadata") != metadata(attempt)
                    or obj.get("currency") != attempt["currency"].lower()
                    or type(amount) is not int or amount != attempt["amount_minor"]):
                finish_event(conn, event_id, "ignored", "mismatch")
                return
            conn.execute("UPDATE payment_events SET attempt_id=%s WHERE event_id=%s",
                         (attempt["id"], event_id))
        self.reconcile(attempt["id"], event_id=event_id, failed_intent=obj["id"] if failure else None)
