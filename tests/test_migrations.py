from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Barrier
import shutil
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb
import pytest

from database import get_connection
from diagnostics import analyze, repair_script
from migrate import migrate, migrations, MIGRATIONS, require_current
from reports import Reports
from server import CONFIG
import sessions


def ledger(schema):
    with get_connection("test", schema) as conn:
        return conn.execute("SELECT * FROM schema_migrations ORDER BY version").fetchall()


def assert_current(schema):
    rows = ledger(schema)
    assert [row["version"] for row in rows] == [1, 2, 3, 4]
    assert [row["name"] for row in rows] == ["core", "integrity_constraints", "email_infrastructure", "customer_auth"]
    assert [row["checksum"] for row in rows[:3]] == [
        "65eab8605d081f92e11aeac04f47d78c4e98e4f9c7fac8a7d09fcb84349b4ddf",
        "d6ebf6b888e5afe7fcb1df53cdc969087d68c1f6b236411f488dfdaa55ae8580",
        "cf79eb3d2b5a68d98e59a4d9ffeb414da14fed2053f375a9e8440d5e2031761e",
    ]
    assert [row["checksum"] for row in rows] == [entry[1] for entry in migrations().values()]
    with get_connection("test", schema) as conn:
        require_current(conn)


def test_fresh_repeat_and_checksum(empty_schema, tmp_path):
    assert migrate("test", empty_schema) == 4
    original = ledger(empty_schema)
    assert migrate("test", empty_schema) == 0
    assert_current(empty_schema)
    assert ledger(empty_schema) == original
    shutil.copytree(MIGRATIONS, tmp_path, dirs_exist_ok=True)
    (tmp_path / "001_core.sql").write_text("SELECT 1")
    with pytest.raises(RuntimeError, match="checksum"):
        migrate("test", empty_schema, tmp_path)
    assert ledger(empty_schema) == original


def insert_purchase(conn, sample, code="fragmentation", *, guest_token=None, paid=True, storage=None):
    """Seed a complete legacy report using only version 001 columns."""
    guest = sessions.owner(conn, guest_token or sessions.create_guest(conn))
    public_id = uuid4()
    result = analyze(sample, CONFIG["diagnostics"])
    result["diagnostic_code"] = code
    created = sessions.now(conn)
    parent = conn.execute("""
        INSERT INTO reports (public_id, upload_key, guest_session_id, diagnostic_code,
            diagnostic_version, result_schema_version, result, health_score, critical_issues,
            warnings, created_at, unpaid_deadline, publication, published_at, paid_at)
        VALUES (%s, gen_random_uuid(), %s, %s, 1, 1, %s, %s, %s, %s, %s,
                %s + interval '60 seconds', 'ready', %s, %s) RETURNING id
    """, (public_id, guest, code, Jsonb(result), result["health_score"],
          result["critical_issues"], result["warnings"], created, created, created,
          created if paid else None)).fetchone()["id"]
    for kind, data in (("upload", sample), ("repair", repair_script(public_id, result))):
        file = conn.execute("""
            INSERT INTO report_files (report_id, kind, storage_key, state, expected_size,
                                      sha256, created_at, available_at)
            VALUES (%s, %s, gen_random_uuid(), 'available', %s, %s, %s, %s) RETURNING *
        """, (parent, kind, len(data), sha256(data).digest(), created, created)).fetchone()
        if storage:
            storage.path(file).write_bytes(data)
    if paid:
        conn.execute("""
            INSERT INTO payment_attempts (report_id, idempotency_key, status, amount_minor, currency,
                                          created_at, completed_at)
            VALUES (%s, gen_random_uuid(), 'succeeded', 5000, 'USD', %s, %s)
        """, (parent, created, created))
    return public_id


def purchase_rows(schema):
    with get_connection("test", schema) as conn:
        return conn.execute("""
            SELECT to_jsonb(g) AS guest, to_jsonb(r) AS report, to_jsonb(f) AS file,
                   to_jsonb(p) AS payment
            FROM guest_sessions g JOIN reports r ON r.guest_session_id = g.id
            JOIN report_files f ON f.report_id = r.id
            LEFT JOIN payment_attempts p ON p.report_id = r.id ORDER BY f.id
        """).fetchall()


@pytest.mark.parametrize("version", [1, 2, 3])
def test_upgrade_preserves_existing_purchase(empty_schema, tmp_path, root, sample, version):
    shutil.copy(MIGRATIONS / "001_core.sql", tmp_path)
    if version == 3:
        shutil.copy(MIGRATIONS / "003_email_infrastructure.sql", tmp_path)
    if version >= 2:
        shutil.copy(MIGRATIONS / "002_integrity_constraints.sql", tmp_path)
    assert migrate("test", empty_schema, tmp_path) == version
    initial = ledger(empty_schema)
    with get_connection("test", empty_schema) as conn:
        insert_purchase(conn, sample)
        insert_purchase(conn, sample, paid=False)
    before = purchase_rows(empty_schema)
    assert len(before) == 4 and before[0]["payment"] and before[-1]["payment"] is None
    with pytest.raises(RuntimeError, match="migrations required"):
        Reports(CONFIG, target="test", schema=empty_schema, root=root)
    assert not list(root.iterdir())
    assert ledger(empty_schema) == initial
    assert migrate("test", empty_schema) == 4 - version
    assert_current(empty_schema)
    assert ledger(empty_schema)[:version] == initial
    assert migrate("test", empty_schema) == 0
    for row in before:
        row["report"].update(customer_id=None, original_guest_id=None, transferred_at=None)
    assert purchase_rows(empty_schema) == before


