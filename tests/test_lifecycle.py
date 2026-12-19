from contextlib import contextmanager
from uuid import uuid4

import psycopg
import pytest

from conftest import customer_token, install_scripts
from reports import Reports
from server import CONFIG
from fake_stripe import purchase, event
from sessions import RequestError


def linked(app):
    with app.connect() as conn:
        return {row["kind"]: row for row in conn.execute("SELECT * FROM report_files")}


def restart(app):
    service = Reports(app.config, target="test", schema=app.schema, root=app.storage.root)
    service.maintenance.run_once(audit=True)
    return service


def test_exact_deadline_retains_snapshot(app, token, report, clock):
    with app.connect() as conn:
        initial = conn.execute("SELECT * FROM reports").fetchone()
    app.config["reports"]["unpaid_expiry_seconds"] = 200
    clock.advance(59.999)
    app.maintenance.cleanup(initial["id"])
    assert all(app.storage.read(f) for f in linked(app).values())
    assert app.summary(token, report)["seconds_remaining"] == 1
    clock.advance(.001)
    with pytest.raises(RequestError):
        app.checkout(token, report, uuid4())
    app.maintenance.run_once()
    app.maintenance.cleanup(initial["id"])
    assert app.history(token)["reports"][0]["seconds_remaining"] == 0
    with app.connect() as conn:
        current = conn.execute("SELECT * FROM reports").fetchone()
        assert current["result"] == initial["result"]
        assert current["cleanup_authorized_at"] == initial["unpaid_deadline"]
        assert conn.execute("SELECT failure_code FROM payment_attempts").fetchone()["failure_code"] == "expired"
    for file in linked(app).values():
        assert not app.storage.path(file).exists()
        assert file["state"] == "deleted" and file["cleanup_attempts"] == 1


def test_mixed_reports_and_legacy_files(app, sample, report, token, clock):
    legacy = app.storage.root / "uploads" / "legacy_output.json"
    legacy.write_bytes(b"legacy")
    purchase(app, token, report, uuid4())
    second = app.upload(token, uuid4(), sample)["report_id"]
    clock.advance(301)
    restarted = restart(app)
    assert legacy.read_bytes() == b"legacy"
    assert restarted.download(token, report)
    assert set(restarted.summary(token, report)["files"].values()) == {"available"}
    assert set(restarted.summary(token, second)["files"].values()) == {"deleted"}
    with pytest.raises(RequestError):
        restarted.checkout(token, second, uuid4())


def test_locked_file_and_backoff(app, report, clock):
    clock.advance(60)
    path = app.storage.path(linked(app)["upload"])
    # Windows denies delete while this normal open handle is live.
    with path.open("rb"):
        app.maintenance.run_once()
    state = linked(app)
    assert state["upload"]["cleanup_error"] == "io_error"
    assert state["repair"]["state"] == "deleted"
    assert path.exists()
    app.maintenance.run_once()
    assert linked(app)["upload"]["cleanup_attempts"] == 1
    clock.advance(2)
    restart(app)
    assert linked(app)["upload"]["cleanup_attempts"] == 2
    assert not path.exists()


@pytest.mark.parametrize("kind,damage", [("upload", "missing"), ("repair", "invalid")])
def test_purchase_requires_intact_files(app, report, token, kind, damage):
    path = app.storage.path(linked(app)[kind])
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(b"x" * path.stat().st_size)
    key = uuid4()
    for _ in range(2):
        with pytest.raises(RequestError):
            app.checkout(token, report, key)
    assert linked(app)[kind]["state"] == damage
    with app.connect() as conn:
        assert conn.execute("SELECT status FROM payment_attempts").fetchall() == [{"status": "failed"}]
    assert not app.summary(token, report)["purchasable"]


def test_paid_loss_is_not_cleanup(app, report, token):
    purchase(app, token, report, uuid4())
    path = app.storage.path(linked(app)["repair"])
    path.unlink()
    with pytest.raises(RequestError):
        app.download(token, report)
    repair = linked(app)["repair"]
    assert repair["missing_at"] and not repair["deleted_at"] and not repair["cleanup_authorized_at"]
    assert restart(app).results(token, report, explicit=True)["issues"]


@pytest.mark.parametrize("moves", [0, 1, 2])
def test_interrupted_publication(app, token, sample, monkeypatch, moves):
    publish = app.storage.publish
    moved = []

    def crash(file):
        if moves:
            publish(file)
            moved.append(file)
        if len(moved) == moves:
            raise RuntimeError("process interrupted")

    monkeypatch.setattr(app.storage, "publish", crash)
    with pytest.raises(RuntimeError):
        app.upload(token, uuid4(), sample)
    summary = app.history(token)["reports"][0]
    assert summary["publication"] == "staged" and not summary["purchasable"]
    assert sum(app.storage.path(f).exists() for f in linked(app).values()) == moves
    assert restart(app).history(token)["reports"][0]["purchasable"]
    assert all(app.storage.read(f) for f in linked(app).values())


def test_publication_failure_then_expiry(app, token, sample, clock, monkeypatch):
    def locked(file):
        raise PermissionError()

    monkeypatch.setattr(app.storage, "publish", locked)
    with pytest.raises(RequestError):
        app.upload(token, uuid4(), sample)
    assert app.history(token)["reports"][0]["publication"] == "failed"
    clock.advance(60)
    restart(app)
    for file in linked(app).values():
        assert not app.storage.path(file, staged=True).exists()
        assert file["deleted_at"]


