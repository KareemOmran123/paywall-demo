"""PostgreSQL email history. Lock the message before changing any attempts."""

from database import get_connection
from email_service import RefreshError, Submission
from migrate import require_current


# Evidence only advances. Arrival order and provider clock skew cannot undo delivery.
RANK = {"uncertain": 0, "accepted": 1, "deferred": 2, "delivery_failed": 3, "delivered": 4}


def _locked(conn, key):
    row = conn.execute("""
        SELECT *, updated_at <= clock_timestamp() - interval '5 minutes' AS stale
        FROM email_messages WHERE operation_id = %s FOR UPDATE
    """, (key,)).fetchone()
    if not row:
        raise LookupError("Unknown email operation.")
    return row


def _complete(conn, message, result, delay):
    completed = conn.execute("""
        UPDATE email_delivery_attempts SET completed_at = clock_timestamp(), outcome = %s,
            error_category = %s, http_status = %s, retry_delay_seconds = %s
        WHERE message_id = %s AND attempt_number = %s AND outcome = 'submitting'
        RETURNING completed_at
    """, (result.outcome, result.category, result.http_status, delay,
          message["id"], message["attempt_count"])).fetchone()
    if not completed:
        raise RuntimeError("Missing email attempt.")
    timestamp = completed["completed_at"]
    conn.execute("""
        UPDATE email_messages SET status = %s, updated_at = %s, provider_id = %s, accepted_at = %s
        WHERE id = %s
    """, (result.outcome, timestamp, result.provider_id,
          timestamp if result.outcome == "accepted" else None, message["id"]))


class EmailStore:
    def __init__(self, *, target, schema="public"):
        self.target = target
        self.schema = schema
        with self.connect() as conn:
            require_current(conn)

    def connect(self):
        return get_connection(self.target, self.schema)

    def create(self, key, kind, recipient, sender):
        with self.connect() as conn:
            inserted = conn.execute("""
                INSERT INTO email_messages (operation_id, message_type, recipient, sender)
                VALUES (%s, %s, %s, %s) ON CONFLICT (operation_id) DO NOTHING
            """, (key, kind, recipient, sender)).rowcount
            if not inserted:
                row = _locked(conn, key)
                if (row["message_type"], row["recipient"], row["sender"]) != (kind, recipient, sender):
                    raise ValueError("Conflicting email operation.")
            return bool(inserted)

    def claim(self, key, number):
        with self.connect() as conn:
            row = _locked(conn, key)
            expected = "recorded" if number == 1 else "temporary_failure"
            if row["status"] != expected or number != row["attempt_count"] + 1:
                raise RuntimeError("Email attempt cannot be claimed.")
            started = conn.execute("""
                INSERT INTO email_delivery_attempts (message_id, attempt_number)
                VALUES (%s, %s) RETURNING started_at
            """, (row["id"], number)).fetchone()["started_at"]
            conn.execute("""
                UPDATE email_messages SET status = 'submitting', attempt_count = %s, updated_at = %s
                WHERE id = %s
            """, (number, started, row["id"]))

    def finish(self, key, number, result, delay):
        with self.connect() as conn:
            row = _locked(conn, key)
            if row["status"] != "submitting" or row["attempt_count"] != number:
                return False
            _complete(conn, row, result, delay)
            return True

    def status(self, key):
        with self.connect() as conn:
            row = _locked(conn, key)
            if row["status"] == "submitting" and row["stale"]:
                _complete(conn, row, Submission("uncertain", "interrupted"), None)
            return conn.execute("""
                SELECT m.*, a.error_category, a.http_status
                FROM email_messages m LEFT JOIN email_delivery_attempts a
                  ON a.message_id = m.id AND a.attempt_number = m.attempt_count
                WHERE m.id = %s
            """, (row["id"],)).fetchone()

    def reconcile(self, key, events):
        best = max(events, key=lambda event: (RANK[event.status], event.occurred_at))
        with self.connect() as conn:
            row = _locked(conn, key)
            if row["provider_id"] and row["provider_id"] != best.provider_id:
                raise RefreshError("message ID")
            if row["status"] not in RANK or RANK[row["status"]] >= RANK[best.status]:
                return
            conn.execute("""
                UPDATE email_messages SET status = %s, provider_id = %s, provider_event_at = %s,
                    accepted_at = coalesce(accepted_at, statement_timestamp()),
                    delivered_at = CASE WHEN %s THEN statement_timestamp() END,
                    updated_at = statement_timestamp() WHERE id = %s
            """, (best.status, best.provider_id, best.occurred_at, best.status == "delivered", row["id"]))
