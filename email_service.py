"""Synchronous email submission. Only the creator ever holds content for retries."""

from dataclasses import dataclass
from datetime import datetime
import time
from uuid import UUID

import psycopg

from email_config import address, validate_email_settings
from email_templates import Email


@dataclass(frozen=True)
class Submission:
    outcome: str
    category: str | None = None
    http_status: int | None = None
    provider_id: str | None = None
    retry_after: int | None = 0


@dataclass(frozen=True)
class DeliveryEvent:
    provider_id: str
    status: str
    occurred_at: datetime


class RefreshError(RuntimeError):
    """Only fixed diagnostic labels and HTTP status codes may reach the operator."""

    def __init__(self, reason, *, http_status=None):
        if reason == "lookup":
            message = "Provider lookup failed"
            if type(http_status) is int and 100 <= http_status <= 599:
                message += f" (HTTP {http_status})"
        else:
            message = "Event validation failed"
            if reason in ("report", "message ID", "recipient", "sender", "operation tag",
                          "event type", "event time"):
                message += f" ({reason})"
        super().__init__(message + ".")


def retry_delay(result, number, delays, limit):
    if (result.outcome == "temporary_failure" and result.retry_after is not None
            and number <= len(delays)):
        wait = max(delays[number - 1], result.retry_after)
        if wait <= limit:
            return wait
    return None


class EmailService:
    def __init__(self, store, provider, settings, sender):
        validate_email_settings(settings)
        self.store = store
        self.provider = provider
        self.sender = address(sender, "sender")
        self.delays = tuple(settings["retry_delays_seconds"])
        self.delay_limit = settings["max_retry_delay_seconds"]

    def submit(self, operation_id, recipient, email):
        if not isinstance(operation_id, UUID) or operation_id.version != 4:
            raise ValueError("Expected an email operation UUID v4.")
        if (not isinstance(email, Email) or email.kind not in ("infrastructure_test", "verification")
                or not isinstance(email.subject, str) or not email.subject.isprintable()
                or not email.subject.strip() or len(email.subject) > 200
                or not all(isinstance(body, str) and body.strip() for body in (email.text, email.html))):
            raise ValueError("Invalid email.")
        recipient = address(recipient)
        if not self.store.create(operation_id, email.kind, recipient, self.sender):
            return self.store.status(operation_id)

        for number in range(1, len(self.delays) + 2):
            # Both creation and claim have committed before any network I/O.
            self.store.claim(operation_id, number)
            result = self.provider.send(operation_id, self.sender, recipient, email)
            delay = retry_delay(result, number, self.delays, self.delay_limit)
            try:
                recorded = self.store.finish(operation_id, number, result, delay)
            except (psycopg.Error, RuntimeError) as error:
                # COMMIT may have succeeded. Close only this still-active claim.
                # A sustained outage leaves it recoverable by status after restart.
                if isinstance(error, psycopg.errors.UniqueViolation):
                    fallback = Submission("uncertain", "duplicate", result.http_status)
                else:
                    fallback = Submission("uncertain", "finalization", result.http_status, result.provider_id)
                self.store.finish(operation_id, number, fallback, None)
                break
            if not recorded or delay is None:
                break
            time.sleep(delay)
        return self.store.status(operation_id)

    def refresh(self, operation_id):
        message = self.store.status(operation_id)
        if message["status"] not in ("uncertain", "accepted", "deferred", "delivery_failed"):
            return message
        events = self.provider.events(operation_id, message["provider_id"],
                                      message["sender"], message["recipient"])
        if events:
            try:
                self.store.reconcile(operation_id, events)
            except psycopg.errors.UniqueViolation:
                raise RefreshError("message ID") from None
        return self.store.status(operation_id)
