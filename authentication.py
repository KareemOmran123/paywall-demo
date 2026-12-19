"""Passwordless sign-in. The email ledger owns all delivery state."""

from dataclasses import dataclass
from datetime import timedelta
import hmac
from math import ceil
import os
import re
import secrets
from uuid import uuid4

from brevo import BrevoClient
from email_config import EmailConfigurationError, address, private_address
from email_service import EmailService
from email_store import EmailStore
from email_templates import verification
import sessions
from sessions import RequestError, token_hash

ELIGIBLE = {"accepted", "delivered", "deferred", "uncertain"}
INVALID = "Code invalid or expired. Check the latest email or request a new code."


@dataclass(frozen=True, repr=False)
class Login:
    token: str
    guest_revoked: bool


def secret_key():
    key = os.getenv("APP_SECRET_KEY", "")
    if not re.fullmatch(r"[!-~]{43,1024}", key) or len(set(key)) < 10:
        raise RuntimeError("Missing or weak APP_SECRET_KEY.")
    return key.encode("ascii")


def canonical_email(value):
    try:
        return address(value).lower()
    except EmailConfigurationError:
        raise RequestError(400, "Enter a valid email address.") from None


def code_digest(key, challenge, email, code):
    message = b"verification-v1\0" + challenge.bytes + email.encode("ascii") + b"\0" + code.encode("ascii")
    return hmac.digest(key, message, "sha256")


def guest_id(conn, token, *, lock=False):
    try:
        return sessions.owner(conn, token, lock=lock)
    except RequestError:
        return None


def transfer_reports(conn, expected_guest, guest_token, customer):
    if expected_guest is None or guest_id(conn, guest_token, lock=True) != expected_guest:
        return False
    # Acquire all report locks before the final inactivity check. Maintenance
    # starts at a report and never needs a guest or challenge lock.
    conn.execute("SELECT id FROM reports WHERE guest_session_id = %s ORDER BY id FOR UPDATE",
                 (expected_guest,))
    timestamp = sessions.now(conn)
    revoked = conn.execute("""
        UPDATE guest_sessions SET revoked_at = %s, revocation_reason = 'verified transfer'
        WHERE id = %s AND revoked_at IS NULL AND expires_at > %s
    """, (timestamp, expected_guest, timestamp))
    if revoked.rowcount:
        conn.execute("""
            UPDATE reports SET original_guest_id = guest_session_id, transferred_at = %s,
                guest_session_id = NULL, customer_id = %s
            WHERE guest_session_id = %s
        """, (timestamp, customer, expected_guest))
    return bool(revoked.rowcount)


def customer_id(conn, email, timestamp):
    # Avoid allocating an identity on routine returning sign-ins. A simultaneous
    # first registration can take a sequence gap, but must return the winner.
    existing = conn.execute("SELECT id FROM customers WHERE email = %s", (email,)).fetchone()
    if existing:
        return existing["id"]
    row = conn.execute("""
        INSERT INTO customers (email, created_at, verified_at) VALUES (%s, %s, %s)
        ON CONFLICT (email) DO NOTHING RETURNING id
    """, (email, timestamp, timestamp)).fetchone()
    if not row:
        row = conn.execute("SELECT id FROM customers WHERE email = %s", (email,)).fetchone()
    return row["id"]


