"""Explicit, atomic SQL migrations for a single verified local database."""

import argparse
import hashlib
from pathlib import Path
import re

import psycopg

from database import get_connection, verify_connection

MIGRATIONS = Path(__file__).parent / "migrations"
LOCK = 3203141592


def migrations(folder=MIGRATIONS):
    versions = {}
    for path in folder.glob("*.sql"):
        match = re.fullmatch(r"([0-9]{3})_([a-z][a-z0-9_]*)\.sql", path.name)
        if not match or not (version := int(match[1])) or version in versions:
            raise RuntimeError("Invalid or duplicate migration version.")
        body = path.read_text(encoding="utf-8")
        checksum = hashlib.sha256(body.encode()).hexdigest()
        versions[version] = (match[2], checksum, body)
    if not versions or sorted(versions) != list(range(1, len(versions) + 1)):
        raise RuntimeError("Missing migration version.")
    return dict(sorted(versions.items()))


def pending(conn, files):
    applied = []
    if conn.execute("SELECT to_regclass('schema_migrations') AS ledger").fetchone()["ledger"]:
        applied = conn.execute("""
            SELECT version, name, checksum FROM schema_migrations ORDER BY version
        """).fetchall()
    expected = [{"version": v, "name": name, "checksum": digest}
                for v, (name, digest, _) in files.items()]
    if applied != expected[:len(applied)]:
        raise RuntimeError("Unknown migration or changed migration name/checksum.")
    return expected[len(applied):]


def require_current(conn):
    if pending(conn, migrations()):
        raise RuntimeError("Database migrations required. Run migrate.py after review.")
    for table in ("guest_sessions", "reports", "report_files", "payment_attempts",
                  "email_messages", "email_delivery_attempts", "customers",
                  "customer_sessions", "verification_challenges", "diagnostic_categories",
                  "diagnostic_products", "diagnostic_script_versions", "payment_events", "purchase_fulfillment"):
        if not conn.execute("SELECT to_regclass(%s) AS name", (table,)).fetchone()["name"]:
            raise RuntimeError("Incomplete database schema.")
    guards = conn.execute("""
        SELECT count(*) AS total FROM pg_trigger
        WHERE tgenabled IN ('O', 'A') AND (tgrelid, tgname) IN (
            ('reports'::regclass, 'immutable_report'),
            ('reports'::regclass, 'verify_contract'),
            ('reports'::regclass, 'immutable_contract'),
            ('payment_attempts'::regclass, 'immutable_payment'),
            ('reports'::regclass, 'report_reservation'),
            ('payment_attempts'::regclass, 'payment_reservation'),
            ('diagnostic_script_versions'::regclass, 'immutable_script'),
            ('reports'::regclass, 'report_consistency'),
            ('report_files'::regclass, 'file_consistency'),
            ('payment_attempts'::regclass, 'payment_consistency'),
            ('email_messages'::regclass, 'email_consistency'),
            ('email_delivery_attempts'::regclass, 'attempt_consistency'))
    """).fetchone()
    if guards["total"] != 12:
        raise RuntimeError("Database consistency checks are missing or disabled.")


def migrate(target, schema="public", folder=MIGRATIONS):
    files = migrations(folder)
    with get_connection(target, schema) as conn:
        verify_connection(conn, target)
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK,))
        todo = pending(conn, files)
        for entry in todo:
            conn.execute(files[entry["version"]][2])
            conn.execute("""
                INSERT INTO schema_migrations (version, name, checksum)
                VALUES (%(version)s, %(name)s, %(checksum)s)
            """, entry)
    return len(todo)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True, choices=("development", "test"))
    args = parser.parse_args()
    try:
        count = migrate(args.target)
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except (psycopg.Error, OSError, UnicodeError):
        raise SystemExit("Migration failed. Check the local service, schema and migration files.") from None
    print(f"Verified {args.target} database. Applied {count} migration(s).")