def test_committed_claim_resume_after_delete_interruption(app, token, report, clock, monkeypatch):
    clock.advance(60)
    upload = linked(app)["upload"]
    parent = upload["report_id"]
    assert app.maintenance.authorize(parent)
    assert app.storage.path(upload).exists()
    with pytest.raises(RequestError):
        app.checkout(token, report, uuid4())
    delete = app.storage.delete

    def interrupt(file):
        delete(file)
        raise psycopg.OperationalError()

    monkeypatch.setattr(app.storage, "delete", interrupt)
    with pytest.raises(psycopg.OperationalError):
        app.maintenance.remove_one(parent, "upload")
    assert not app.storage.path(upload).exists()
    assert linked(app)["upload"]["state"] == "pending"
    restart(app)
    assert all(file["deleted_at"] for file in linked(app).values())


def test_no_database_on_startup_or_upload(app, root, sample, token, monkeypatch):
    legacy = root / "uploads" / "untouched_output.json"
    legacy.write_bytes(b"legacy")

    def unavailable(*args):
        raise psycopg.OperationalError()

    monkeypatch.setattr("reports.get_connection", unavailable)
    with pytest.raises(psycopg.OperationalError):
        restart(app)
    with pytest.raises(psycopg.OperationalError):
        app.upload(token, uuid4(), sample)
    assert list((root / "uploads").iterdir()) == [legacy]


def test_schema_required_before_startup(empty_schema, root):
    with pytest.raises(RuntimeError, match="migrations required"):
        Reports(CONFIG, target="test", schema=empty_schema, root=root)
    assert not list(root.iterdir())


def test_disabled_guard_blocks_recovery(app, token, report, clock):
    clock.advance(61)
    with app.connect() as conn:
        conn.execute("ALTER TABLE reports DISABLE TRIGGER report_consistency")
    with pytest.raises(RuntimeError, match="consistency"):
        restart(app)
    assert all(app.storage.read(file) for file in linked(app).values())


def lose_commit_response(connect, *, rollback):
    first = True

    @contextmanager
    def connection():
        nonlocal first
        fail, first = first, False
        with connect() as conn:
            yield conn
            if fail and rollback:
                raise psycopg.OperationalError()
        if fail:
            raise psycopg.OperationalError()

    return connection


@pytest.mark.parametrize("rollback", [False, True])
def test_uncertain_upload_outcome(app, sample, token, monkeypatch, rollback):
    key = uuid4()
    monkeypatch.setattr(app, "connect", lose_commit_response(app.connect, rollback=rollback))
    if rollback:
        with pytest.raises(psycopg.OperationalError):
            app.upload(token, key, sample)
        assert not linked(app)
        assert not list(app.storage.root.rglob("*.part"))
    else:
        app.upload(token, key, sample)
    app.upload(token, key, sample)
    assert len(app.history(token)["reports"]) == 1
    assert all(app.storage.read(f) for f in linked(app).values())


@pytest.mark.parametrize("rollback", [False, True])
def test_payment_commit_outcome(app, report, token, monkeypatch, rollback):
    key = uuid4()
    app.checkout(token, report, key)
    obj = app.payments.provider._sessions.paid(report)
    delivery = event(obj)
    apply = app.payments._apply

    def lose_reply(*args):
        with monkeypatch.context() as scope:
            scope.setattr(app, "connect", lose_commit_response(app.connect, rollback=rollback))
            return apply(*args)

    with monkeypatch.context() as scope:
        scope.setattr(app.payments, "_apply", lose_reply)
        with pytest.raises(psycopg.OperationalError):
            app.payments.webhook(*delivery)
    assert app.summary(token, report)["paid"] is not rollback
    if rollback:
        with pytest.raises(RequestError):
            app.results(token, report, explicit=True)
    app.payments.webhook(*delivery)
    for retry in (key, uuid4()):
        with pytest.raises(RequestError):
            app.checkout(token, report, retry)
    with app.connect() as conn:
        assert conn.execute("SELECT amount_minor, currency, status FROM payment_attempts").fetchall() == [
            dict(amount_minor=5000, currency="USD", status="succeeded")]


def test_rollback_claim_never_deletes(app, report, monkeypatch, clock):
    clock.advance(60)
    file = linked(app)["upload"]
    maintenance = app.maintenance
    monkeypatch.setattr(maintenance, "connect", lose_commit_response(app.connect, rollback=True))
    with pytest.raises(psycopg.OperationalError):
        maintenance.cleanup(file["report_id"])
    maintenance.remove_one(file["report_id"], "upload")
    assert app.storage.read(file)
    assert not linked(app)["upload"]["cleanup_authorized_at"]


def test_stage_failure_before_commit(app, sample, token, monkeypatch):
    calls = 0

    def fail_second_flush(fd):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("disk full")

    monkeypatch.setattr("storage_files.os.fsync", fail_second_flush)
    with pytest.raises(OSError):
        app.upload(token, uuid4(), sample)
    assert not list(app.storage.root.rglob("*.part"))
    assert not app.history(token)["reports"]


def test_live_database_clock(schema, root, sample):
    service = Reports(CONFIG, target="test", schema=schema, root=root)
    install_scripts(service.storage)
    token = customer_token(service)
    report = service.upload(token, uuid4(), sample)["report_id"]
    with service.connect() as conn:
        row = conn.execute("SELECT created_at, unpaid_deadline FROM reports").fetchone()
        assert row["created_at"].utcoffset().total_seconds() == 0
        duration = row["unpaid_deadline"] - row["created_at"]
        assert duration.total_seconds() == CONFIG["reports"]["unpaid_expiry_seconds"]
    assert service.summary(token, report)["purchasable"]