class Authentication:
    def __init__(self, app):
        self.app = app
        self.key = secret_key()
        self.settings = app.config["auth"]
        self.store = EmailStore(target=app.target, schema=app.schema)

    def _check_limits(self, conn, timestamp, email, browser):
        counts = conn.execute("""
            SELECT count(*) AS total,
                count(*) FILTER (WHERE email = %s) AS mailbox,
                count(*) FILTER (WHERE browser_hash = %s) AS browser,
                max(created_at) FILTER (WHERE email = %s) AS latest
            FROM verification_challenges WHERE created_at > %s
        """, (email, browser, email, timestamp - timedelta(hours=1))).fetchone()
        cooldown = timedelta(seconds=self.settings["resend_cooldown_seconds"])
        if (counts["total"] >= self.settings["app_requests_per_hour"]
                or counts["mailbox"] >= self.settings["email_requests_per_hour"]
                or counts["browser"] >= self.settings["browser_requests_per_hour"]
                or counts["latest"] and counts["latest"] + cooldown > timestamp):
            raise RequestError(429, "Too many code requests. Please wait before trying again.")

    def request(self, email, browser, binding, guest=None):
        email = canonical_email(email)
        browser, binding = token_hash(browser), token_hash(binding)
        if not browser or not binding:
            raise RequestError(400, "Allow cookies and start again.")
        settings = self.app.config["email"]
        service = EmailService(self.store, BrevoClient(settings), settings, private_address("SENDER_EMAIL"))
        lifetime = self.settings["code_lifetime_seconds"]
        with self.app.connect() as conn:
            # A separate, two-integer advisory lock namespace from upload/payment.
            conn.execute("SELECT pg_advisory_xact_lock(5, 1)")
            timestamp = sessions.now(conn)
            self._check_limits(conn, timestamp, email, browser)
            challenge, operation = uuid4(), uuid4()
            previous = conn.execute("""
                UPDATE verification_challenges SET invalidated_at = %s
                WHERE browser_hash = %s AND consumed_at IS NULL AND invalidated_at IS NULL
                RETURNING id, email, code_digest
            """, (timestamp, browser)).fetchone()
            code = f"{secrets.randbelow(1_000_000):06d}"
            if previous and previous["email"] == email and hmac.compare_digest(
                    previous["code_digest"], code_digest(self.key, previous["id"], email, code)):
                code = f"{(int(code) + 1 + secrets.randbelow(999_999)) % 1_000_000:06d}"
            conn.execute("""
                INSERT INTO verification_challenges
                    (id, operation_id, email, browser_hash, binding_hash, guest_session_id,
                     code_digest, created_at, expires_at, attempt_limit)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (challenge, operation, email, browser, binding, guest_id(conn, guest),
                  code_digest(self.key, challenge, email, code), timestamp,
                  timestamp + timedelta(seconds=lifetime), self.settings["max_attempts"]))

        # No open transaction or application lock during submission or backoff.
        try:
            result = service.submit(operation, email, verification(code, lifetime // 60))
        finally:
            del code
        if result["status"] not in ELIGIBLE:
            raise RequestError(503, "Could not send a code. Wait before requesting another.")
        with self.app.connect() as conn:
            if not conn.execute("""
                SELECT id FROM verification_challenges
                WHERE id = %s AND invalidated_at IS NULL AND consumed_at IS NULL
            """, (challenge,)).fetchone():
                raise RequestError(409, "Sign-in changed in another tab. Reload this page.")
            elapsed = (sessions.now(conn) - timestamp).total_seconds()
        return self._timers(elapsed, lifetime, result["status"])

    def _timers(self, elapsed, lifetime, status):
        return dict(expires_in=max(0, ceil(lifetime - elapsed)),
                    resend_in=max(0, ceil(self.settings["resend_cooldown_seconds"] - elapsed)),
                    uncertain=status in ("uncertain", "submitting"))

    def _active(self, conn, browser, binding, *, lock=False):
        query = """
            SELECT c.*, m.status FROM verification_challenges c
            LEFT JOIN email_messages m ON m.operation_id = c.operation_id
                AND m.recipient = c.email AND m.message_type = 'verification'
            WHERE c.browser_hash = %s AND c.binding_hash = %s
                AND c.invalidated_at IS NULL AND c.consumed_at IS NULL
        """
        row = conn.execute(query + (" FOR UPDATE OF c" if lock else ""),
                           (token_hash(browser), token_hash(binding))).fetchone()
        if not row or row["expires_at"] <= sessions.now(conn):
            return None
        if row["status"] == "submitting":
            # Same five-minute stale-claim handling as the owner tool. Local
            # database only. Never send or refresh provider events here.
            row["status"] = self.store.status(row["operation_id"])["status"]
        return row

    def pending(self, browser, binding):
        if not token_hash(browser) or not token_hash(binding):
            return {}
        with self.app.connect() as conn:
            row = self._active(conn, browser, binding)
            if not row or row["status"] not in ELIGIBLE | {"submitting"}:
                return {}
            elapsed = (sessions.now(conn) - row["created_at"]).total_seconds()
            lifetime = (row["expires_at"] - row["created_at"]).total_seconds()
            return dict(email=row["email"], **self._timers(elapsed, lifetime, row["status"]))

    def verify(self, email, code, browser, binding, guest=None):
        email = canonical_email(email)
        if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
            raise RequestError(400, "Enter all six digits.")
        with self.app.connect() as conn:
            row = self._active(conn, browser, binding, lock=True)
            if not row or row["email"] != email:
                raise RequestError(400, INVALID)
            if row["status"] == "submitting":
                raise RequestError(409, "Submission still pending. Try this code again shortly.")
            if row["status"] not in ELIGIBLE:
                raise RequestError(400, INVALID)
            digest = code_digest(self.key, row["id"], email, code)
            del code
            if hmac.compare_digest(row["code_digest"], digest):
                customer = customer_id(conn, email, sessions.now(conn))
                revoked = transfer_reports(conn, row["guest_session_id"], guest, customer)
                timestamp = sessions.now(conn)
                if timestamp >= row["expires_at"]:
                    raise RequestError(400, INVALID)
                conn.execute("UPDATE verification_challenges SET consumed_at = %s WHERE id = %s",
                             (timestamp, row["id"]))
                return Login(sessions.issue(conn, customer, self.settings, timestamp), revoked)
            conn.execute("""
                UPDATE verification_challenges SET failed_attempts = failed_attempts + 1,
                    invalidated_at = CASE WHEN failed_attempts + 1 >= attempt_limit THEN %s END
                WHERE id = %s
            """, (sessions.now(conn), row["id"]))
        # Commit failed guesses, including the final invalidation, before raising.
        raise RequestError(400, INVALID)
