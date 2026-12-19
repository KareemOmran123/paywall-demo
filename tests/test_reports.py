from datetime import timedelta
from hashlib import sha256
from unittest.mock import patch
from uuid import uuid4

import psycopg
import pytest

from conftest import customer_token
from diagnostics import analyze
from reports import Reports
from fake_stripe import purchase
from sessions import RequestError

LIFETIME = timedelta(days=1)


def test_session_digest_and_revoke(app, token, clock):
    with app.connect() as conn:
        row = conn.execute("SELECT * FROM customer_sessions").fetchone()
        assert row["token_hash"] == sha256(token.encode()).digest()
        assert token not in str(row)
        assert row["expires_at"] == clock.value + LIFETIME
        conn.execute("UPDATE customer_sessions SET revoked_at = clock_timestamp()")
    for invalid in (token, token[:-1], "A" * 43):
        with pytest.raises(RequestError, match="verify"):
            app.history(invalid)


def test_renewal_and_exact_expiry(app, token, report, clock):
    purchase(app, token, report, uuid4())
    clock.advance(LIFETIME.total_seconds() - 0.001)
    assert app.history(token)["reports"][0]["paid"]
    app.summary(token, report, select=True)
    clock.advance(LIFETIME.total_seconds() - 0.001)
    assert app.history(token)["reports"]
    clock.advance(0.001)
    with pytest.raises(RequestError):
        app.summary(token, report, select=True)
    with pytest.raises(RequestError):
        app.history(None)
    assert not app.history(customer_token(app))["reports"]
    app.maintenance.run_once(audit=True)
    with app.connect() as conn:
        assert conn.execute("SELECT paid_at FROM reports").fetchone()["paid_at"]
        assert all(app.storage.path(f).is_file() for f in conn.execute("SELECT * FROM report_files"))


def test_snapshot_restart_and_isolation(app, token, report, sample, clock):
    expected = analyze(sample, app.config["diagnostics"], version=2)
    purchase(app, token, report, uuid4())
    app.config["diagnostics"]["critical_threshold"] = 95
    app.config["reports"]["unpaid_expiry_seconds"] = 120
    clock.advance(1)
    second = app.upload(token, uuid4(), sample)["report_id"]
    other = customer_token(app)
    restarted = Reports(app.config, target="test", root=app.storage.root, schema=app.schema)
    assert restarted.results(token, report, explicit=True) == expected
    assert restarted.download(token, report).startswith(b"-- Database Repair")
    summaries = restarted.history(token)["reports"]
    assert [s["report_id"] for s in summaries] == [second, report]
    assert summaries[0]["seconds_remaining"] == 120
    assert "seconds_remaining" not in summaries[1]
    for operation in [lambda: app.results(token, second, explicit=True),
                      lambda: app.download(token, second)]:
        with pytest.raises(RequestError) as denied:
            operation()
        assert denied.value.status == 403
    for operation in [lambda: app.checkout(other, report, uuid4()),
                      lambda: app.summary(other, second, select=True),
                      lambda: app.download(other, report),
                      lambda: app.results(other, report, explicit=False),
                      lambda: app.summary(token, uuid4())]:
        with pytest.raises(RequestError) as denied:
            operation()
        assert denied.value.status == 404


def test_upload_retry(app, token, sample):
    key = uuid4()
    original = app.upload(token, key, sample)
    assert app.upload(token, key, sample) == original
    for guest, body in [(token, sample + b" "), (customer_token(app), sample)]:
        with pytest.raises(RequestError) as conflict:
            app.upload(guest, key, body)
        assert conflict.value.status == 409
    assert len(app.history(token)["reports"]) == 1


@pytest.mark.parametrize("interrupted", [False, True])
def test_retry_uses_accepted_snapshot_and_deadline(app, token, sample, clock, interrupted):
    key = uuid4()
    if interrupted:
        with patch("reports.publish", side_effect=psycopg.OperationalError()):
            with pytest.raises(psycopg.OperationalError):
                app.upload(token, key, sample)
    else:
        app.upload(token, key, sample)
    with app.connect() as conn:
        original = conn.execute("SELECT public_id, result, unpaid_deadline FROM reports").fetchone()
        keys = conn.execute("SELECT storage_key FROM report_files ORDER BY id").fetchall()

    clock.advance(5)
    app.config["diagnostics"]["critical_threshold"] = 95
    app.config["reports"]["unpaid_expiry_seconds"] = 120
    with patch("reports.analyze") as analyze_retry, patch("reports.repair_script") as generate_retry:
        assert app.upload(token, key, sample)["report_id"] == str(original["public_id"])
        analyze_retry.assert_not_called()
        generate_retry.assert_not_called()
    with app.connect() as conn:
        assert conn.execute("SELECT public_id, result, unpaid_deadline FROM reports").fetchall() == [original]
        assert conn.execute("SELECT storage_key FROM report_files ORDER BY id").fetchall() == keys
    summary = app.summary(token, original["public_id"])
    assert summary["purchasable"] and summary["seconds_remaining"] == 55
    with pytest.raises(RequestError, match="Invalid diagnostic JSON"):
        app.upload(token, uuid4(), b"invalid")
    new = app.upload(token, uuid4(), sample)
    current = app.summary(token, new["report_id"])
    assert current["seconds_remaining"] == 120 and current["health_score"] != summary["health_score"]


