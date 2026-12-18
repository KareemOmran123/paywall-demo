"""Customer-scoped reports. Explicit actions renew access only on success."""

from datetime import timedelta
from hashlib import sha256
from math import ceil
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from authentication import Authentication
import catalog
from database import get_connection
from diagnostics import analyze, repair_script
from lifecycle import Maintenance, files, inspect_file, publish
from migrate import require_current
import sessions
from sessions import RequestError, authenticated, renew
from storage_files import LIVE, Storage


def lock_operation(conn, key):
    # Serialize retries across sessions before locking a report. A hash
    # collision only serializes unrelated operations. Full keys stay unique.
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (int.from_bytes(key.bytes[:8], signed=True),))


def owned_report(conn, customer, public_id, *, lock=True):
    query = "SELECT * FROM reports WHERE customer_id = %s AND public_id = %s"
    report = conn.execute(query + (" FOR UPDATE" if lock else ""), (customer, public_id)).fetchone()
    if not report:
        raise RequestError(404, "Report not found.")
    return report


def preview(report, states, timestamp):
    paid = report["paid_at"] is not None
    result = {name: report[name] for name in (
        "health_score", "critical_issues", "warnings", "publication", "diagnostic_code",
        "diagnostic_version", "product_name", "price_minor", "currency")}
    result.update(report_id=str(report["public_id"]), created_at=report["created_at"].isoformat(),
                  paid=paid, files=states, purchasable=False)
    if not paid:
        deadline = report["unpaid_deadline"]
        remaining = max(0, ceil((deadline - timestamp).total_seconds()))
        result.update(seconds_remaining=remaining,
                      expiry_duration_seconds=int((deadline - report["created_at"]).total_seconds()),
                      purchasable=remaining > 0 and report["publication"] == "ready"
                      and not report["cleanup_authorized_at"]
                      and states == {"upload": "available", "repair": "available"})
    return result