def test_invalid_legacy_record_aborts_upgrade_without_data_loss(empty_schema, tmp_path, sample):
    shutil.copy(MIGRATIONS / "001_core.sql", tmp_path)
    assert migrate("test", empty_schema, tmp_path) == 1
    with get_connection("test", empty_schema) as conn:
        insert_purchase(conn, sample, code=" ")
    original = ledger(empty_schema)
    before = purchase_rows(empty_schema)
    with pytest.raises(psycopg.errors.CheckViolation) as error:
        migrate("test", empty_schema)
    assert error.value.diag.constraint_name == "reports_diagnostic_code_nonblank"
    assert ledger(empty_schema) == original
    assert purchase_rows(empty_schema) == before


def test_email_ddl_failure_preserves_002(empty_schema, tmp_path, sample):
    for name in ("001_core.sql", "002_integrity_constraints.sql"):
        shutil.copy(MIGRATIONS / name, tmp_path)
    assert migrate("test", empty_schema, tmp_path) == 2
    with get_connection("test", empty_schema) as conn:
        insert_purchase(conn, sample)
    initial, before = ledger(empty_schema), purchase_rows(empty_schema)
    # Inject a failure after the new DDL in an unapplied, disposable copy.
    name = "003_email_infrastructure.sql"
    body = (MIGRATIONS / name).read_text(encoding="utf-8")
    (tmp_path / name).write_text(body + "\nSELECT 1 / 0;", encoding="utf-8")
    with pytest.raises(psycopg.errors.DivisionByZero):
        migrate("test", empty_schema, tmp_path)
    with get_connection("test", empty_schema) as conn:
        for table in ("email_messages", "email_delivery_attempts"):
            assert conn.execute("SELECT to_regclass(%s) AS t", (table,)).fetchone()["t"] is None
    assert ledger(empty_schema) == initial and purchase_rows(empty_schema) == before
    assert migrate("test", empty_schema) == 2
    assert_current(empty_schema)


@pytest.mark.parametrize("code", ["", "   ", "\t\r\n ", "\u00a0\u2003"])
def test_blank_code_rejected(schema, sample, code):
    with get_connection("test", schema) as conn:
        with pytest.raises(psycopg.errors.CheckViolation) as error, conn.transaction():
            insert_purchase(conn, sample, code)
        assert error.value.diag.constraint_name == "reports_diagnostic_code_nonblank"
        insert_purchase(conn, sample)


def test_failed_batch_rolls_back_and_reapplies(empty_schema, tmp_path):
    shutil.copytree(MIGRATIONS, tmp_path, dirs_exist_ok=True)
    (tmp_path / "005_bad.sql").write_text("SELECT 1 / 0")
    with pytest.raises(psycopg.errors.DivisionByZero):
        migrate("test", empty_schema, tmp_path)
    with get_connection("test", empty_schema) as conn:
        assert not conn.execute("SELECT to_regclass('schema_migrations') AS ledger").fetchone()["ledger"]
        assert not conn.execute("SELECT to_regclass('reports') AS reports").fetchone()["reports"]
        assert not conn.execute("SELECT to_regclass('email_messages') AS mail").fetchone()["mail"]
    assert migrate("test", empty_schema) == 4
    assert_current(empty_schema)
    original = ledger(empty_schema)
    with pytest.raises(psycopg.errors.DivisionByZero):
        migrate("test", empty_schema, tmp_path)
    assert ledger(empty_schema) == original


def test_concurrent_migration(empty_schema):
    start = Barrier(2)

    def run():
        start.wait(timeout=10)
        return migrate("test", empty_schema)

    with ThreadPoolExecutor(2) as pool:
        assert sorted(f.result() for f in [pool.submit(run), pool.submit(run)]) == [0, 4]
    assert_current(empty_schema)


def test_rollback_disposable_schema_and_reapply(schema):
    from conftest import schema_ddl

    with get_connection("test") as conn:
        schema_ddl(conn, schema, drop=True)
        schema_ddl(conn, schema)
    assert migrate("test", schema) == 4
    assert_current(schema)


def test_auth_ddl_failure_preserves_003(empty_schema, tmp_path, sample):
    for path in sorted(MIGRATIONS.glob("*.sql"))[:3]:
        shutil.copy(path, tmp_path)
    assert migrate("test", empty_schema, tmp_path) == 3
    with get_connection("test", empty_schema) as conn:
        insert_purchase(conn, sample)
        insert_purchase(conn, sample, paid=False)
    initial, before = ledger(empty_schema), purchase_rows(empty_schema)
    name = "004_customer_auth.sql"
    body = (MIGRATIONS / name).read_text(encoding="utf-8")
    (tmp_path / name).write_text(body + "\nSELECT 1 / 0;", encoding="utf-8")
    with pytest.raises(psycopg.errors.DivisionByZero):
        migrate("test", empty_schema, tmp_path)
    assert ledger(empty_schema) == initial and purchase_rows(empty_schema) == before
    with get_connection("test", empty_schema) as conn:
        for table in ("customers", "customer_sessions", "verification_challenges"):
            assert conn.execute("SELECT to_regclass(%s) AS t", (table,)).fetchone()["t"] is None
        with pytest.raises(psycopg.errors.CheckViolation, match="Immutable report"), conn.transaction():
            conn.execute("UPDATE reports SET guest_session_id = NULL")
    assert migrate("test", empty_schema) == 1
    assert_current(empty_schema)