def test_failed_payment_replay_is_stable_even_after_later_success(app, token, report, clock):
    with app.connect() as conn:
        file = conn.execute("SELECT * FROM report_files WHERE kind = 'repair'").fetchone()
    path = app.storage.path(file)
    data = path.read_bytes()
    path.unlink()
    key = uuid4()

    def retry_failure():
        with pytest.raises(RequestError) as rejected:
            app.checkout(token, report, key)
        return rejected.value.status, str(rejected.value)

    failure = retry_failure()
    assert failure[0] == 409
    with app.connect() as conn:
        original = conn.execute("SELECT * FROM payment_attempts").fetchone()
        assert original["failure_code"] == "unavailable"
    clock.advance(1)
    path.write_bytes(data)
    assert retry_failure() == failure
    with pytest.raises(RequestError, match="Payment required"):
        app.download(token, report)
    with pytest.raises(RequestError, match="Payment required"):
        app.results(token, report, explicit=True)
    assert purchase(app, token, report, uuid4())
    assert retry_failure() == failure
    with app.connect() as conn:
        attempts = conn.execute("SELECT * FROM payment_attempts ORDER BY id").fetchall()
        assert len(attempts) == 2 and attempts[0] == original
        assert attempts[1]["status"] == "succeeded"


def test_ownership_and_file_constraints(app, report):
    with app.connect() as conn:
        linked = conn.execute("SELECT * FROM report_files").fetchall()
        assert {f["kind"] for f in linked} == {"repair", "upload"}
        assert len(linked) == 2
        for file in linked:
            assert file["state"] == "available"
            assert app.storage.read(file)
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute("""INSERT INTO report_files(report_id, kind, storage_key, expected_size, sha256)
                            SELECT report_id, kind, gen_random_uuid(), expected_size, sha256 FROM report_files""")
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute("""INSERT INTO reports (public_id, upload_key, guest_session_id, diagnostic_code,
                diagnostic_version, result_schema_version, result, health_score, critical_issues,
                warnings, unpaid_deadline, created_at, product_name, price_minor, currency)
                SELECT gen_random_uuid(), gen_random_uuid(), -1, diagnostic_code, diagnostic_version,
                result_schema_version, result, health_score, critical_issues, warnings, unpaid_deadline,
                created_at, product_name, price_minor, currency FROM reports""")
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute("UPDATE reports SET warnings=warnings+1")


@pytest.mark.parametrize("sql", [
    "UPDATE reports SET paid_at = created_at",
    """INSERT INTO payment_attempts(report_id, idempotency_key, status, amount_minor, currency,
                                    created_at, completed_at)
       SELECT id, gen_random_uuid(), 'succeeded', 5000, 'USD', created_at, created_at FROM reports""",
    "DELETE FROM report_files WHERE kind = 'repair'",
])
def test_deferred_consistency(app, report, sql):
    with pytest.raises(psycopg.errors.CheckViolation, match="Inconsistent report, files or payment"):
        with app.connect() as conn:
            conn.execute(sql)
    with app.connect() as conn:
        assert conn.execute("SELECT paid_at FROM reports").fetchone()["paid_at"] is None
        assert len(conn.execute("SELECT * FROM report_files").fetchall()) == 2


@pytest.mark.parametrize("seconds", [0, 1])
def test_payment_chronology(app, token, report, clock, seconds):
    clock.advance(seconds)
    assert purchase(app, token, report, uuid4())
    with app.connect() as conn:
        row = conn.execute("""
            SELECT r.created_at, r.paid_at, p.created_at AS attempted_at, p.completed_at
            FROM reports r JOIN payment_attempts p ON p.report_id = r.id
        """).fetchone()
        assert (row["paid_at"] - row["created_at"]).total_seconds() == seconds
        assert row["paid_at"] == row["attempted_at"] == row["completed_at"]


def test_report_cannot_be_paid_before_creation(app, report):
    with app.connect() as conn:
        with pytest.raises(psycopg.errors.CheckViolation) as error, conn.transaction():
            conn.execute("UPDATE reports SET paid_at = created_at - interval '1 microsecond'")
        assert error.value.diag.constraint_name == "reports_paid_at_not_before_creation"


def test_attempt_cannot_complete_before_creation(app, report):
    with app.connect() as conn:
        with pytest.raises(psycopg.errors.CheckViolation) as error, conn.transaction():
            conn.execute("""
                INSERT INTO payment_attempts (report_id, idempotency_key, status, amount_minor,
                                              currency, created_at, completed_at)
                SELECT id, gen_random_uuid(), 'cancelled', 5000, 'USD',
                       created_at + interval '1 microsecond', created_at FROM reports
            """)
        assert error.value.diag.constraint_name == "payment_attempts_completed_at_not_before_creation"


def test_pending_attempt_can_finish_later(app, report):
    with app.connect() as conn:
        conn.execute("""
            INSERT INTO payment_attempts (report_id, idempotency_key, status, amount_minor, currency, created_at)
            SELECT id, gen_random_uuid(), 'pending', 5000, 'USD', created_at FROM reports
        """)
    with app.connect() as conn:
        assert conn.execute("""
            UPDATE payment_attempts SET status = 'cancelled', completed_at = created_at + interval '1 second'
            WHERE status = 'pending' AND completed_at IS NULL
        """).rowcount == 1
