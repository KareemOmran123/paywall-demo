"""Use real row locks and observe PostgreSQL waiters, without timing sleeps."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Event
from time import monotonic
from uuid import uuid4

import pytest

import lifecycle
import reports
from fake_stripe import purchase, confirm
from sessions import RequestError


def parent_id(app):
    with app.connect() as conn:
        return conn.execute("SELECT id FROM reports").fetchone()["id"]


def wait_for_blocked(conn, blocker):
    end = monotonic() + 10
    while monotonic() < end:
        rows = conn.execute("""
            SELECT pid FROM pg_stat_activity WHERE datname = current_database()
                AND %s = ANY(pg_blocking_pids(pid))
        """, (blocker,)).fetchall()
        if rows:
            return
        conn.execute("SELECT pg_stat_clear_snapshot()")
    raise AssertionError("Expected a real PostgreSQL lock wait")


@contextmanager
def pause_lock(monkeypatch, module, function):
    held, release = Event(), Event()
    original = getattr(module, function)
    pids = []

    def pause(conn, *args, **kwargs):
        row = original(conn, *args, **kwargs)
        if not pids:
            pids.append(conn.info.backend_pid)
            held.set()
            assert release.wait(15)
        return row

    monkeypatch.setattr(module, function, pause)
    with ThreadPoolExecutor(2) as pool:
        try:
            yield pool, held, release, pids
        finally:
            release.set()


def test_payment_wins(app, token, report, clock, monkeypatch):
    parent = parent_id(app)
    # Pause the payment after eligibility and writes, before its COMMIT.
    with pause_lock(monkeypatch, reports, "renew") as (pool, held, release, pids):
        payment = pool.submit(purchase, app, token, report, uuid4())
        assert held.wait(10)
        clock.advance(60)
        cleanup = pool.submit(app.maintenance.cleanup, parent)
        with app.connect() as conn:
            wait_for_blocked(conn, pids[0])
        release.set()
        payment.result()
        cleanup.result()
    clock.advance(301)
    app.maintenance.cleanup(parent)
    assert app.download(token, report)
    assert app.summary(token, report)["paid"]


def test_cleanup_wins(app, token, report, clock, monkeypatch):
    parent = parent_id(app)
    clock.advance(60)
    with pause_lock(monkeypatch, lifecycle, "report_lock") as (pool, held, release, pids):
        cleanup = pool.submit(app.maintenance.cleanup, parent)
        assert held.wait(10)
        payment = pool.submit(app.checkout, token, report, uuid4())
        with app.connect() as conn:
            wait_for_blocked(conn, pids[0])
        release.set()
        cleanup.result()
        with pytest.raises(RequestError):
            payment.result()
    with app.connect() as conn:
        assert conn.execute("SELECT failure_code FROM payment_attempts").fetchone()["failure_code"] == "cleanup"
        assert not conn.execute("SELECT paid_at FROM reports").fetchone()["paid_at"]


def test_time_passes_during_row_wait(app, token, report, clock):
    with ThreadPoolExecutor(1) as pool:
        with app.connect() as conn:
            conn.execute("SELECT * FROM reports FOR UPDATE")
            payment = pool.submit(app.checkout, token, report, uuid4())
            wait_for_blocked(conn, conn.info.backend_pid)
            clock.advance(60)
        with pytest.raises(RequestError):
            payment.result()
    assert not app.summary(token, report)["paid"]


def concurrent(action):
    start = Barrier(2)

    def run():
        start.wait(10)
        return action()

    with ThreadPoolExecutor(2) as pool:
        return [f.result() for f in [pool.submit(run), pool.submit(run)]]


def test_two_buyers_one_success(app, token, report):
    results = concurrent(lambda: app.checkout(token, report, uuid4()))
    assert results[0]["url"] == results[1]["url"]
    assert len(app.payments.provider._sessions.objects) == 1
    confirm(app, report)
    assert app.summary(token, report)["paid"]
    with app.connect() as conn:
        assert conn.execute("SELECT status FROM payment_attempts").fetchall() == [{"status": "succeeded"}]


def test_two_workers_delete_once(app, report, clock):
    parent = parent_id(app)
    clock.advance(60)
    concurrent(lambda: app.maintenance.cleanup(parent))
    with app.connect() as conn:
        assert conn.execute("SELECT state, cleanup_attempts FROM report_files").fetchall() == [
            {"state": "deleted", "cleanup_attempts": 1}] * 2
