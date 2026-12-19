"""Durable purchase mail. The email ledger is authoritative for each operation."""

from dataclasses import replace
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

import psycopg

from brevo import BrevoClient
from email_config import address, private_address, EmailConfigurationError
from email_service import retry_delay
from email_store import EmailStore, claim_attempt
from email_templates import _render
from lifecycle import files, inspect_file


def receipt(row, script):
    admin = row["audience"] == "administrator"
    reference = row["public_id"]
    amount = row["amount_minor"]
    subject = "New sandbox purchase" if admin else "Your sandbox purchase receipt"
    message = _render(
        "purchase_" + row["audience"], subject,
        "Stripe sandbox payment confirmed. No real funds were charged.",
        f"Customer #{row['customer_id']} ({row['email']})",
        f"Report {reference}",
        f"{row['product_name']} (version {row['diagnostic_version']})",
        f"Paid {row['currency']} {amount // 100}.{amount % 100:02d} on {row['completed_at']:%Y-%m-%d %H:%M:%S} UTC.",
        "Extract the attached ZIP to review the repair SQL.",
        "Administrator copy." if admin else
        "To recover purchases, return to Database Paywall Demo, choose Sign in for report history, "
        "verify this email address with a six-digit code and select your report in Report History.")
    archive = BytesIO()
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
        bundle.writestr(f"repair-{reference}.sql", script)
    return replace(message, attachment=(f"repair-{reference}.zip", archive.getvalue()))


class Fulfillment:
    def __init__(self, app):
        self.app = app
        self.store = EmailStore(target=app.target, schema=app.schema)
        self.settings = app.config["email"]

    def run(self, stop):
        while not stop.is_set():
            try:
                if self.run_once():
                    continue
            except (RuntimeError, OSError, ValueError, psycopg.Error):
                print("Purchase email processing unavailable. Will check again.")
            stop.wait(2)

    def run_once(self):
        with self.app.connect() as conn:
            row = conn.execute("""
                SELECT q.*, p.report_id, p.customer_id, p.amount_minor, p.currency, p.completed_at,
                       c.email, r.public_id, r.product_name, r.diagnostic_version,
                       m.status, m.sender, m.recipient, m.attempt_count, m.message_type
                FROM purchase_fulfillment q
                JOIN payment_attempts p ON p.id=q.payment_id
                JOIN reports r ON r.id=p.report_id AND r.customer_id=p.customer_id
                JOIN customers c ON c.id=p.customer_id
                LEFT JOIN email_messages m ON m.operation_id=q.operation_id
                LEFT JOIN email_delivery_attempts a ON a.message_id=m.id AND a.attempt_number=m.attempt_count
                WHERE p.status='succeeded' AND p.provider='stripe' AND r.paid_at IS NOT NULL
                  AND c.verified_at IS NOT NULL AND q.check_after <= now()
                  AND (m.id IS NULL OR m.status='recorded'
                       OR (m.status='submitting' AND m.updated_at <= now() - interval '5 minutes')
                       OR (m.status='temporary_failure' AND m.attempt_count < %s
                           AND a.completed_at + a.retry_delay_seconds * interval '1 second' <= now()))
                ORDER BY q.check_after, q.payment_id, q.audience DESC
                LIMIT 1 FOR UPDATE OF q SKIP LOCKED
            """, (self.settings["max_attempts"],)).fetchone()
            if not row:
                return False
            key = row["operation_id"]
            if row["status"] != "submitting":
                prepared = self._prepare(conn, row)
                if not prepared:
                    return True
                provider, sender, recipient, email = prepared
                number = (row["attempt_count"] or 0) + 1
                claim_attempt(conn, key, number)

        if row["status"] == "submitting":
            self.store.status(key)  # Stale in-flight submission becomes uncertain.
            return True
        result = provider.send(key, sender, recipient, email)
        delay = retry_delay(result, number, self.settings["retry_delays_seconds"],
                            self.settings["max_retry_delay_seconds"])
        self.store.finish(key, number, result, delay)
        return True

    def _prepare(self, conn, row):
        key = row["operation_id"]
        blocked = None
        try:
            provider = BrevoClient(self.settings)
            sender = private_address("SENDER_EMAIL")
            recipient = (address(row["email"]) if row["audience"] == "customer"
                         else private_address("ADMIN_EMAIL"))
            if row["status"] and (row["sender"], row["recipient"], row["message_type"]) != (
                    sender, recipient, "purchase_" + row["audience"]):
                blocked = "configuration"
        except EmailConfigurationError:
            blocked = "configuration"
        if not blocked:
            conn.execute("SELECT id FROM reports WHERE id=%s FOR UPDATE", (row["report_id"],))
            repair = next(f for f in files(conn, row["report_id"]) if f["kind"] == "repair")
            script = inspect_file(conn, self.app.storage, repair)
            if script is None:
                blocked = "repair"
        conn.execute("""
            UPDATE purchase_fulfillment SET blocked_by=%s, check_after=clock_timestamp()
                + CASE WHEN %s::text IS NULL THEN interval '0' ELSE interval '1 minute' END
            WHERE operation_id=%s
        """, (blocked, blocked, key))
        if blocked:
            return None
        email = receipt(row, script)
        if not row["status"]:
            conn.execute("""
                INSERT INTO email_messages (operation_id, message_type, recipient, sender)
                VALUES (%s,%s,%s,%s)
            """, (key, email.kind, recipient, sender))
        return provider, sender, recipient, email
