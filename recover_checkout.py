"""Owner-only recovery after verifying a legacy rejection in Stripe's sandbox logs."""

import re
from uuid import UUID

import psycopg

from database import get_connection
from migrate import require_current
from sessions import now


def close_rejected(conn, reference, request_id):
    """Caller has checked the entire request history for this exact key."""
    if not re.fullmatch(r"req_[A-Za-z0-9]{1,100}", request_id):
        raise ValueError
    parent = conn.execute("""
        SELECT r.id FROM reports r JOIN payment_attempts p ON p.report_id=r.id
        WHERE p.stripe_key=%s AND r.paid_at IS NULL AND r.cleanup_authorized_at IS NULL
        FOR UPDATE OF r
    """, (reference,)).fetchone()
    if not parent:
        return False
    timestamp = now(conn)
    return conn.execute("""
        UPDATE payment_attempts SET status='failed', failure_code='stripe_rejected',
            completed_at=%s, updated_at=%s, rejection_request_id=%s, issue=NULL, next_check_at=NULL
        WHERE report_id=%s AND stripe_key=%s AND provider='stripe' AND livemode IS FALSE
            AND create_calls IS NULL AND status='pending' AND external_checkout_id IS NULL
            AND external_payment_id IS NULL AND checkout_created_at IS NULL AND reconciled_at IS NULL
            AND cancel_requested_at IS NULL AND NOT processing AND checkout_expires_at <= %s
            AND NOT EXISTS (SELECT FROM payment_events WHERE attempt_id=payment_attempts.id)
    """, (timestamp, timestamp, request_id, parent["id"], reference, timestamp)).rowcount == 1


if __name__ == "__main__":
    try:
        reference = UUID(input("Rejected sandbox request's client_reference_id: ").strip())
        request_id = input("Original Stripe request ID: ").strip()
        if input("Server stopped and all calls for this key verified rejected with no Session? Type REJECTED: ") != "REJECTED":
            raise SystemExit("Cancelled.")
        with get_connection("development") as conn:
            require_current(conn)
            closed = close_rejected(conn, reference, request_id)
        print("Recorded rejected attempt." if closed else "No eligible legacy attempt. No change.")
    except (RuntimeError, ValueError, EOFError, psycopg.Error):
        raise SystemExit("Recovery unavailable. Check migration, identifiers and database privately.") from None
