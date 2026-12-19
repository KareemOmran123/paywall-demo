"""Catalog publication, frozen report contracts and per-product lifecycle."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

import catalog
from conftest import customer_token
from fake_stripe import purchase
from sessions import RequestError
from storage_files import InvalidFile
from test_concurrency import wait_for_blocked
from test_lifecycle import restart

SECURITY = ("security", 1)
INDEX = ("fragmentation", 2)
SECURITY_DATA = Path("samples/security-v1.json").read_bytes()
RULES = {"critical_score_deduction": 25, "warning_score_deduction": 10}


def draft(conn, storage, *, code="security", version=2, data=b"-- fictional demo", rules=RULES):
    catalog.add_draft(conn, storage, code, version, "new.sql", data, "security-v1", rules)


def test_seed_and_integrity(app):
    performance, security = app.list_catalog()["categories"]
    for category, name, product_name, selection in [
        (performance, "Performance", "Index Fragmentation Analysis", INDEX),
        (security, "Security", "Database Security Assessment", SECURITY)
    ]:
        assert category["name"] == name and category["code"] == name.lower()
        product, = category["products"]
        assert product == dict(code=selection[0], version=selection[1], name=product_name,
                               description=product["description"], price_minor=5000, currency="USD")
        assert product["description"]
    with app.connect() as conn:
        versions = conn.execute("SELECT * FROM diagnostic_script_versions").fetchall()
        assert len(versions) == 3
        for version in versions:
            data = app.storage.read_script(version)
            assert sha256(data).digest() == version["artifact_sha256"]
            assert version["published_at"]
            assert version["active"] == (version["artifact_name"] != "fragmentation-v1.sql")
            assert bool(version["activated_at"]) == version["active"]
        for error, operation in [
            (psycopg.errors.UniqueViolation, lambda: catalog.create_category(conn, "security", "New", 1)),
            (psycopg.errors.UniqueViolation, lambda: catalog.create_category(conn, "new", "Security", 1)),
            (psycopg.errors.UniqueViolation, lambda: catalog.create_product(
                conn, "security", "performance", "New", "Demo", 100)),
            (psycopg.errors.ForeignKeyViolation, lambda: catalog.create_product(
                conn, "new", "absent", "New", "Demo", 100)),
            (psycopg.errors.CheckViolation, lambda: conn.execute("UPDATE diagnostic_products SET price_minor=0")),
            (psycopg.errors.ForeignKeyViolation, lambda: draft(conn, app.storage, code="absent")),
            (psycopg.errors.UniqueViolation, lambda: draft(conn, app.storage, version=1)),
            (psycopg.errors.UniqueViolation, lambda: conn.execute("""
                UPDATE diagnostic_script_versions SET active=true, activated_at=now()
                WHERE product_code='fragmentation' AND version=1""")),
        ]:
            with pytest.raises(error), conn.transaction():
                operation()
        for statement in (
            "UPDATE diagnostic_script_versions SET published_at=NULL",
            "UPDATE diagnostic_script_versions SET artifact_sha256=sha256('test')",
            "UPDATE diagnostic_script_versions SET processing='{}'",
            "UPDATE diagnostic_script_versions SET evaluator='other'",
            "UPDATE diagnostic_script_versions SET version=99",
            "DELETE FROM diagnostic_script_versions",
        ):
            with pytest.raises(psycopg.errors.CheckViolation, match="Immutable published"), conn.transaction():
                conn.execute(statement)
        assert all(app.storage.read_script(row) for row in versions)


@pytest.mark.parametrize("price", [0, -1, 1.5, 2147483648, True, "5000"])
def test_minor_units_are_positive_integers(price):
    with pytest.raises(ValueError, match="USD cents"):
        catalog.create_product(None, "new", "performance", "New", "Demo", price)


def test_failed_draft_write_rolls_back_even_when_caught(app, monkeypatch):
    def fail(_):
        raise OSError("disk full")

    monkeypatch.setattr("storage_files.os.fsync", fail)
    with app.connect() as conn:
        with pytest.raises(OSError, match="disk full"):
            draft(conn, app.storage)
        assert not conn.execute("SELECT * FROM diagnostic_script_versions WHERE published_at IS NULL").fetchall()
    assert not (app.storage.root / "diagnostic_scripts/security-v2.sql").exists()


def test_database_refuses_invented_report_price_or_draft(app, report):
    with app.connect() as conn:
        catalog.add_draft(conn, app.storage, "fragmentation", 3, "example.sql", b"-- demo",
                          "fragmentation-v1", {"source": "diagnostics"})
        for version, price in [(2, 1), (3, 5000)]:
            with pytest.raises(psycopg.errors.CheckViolation, match="Invalid report contract"), conn.transaction():
                conn.execute("""
                    INSERT INTO reports (public_id, upload_key, customer_id, diagnostic_code,
                        diagnostic_version, result_schema_version, result, health_score, critical_issues,
                        warnings, unpaid_deadline, created_at, product_name, price_minor, currency)
                    SELECT gen_random_uuid(), gen_random_uuid(), customer_id, diagnostic_code,
                        %s, result_schema_version, result || jsonb_build_object('diagnostic_version', %s::int),
                        health_score, critical_issues, warnings, unpaid_deadline, created_at, product_name, %s, currency
                    FROM reports WHERE public_id=%s
                """, (version, version, price, report))


def test_future_category_product_draft_publish_and_activation(app, token, sample):
    with app.connect() as conn:
        catalog.create_category(conn, "audit", "Audit", 1, "New category")
        catalog.create_product(conn, "audit-demo", "audit", "Audit demo", "Example", 1234)
        draft(conn, app.storage, code="audit-demo")
        with pytest.raises(ValueError, match="Publish"):
            catalog.activate(conn, app.storage, "audit-demo", 2)
        for change in ["active=true", "artifact_name='../x'", "evaluator='other'", "processing='{}'",
                       """processing='{"critical_score_deduction":"1","warning_score_deduction":1}'"""]:
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute("UPDATE diagnostic_script_versions SET " + change + " WHERE product_code='audit-demo'")
    selection = ("audit-demo", 2)
    assert len(app.list_catalog()["categories"]) == 2
    with app.connect() as conn:
        catalog.publish(conn, app.storage, *selection)
        catalog.activate(conn, app.storage, *selection)
    with pytest.raises(RequestError):
        app.diagnostic(token, selection)
    with app.connect() as conn:
        catalog.update_product(conn, "audit-demo", "Audit demo", "Updated", 1234, True)
    assert app.list_catalog()["categories"][0]["name"] == "Audit"
    assert app.diagnostic(token, selection) == b"-- fictional demo"
    for invalid in (sample, SECURITY_DATA):
        with pytest.raises(RequestError, match="Invalid diagnostic"):
            app.upload(token, uuid4(), invalid, selection)
    body = json.dumps(dict(json.loads(SECURITY_DATA), diagnostic_code="audit-demo", diagnostic_version=2)).encode()
    report = app.upload(token, uuid4(), body, selection)["report_id"]
    assert app.summary(token, report)["price_minor"] == 1234
    with app.connect() as conn:
        catalog.update_category(conn, "audit", "Audit", 1, "New category", False)
    assert len(app.list_catalog()["categories"]) == 2
    with pytest.raises(RequestError):
        app.upload(token, uuid4(), body, selection)
    assert purchase(app, token, report, uuid4())
    assert b"audit-demo v2" in app.download(token, report)


def test_corrupt_draft_cannot_publish_or_activate(app):
    with app.connect() as conn:
        draft(conn, app.storage)
        row = conn.execute("SELECT * FROM diagnostic_script_versions WHERE published_at IS NULL").fetchone()
        path = app.storage.script_path(row)
        original = path.read_bytes()
        path.write_bytes(b"x" * len(original))
        with pytest.raises(InvalidFile):
            catalog.publish(conn, app.storage, "security", 2)
        path.write_bytes(original)
        catalog.publish(conn, app.storage, "security", 2)
        path.unlink()
        with pytest.raises(FileNotFoundError):
            catalog.activate(conn, app.storage, "security", 2)
    assert app.list_catalog()["categories"][1]["products"][0]["version"] == 1


def test_contract_frozen_across_repricing_activation_deactivation_and_restart(app, token, clock):
    key = uuid4()
    report = app.upload(token, key, SECURITY_DATA, SECURITY)["report_id"]
    with app.connect() as conn:
        before = conn.execute("SELECT * FROM reports").fetchone()
        draft(conn, app.storage, rules=dict(RULES, critical_score_deduction=5))
        catalog.publish(conn, app.storage, "security", 2)
        catalog.activate(conn, app.storage, "security", 2)
        catalog.update_product(conn, "security", "Updated demo", "New price", 8137, True)
    clock.advance(7)
    with pytest.raises(RequestError, match="active"):
        app.upload(token, uuid4(), SECURITY_DATA, SECURITY)
    with pytest.raises(RequestError, match="key"):
        app.upload(token, key, SECURITY_DATA, ("security", 2))
    assert app.upload(token, key, SECURITY_DATA, SECURITY)["report_id"] == report
    output = json.dumps(dict(json.loads(SECURITY_DATA), diagnostic_version=2)).encode()
    newer = app.upload(token, uuid4(), output, ("security", 2))["report_id"]
    with app.connect() as conn:
        assert conn.execute("SELECT * FROM reports WHERE public_id=%s", (report,)).fetchone() == before
        catalog.update_product(conn, "security", "New price", "Inactive", 100, False)
    app = restart(app)
    assert len(app.list_catalog()["categories"]) == 1
    old = app.summary(token, report)
    assert old["product_name"] == "Database Security Assessment" and old["seconds_remaining"] == 53
    assert old["price_minor"] == 5000 and old["diagnostic_version"] == 1
    new = app.summary(token, newer)
    assert new["product_name"] == "Updated demo" and new["price_minor"] == 8137
    assert new["health_score"] == 80 and new["diagnostic_version"] == 2
    for public_id in (newer, report):
        assert purchase(app, token, public_id, uuid4())
    assert app.results(token, report, explicit=True) == before["result"]
    assert b"security v1" in app.download(token, report)
    assert b"security v2" in app.download(token, newer)
    with app.connect() as conn:
        assert conn.execute("SELECT amount_minor, currency FROM payment_attempts ORDER BY id").fetchall() == [
            dict(amount_minor=8137, currency="USD"), dict(amount_minor=5000, currency="USD")]
        for statement in (
            "UPDATE reports SET price_minor=1", "UPDATE reports SET product_name='x'",
            "UPDATE reports SET diagnostic_version=5", "UPDATE reports SET currency='EUR'",
            "UPDATE reports SET diagnostic_code='fragmentation'", "UPDATE reports SET result='{}'",
            "UPDATE payment_attempts SET amount_minor=1", "DELETE FROM payment_attempts",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute(statement)
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute("""
                INSERT INTO payment_attempts (report_id, idempotency_key, status, amount_minor, currency, created_at)
                SELECT id, gen_random_uuid(), 'pending', 5000, 'USD', created_at FROM reports WHERE price_minor=8137
            """)


@pytest.mark.parametrize("paid_selection", [SECURITY, INDEX])
def test_paid_and_expired_files_independent(app, token, sample, clock, paid_selection):
    ids = {choice: app.upload(token, uuid4(), data, choice)["report_id"]
           for choice, data in ((SECURITY, SECURITY_DATA), (INDEX, sample))}
    paid = ids[paid_selection]
    unpaid = ids[INDEX if paid_selection == SECURITY else SECURITY]
    purchase(app, token, paid, uuid4())
    other = customer_token(app)
    for operation in [lambda: app.results(other, paid, explicit=False), lambda: app.download(other, paid),
                      lambda: app.checkout(other, unpaid, uuid4()), lambda: app.summary(other, unpaid)]:
        with pytest.raises(RequestError) as denied:
            operation()
        assert denied.value.status == 404
    clock.advance(61)
    app = restart(app)
    assert len(app.history(token)["reports"]) == 2
    assert app.summary(token, unpaid)["files"] == {"upload": "deleted", "repair": "deleted"}
    assert app.download(token, paid)
    with pytest.raises(RequestError):
        app.checkout(token, unpaid, uuid4())
    with app.connect() as conn:
        for row in conn.execute("SELECT f.*,r.public_id,r.result FROM report_files f JOIN reports r ON f.report_id=r.id"):
            assert row["result"]["issues"]
            assert app.storage.path(row).exists() == (str(row["public_id"]) == paid)


def test_deactivation_while_new_upload_waits_fails_closed(app, token, sample):
    with ThreadPoolExecutor(1) as pool:
        with app.connect() as conn:
            catalog.update_product(conn, "fragmentation", "Index", "Disabled", 1000, False)
            blocked = pool.submit(app.upload, token, uuid4(), sample)
            wait_for_blocked(conn, conn.info.backend_pid)
        with pytest.raises(RequestError, match="active"):
            blocked.result()
    assert not app.history(token)["reports"]
    assert not list((app.storage.root / "repair_scripts").iterdir())
