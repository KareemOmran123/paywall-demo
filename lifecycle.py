"""Publication and recovery. Every mutating path locks report before file rows."""

from datetime import timedelta

import sessions
from storage_files import InvalidFile, UnsafePath


def report_lock(conn, report_id):
    return conn.execute("SELECT * FROM reports WHERE id = %s FOR UPDATE", (report_id,)).fetchone()


def files(conn, report_id):
    return conn.execute("""
        SELECT * FROM report_files WHERE report_id = %s ORDER BY kind FOR UPDATE
    """, (report_id,)).fetchall()


def record_state(conn, file, state):
    if state == file["state"]:
        return
    when = sessions.now(conn)
    conn.execute("""
        UPDATE report_files SET state = %s, updated_at = %s,
            missing_at = CASE WHEN %s = 'missing' THEN COALESCE(missing_at, %s) ELSE missing_at END,
            available_at = CASE WHEN %s = 'available' THEN COALESCE(available_at, %s) ELSE available_at END
        WHERE id = %s
    """, (state, when, state, when, state, when, file["id"]))


def inspect_file(conn, storage, file):
    """Caller holds the parent lock. Never interpret paid loss as cleanup."""
    try:
        data = storage.read(file)
    except FileNotFoundError:
        record_state(conn, file, "missing")
    except OSError:
        record_state(conn, file, "invalid")
    else:
        record_state(conn, file, "available")
        return data
    return None


def publish(conn, storage, report):
    if report["publication"] == "ready" or report["cleanup_authorized_at"]:
        return report["publication"] == "ready"
    if sessions.now(conn) >= report["unpaid_deadline"]:
        return False
    ready = True
    for file in files(conn, report["id"]):
        try:
            storage.publish(file)
        except (InvalidFile, UnsafePath):
            record_state(conn, file, "invalid")
            ready = False
        except FileNotFoundError:
            record_state(conn, file, "missing")
            ready = False
        except OSError:
            ready = False
        else:
            record_state(conn, file, "available")
    timestamp = sessions.now(conn)
    conn.execute("""
        UPDATE reports SET publication = %s, published_at = %s, updated_at = %s WHERE id = %s
    """, ("ready" if ready else "failed", timestamp if ready else None, timestamp, report["id"]))
    return ready


def reserved(conn, report_id):
    return conn.execute("""
        SELECT 1 FROM payment_attempts WHERE report_id=%s AND provider='stripe' AND status='pending'
    """, (report_id,)).fetchone() is not None


class Maintenance:
    def __init__(self, connect, storage):
        self.connect = connect
        self.storage = storage
        self.audit_cursor = 0

    def authorize(self, report_id):
        with self.connect() as conn:
            report = report_lock(conn, report_id)
            timestamp = sessions.now(conn)
            if (not report or report["paid_at"] or timestamp < report["unpaid_deadline"]
                    or reserved(conn, report_id)):
                return False
            if not report["cleanup_authorized_at"]:
                conn.execute("""
                    UPDATE reports SET cleanup_authorized_at = %s, updated_at = %s,
                        publication = CASE WHEN publication = 'staged' THEN 'failed' ELSE publication END
                    WHERE id = %s
                """, (timestamp, timestamp, report_id))
                conn.execute("""
                    UPDATE report_files SET state = 'pending', cleanup_authorized_at = %s,
                        next_attempt_at = %s, updated_at = %s WHERE report_id = %s
                """, (timestamp, timestamp, timestamp, report_id))
        # The context has committed. A failed/uncertain commit never reaches deletion.
        return True

    def remove_one(self, report_id, kind):
        with self.connect() as conn:
            report = report_lock(conn, report_id)
            timestamp = sessions.now(conn)
            if (not report or report["paid_at"] or not report["cleanup_authorized_at"]
                    or report["unpaid_deadline"] > timestamp or reserved(conn, report_id)):
                return
            file = conn.execute("""
                SELECT * FROM report_files WHERE report_id = %s AND kind = %s AND state = 'pending'
                    AND cleanup_authorized_at = %s AND next_attempt_at <= %s FOR UPDATE
            """, (report_id, kind, report["cleanup_authorized_at"], timestamp)).fetchone()
            if not file:
                return
            try:
                self.storage.delete(file)
            except OSError as error:
                failure = "unsafe_path" if isinstance(error, UnsafePath) else "io_error"
                retry = timestamp + timedelta(seconds=min(60, 2 ** min(file["cleanup_attempts"] + 1, 6)))
            else:
                failure = retry = None
            conn.execute("""
                UPDATE report_files SET state = %s, cleanup_attempts = cleanup_attempts + 1,
                    last_attempt_at = %s, next_attempt_at = %s, updated_at = %s,
                    cleanup_error = %s, deleted_at = %s WHERE id = %s
            """, ("pending" if failure else "deleted", timestamp, retry, timestamp,
                  failure, None if failure else sessions.now(conn), file["id"]))

    def cleanup(self, report_id):
        if self.authorize(report_id):
            for kind in ("upload", "repair"):
                self.remove_one(report_id, kind)

    def run_once(self, *, audit=False):
        # Bounded work per pass. Each operation rechecks the row after locking.
        with self.connect() as conn:
            timestamp = sessions.now(conn)
            unfinished = conn.execute("""
                SELECT id FROM reports WHERE publication <> 'ready' AND cleanup_authorized_at IS NULL
                    AND unpaid_deadline > %s ORDER BY updated_at LIMIT 16
            """, (timestamp,)).fetchall()
            due = conn.execute("""
                (SELECT id FROM reports WHERE paid_at IS NULL AND cleanup_authorized_at IS NULL
                    AND unpaid_deadline <= %s AND NOT EXISTS (
                        SELECT FROM payment_attempts p WHERE p.report_id=reports.id
                        AND p.provider='stripe' AND p.status='pending')
                    ORDER BY unpaid_deadline LIMIT 32)
                UNION
                (SELECT report_id AS id FROM report_files WHERE state = 'pending'
                    AND next_attempt_at <= %s ORDER BY next_attempt_at LIMIT 64)
            """, (timestamp, timestamp)).fetchall()
            ready = conn.execute("""
                SELECT id FROM reports WHERE publication = 'ready' AND cleanup_authorized_at IS NULL
                    AND id > %s ORDER BY id LIMIT 16
            """, (self.audit_cursor,)).fetchall() if audit else []
        for item in unfinished:
            with self.connect() as conn:
                publish(conn, self.storage, report_lock(conn, item["id"]))
        for item in due:
            self.cleanup(item["id"])
        for item in ready:
            with self.connect() as conn:
                report = report_lock(conn, item["id"])
                if not report["cleanup_authorized_at"]:
                    for file in files(conn, item["id"]):
                        inspect_file(conn, self.storage, file)
        if audit:
            self.audit_cursor = ready[-1]["id"] if len(ready) == 16 else 0