class Reports:
    def __init__(self, config, *, target="development", schema="public", root=LIVE):
        self.config = config
        self.target = target
        self.schema = schema
        with self.connect() as conn:
            require_current(conn)
        self.auth = Authentication(self)
        self.storage = Storage(target, root)
        self.maintenance = Maintenance(self.connect, self.storage)

    def connect(self):
        return get_connection(self.target, self.schema)

    def list_catalog(self):
        with self.connect() as conn:
            return catalog.listing(conn)

    def diagnostic(self, token, selection=catalog.LEGACY_SELECTION):
        with self.connect() as conn:
            session = authenticated(conn, token, lock=True)
            _, body = catalog.selected(conn, self.storage, *selection)
            renew(conn, session, self.config["auth"])
            return body

    def history(self, token):
        with self.connect() as conn:
            session = authenticated(conn, token)
            diagnostic = catalog.available(conn)
            rows = conn.execute("""
                SELECT r.public_id, r.created_at, r.health_score, r.critical_issues, r.warnings,
                       r.diagnostic_code, r.diagnostic_version, r.product_name, r.price_minor, r.currency,
                       r.publication, r.paid_at, r.unpaid_deadline, r.cleanup_authorized_at,
                       jsonb_object_agg(f.kind, f.state) AS states
                FROM reports r JOIN report_files f ON f.report_id = r.id
                WHERE r.customer_id = %s GROUP BY r.id ORDER BY r.created_at DESC, r.id DESC
            """, (session["customer_id"],)).fetchall()
            timestamp = sessions.now(conn)
            summaries = [preview(row, row["states"], timestamp) for row in rows]
        return dict(customer_id=session["customer_id"], diagnostic_exists=diagnostic, reports=summaries)

    def summary(self, token, public_id, *, select=False):
        with self.connect() as conn:
            session = authenticated(conn, token, lock=select)
            report = owned_report(conn, session["customer_id"], public_id, lock=select)
            if select:
                renew(conn, session, self.config["auth"])
            states = {row["kind"]: row["state"] for row in conn.execute(
                "SELECT kind, state FROM report_files WHERE report_id = %s", (report["id"],))}
            return preview(report, states, sessions.now(conn))

    def upload(self, token, key, body, selection=None):
        if len(body) > self.config["uploads"]["max_size_mb"] * 1024 * 1024:
            raise RequestError(413, "File too large.")

        staged = []
        try:
            with self.connect() as conn:
                session = authenticated(conn, token, lock=True)
                lock_operation(conn, key)
                prior = conn.execute("""
                    SELECT r.public_id, r.customer_id, f.sha256, r.diagnostic_code, r.diagnostic_version
                    FROM reports r
                    JOIN report_files f ON f.report_id = r.id AND f.kind = 'upload'
                    WHERE r.upload_key = %s
                """, (key,)).fetchone()
                if prior:
                    saved = (prior["diagnostic_code"], prior["diagnostic_version"])
                    # A request accepted before 005 had no selection headers.
                    # Only an exact replay may resolve to that historical v1.
                    matches = (saved == selection if selection is not None
                               else saved in (("fragmentation", 1), catalog.LEGACY_SELECTION))
                    if (prior["customer_id"] != session["customer_id"]
                            or prior["sha256"] != sha256(body).digest() or not matches):
                        raise RequestError(409, "Upload key unavailable.")
                    public_id = prior["public_id"]
                else:
                    # An accepted retry uses the original snapshot and staged bytes.
                    # Only a new operation runs today's diagnostic rules.
                    product, _ = catalog.selected(conn, self.storage, *(selection or catalog.LEGACY_SELECTION))
                    rules = (self.config["diagnostics"] if product["evaluator"] == "fragmentation-v1"
                             else product["processing"])
                    try:
                        result = analyze(body, rules, code=product["product_code"],
                                         version=product["version"], evaluator=product["evaluator"])
                    except (ValueError, RecursionError):
                        raise RequestError(400, "Invalid diagnostic JSON. Check the product and version.") from None
                    public_id = uuid4()
                    for kind, data in (("upload", body), ("repair", repair_script(public_id, result))):
                        file = dict(kind=kind, storage_key=uuid4(),
                                    expected_size=len(data), sha256=sha256(data).digest())
                        self.storage.stage(file, data)
                        staged.append(file)
                    authenticated(conn, token)
                    self._insert(conn, session["customer_id"], public_id, key, product, result, staged)
        except (psycopg.Error, OSError, RuntimeError, RequestError):
            if not staged or not self._committed(key, staged):
                raise
        with self.connect() as conn:
            session = authenticated(conn, token, lock=True)
            report = owned_report(conn, session["customer_id"], public_id)
            ready = publish(conn, self.storage, report)
            if ready:
                renew(conn, session, self.config["auth"])
        if not ready:
            raise RequestError(503, "Report saved. File publication incomplete. Check history or retry.")
        return {"report_id": str(public_id), "message": "Report saved."}

    def _insert(self, conn, customer, public_id, key, product, result, staged):
        timestamp = sessions.now(conn)
        deadline = timestamp + timedelta(seconds=self.config["reports"]["unpaid_expiry_seconds"])
        report_id = conn.execute("""
            INSERT INTO reports (public_id, upload_key, customer_id, diagnostic_code,
                diagnostic_version, result_schema_version, result, health_score, critical_issues,
                warnings, unpaid_deadline, created_at, product_name, price_minor, currency)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
        """, (public_id, key, customer, result["diagnostic_code"], result["diagnostic_version"],
              result["result_schema_version"], Jsonb(result), result["health_score"],
              result["critical_issues"], result["warnings"], deadline, timestamp,
              product["name"], product["price_minor"], product["currency"])).fetchone()["id"]
        for file in staged:
            conn.execute("""
                INSERT INTO report_files (report_id, kind, storage_key, expected_size, sha256)
                VALUES (%(report_id)s, %(kind)s, %(storage_key)s, %(expected_size)s, %(sha256)s)
            """, dict(file, report_id=report_id))

    def _committed(self, key, staged):
        # A lost COMMIT reply is ambiguous. Wait for the original transaction
        # and never remove anything if PostgreSQL still cannot confirm ownership.
        with self.connect() as conn:
            lock_operation(conn, key)
            keys = [file["storage_key"] for file in staged]
            linked = conn.execute("""
                SELECT f.storage_key, r.upload_key FROM report_files f JOIN reports r ON r.id = f.report_id
                WHERE f.storage_key = ANY(%s)
            """, (keys,)).fetchall()
            if linked:
                return len(linked) == 2 and all(row["upload_key"] == key for row in linked)
            for file in staged:
                self.storage.path(file, staged=True).unlink(missing_ok=True)
            return False

    def results(self, token, public_id, *, explicit):
        with self.connect() as conn:
            session = authenticated(conn, token, lock=explicit)
            report = owned_report(conn, session["customer_id"], public_id, lock=explicit)
            if not report["paid_at"]:
                raise RequestError(403, "Payment required.")
            if explicit:
                renew(conn, session, self.config["auth"])
            return report["result"]

    def download(self, token, public_id):
        with self.connect() as conn:
            session = authenticated(conn, token, lock=True)
            report = owned_report(conn, session["customer_id"], public_id)
            if not report["paid_at"]:
                raise RequestError(403, "Payment required.")
            repair = next(f for f in files(conn, report["id"]) if f["kind"] == "repair")
            body = inspect_file(conn, self.storage, repair)
            if body is not None:
                renew(conn, session, self.config["auth"])
        if body is None:
            raise RequestError(409, "Repair unavailable. Purchased findings remain accessible.")
        return body

    def pay(self, token, public_id, key):
        with self.connect() as conn:
            session = authenticated(conn, token, lock=True)
            lock_operation(conn, key)
            report = owned_report(conn, session["customer_id"], public_id)
            prior = conn.execute("""
                SELECT report_id, status, failure_code FROM payment_attempts WHERE idempotency_key = %s
            """, (key,)).fetchone()
            if prior and (prior["report_id"] != report["id"] or prior["status"] not in ("succeeded", "failed")):
                raise RequestError(409, "Purchase unavailable.")
            if prior and prior["status"] == "failed":
                # A later purchase with a different key cannot change this attempt.
                failure = prior["failure_code"]
            elif report["paid_at"]:
                return False
            else:
                failure = self._purchase(conn, report, key)
                if not failure:
                    renew(conn, session, self.config["auth"])
        if failure:
            raise RequestError(409, "Purchase unavailable. Upload a new diagnostic output.")
        return True

    def _purchase(self, conn, report, key):
        failure = None
        if report["cleanup_authorized_at"]:
            failure = "cleanup"
        elif sessions.now(conn) >= report["unpaid_deadline"]:
            failure = "expired"
        elif report["publication"] != "ready":
            failure = "unavailable"
        else:
            linked = files(conn, report["id"])
            valid = [inspect_file(conn, self.storage, file) is not None for file in linked]
            if len(valid) != 2 or not all(valid):
                failure = "unavailable"
        timestamp = sessions.now(conn)
        if not failure and timestamp >= report["unpaid_deadline"]:
            failure = "expired"
        conn.execute("""
            INSERT INTO payment_attempts
                (report_id, idempotency_key, amount_minor, currency, status, failure_code,
                 created_at, completed_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (report["id"], key, report["price_minor"], report["currency"],
              "failed" if failure else "succeeded", failure,
              timestamp, timestamp, timestamp))
        if not failure:
            conn.execute("UPDATE reports SET paid_at = %s, updated_at = %s WHERE id = %s",
                         (timestamp, timestamp, report["id"]))
        return failure
