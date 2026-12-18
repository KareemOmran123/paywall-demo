"""Guest ownership. No request credentials are stored on the service."""

from datetime import timedelta
from hashlib import sha256
import re
import secrets

LIFETIME = timedelta(days=90)


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def now(conn):
    return conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]


def create_guest(conn):
    token = secrets.token_urlsafe(32)
    timestamp = now(conn)
    conn.execute("""
        INSERT INTO guest_sessions (token_hash, created_at, last_activity_at, expires_at)
        VALUES (%s, %s, %s, %s)
    """, (sha256(token.encode()).digest(), timestamp, timestamp, timestamp + LIFETIME))
    return token


def owner(conn, token, *, lock=False):
    invalid = RequestError(401, "Guest access expired or unavailable. Start a new diagnostic.")
    if not token or not re.fullmatch(r"[\w-]{43}", token, re.ASCII):
        raise invalid
    query = "SELECT id, expires_at, revoked_at FROM guest_sessions WHERE token_hash = %s"
    guest = conn.execute(query + (" FOR UPDATE" if lock else ""),
                         (sha256(token.encode()).digest(),)).fetchone()
    if not guest or guest["revoked_at"] or guest["expires_at"] <= now(conn):
        raise invalid
    return guest["id"]


def renew(conn, guest_id):
    # Recheck after any wait for another lock or filesystem work.
    timestamp = now(conn)
    if not conn.execute("""
        UPDATE guest_sessions SET last_activity_at = %s, expires_at = %s
        WHERE id = %s AND revoked_at IS NULL AND expires_at > %s
    """, (timestamp, timestamp + LIFETIME, guest_id, timestamp)).rowcount:
        raise RequestError(401, "Guest session expired.")
