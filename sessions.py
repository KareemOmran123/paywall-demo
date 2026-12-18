"""Guest transfer proof and verified customer sessions."""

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


def token_hash(token):
    if not isinstance(token, str) or not re.fullmatch(r"[\w-]{43}", token, re.ASCII):
        return None
    return sha256(token.encode("ascii")).digest()


def issue(conn, customer, settings, timestamp):
    token = secrets.token_urlsafe(32)
    deadline = timestamp + timedelta(seconds=settings["absolute_seconds"])
    idle = timestamp + timedelta(seconds=settings["inactivity_seconds"])
    conn.execute("""
        INSERT INTO customer_sessions
            (token_hash, customer_id, created_at, last_activity_at, expires_at, absolute_expires_at)
        VALUES (%s, %s, %s, %s, %s, %s)
    """, (token_hash(token), customer, timestamp, timestamp, min(idle, deadline), deadline))
    return token


def authenticated(conn, token, *, lock=False):
    digest = token_hash(token)
    invalid = RequestError(401, "Please verify your email to continue.")
    if not digest:
        raise invalid
    query = """
        SELECT id, customer_id, expires_at, absolute_expires_at, revoked_at
        FROM customer_sessions WHERE token_hash = %s
    """
    session = conn.execute(query + (" FOR UPDATE" if lock else " FOR SHARE"), (digest,)).fetchone()
    if not session or session["revoked_at"] or session["expires_at"] <= now(conn):
        raise invalid
    return session


def renew(conn, session, settings):
    timestamp = now(conn)
    deadline = min(timestamp + timedelta(seconds=settings["inactivity_seconds"]),
                   session["absolute_expires_at"])
    if not conn.execute("""
        UPDATE customer_sessions SET last_activity_at = %s, expires_at = %s
        WHERE id = %s AND revoked_at IS NULL AND expires_at > %s
    """, (timestamp, deadline, session["id"], timestamp)).rowcount:
        raise RequestError(401, "Session expired. Please verify your email again.")


def logout(conn, token):
    conn.execute("""
        UPDATE customer_sessions SET revoked_at = %s
        WHERE token_hash = %s AND revoked_at IS NULL
    """, (now(conn), token_hash(token)))
