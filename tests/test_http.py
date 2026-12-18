from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection
from http.cookies import SimpleCookie
import json
from threading import Thread
from uuid import uuid4

import psycopg
import pytest

from reports import Reports
from server import LocalServer
from sessions import RequestError


class Client:
    def __init__(self, port):
        self.host = f"127.0.0.1:{port}"
        self.cookie = None
        self.port = port

    def request(self, path, status=200, *, post=False, body=b"", headers=None, renew=False, duplicate=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest("POST" if post else "GET", path, skip_host=True)
            fields = {"Host": self.host}
            if self.cookie:
                fields["Cookie"] = self.cookie
            if post:
                fields.update({"Content-Length": str(len(body)), "Origin": "http://" + self.host,
                               "Content-Type": "application/json", "X-Demo-Action": "explicit"})
            fields.update(headers or {})
            for name, value in fields.items():
                if value is not None:
                    conn.putheader(name, value)
            if duplicate:
                conn.putheader(duplicate.lower(), fields[duplicate])
            conn.endheaders(body)
            response = conn.getresponse()
            data = response.read()
            assert response.status == status
            assert response.getheader("Cache-Control") == "no-store"
            assert bool(response.getheader("Set-Cookie")) == renew
            if renew:
                cookie = SimpleCookie(response.getheader("Set-Cookie"))["guest"]
                assert cookie["httponly"] and cookie["samesite"] == "Strict"
                assert cookie["path"] == "/" and cookie["max-age"] == "7776000"
                assert not cookie["domain"]
                self.cookie = cookie.OutputString(attrs=[])
            if self.cookie and self.cookie.split("=", 1)[1].encode() in data:
                pytest.fail("Guest credential in response body.")
            if response.getheader("Content-Type") == "application/json":
                assert b"storage_key" not in data and b"session_id" not in data
                assert b"\\uploads" not in data and b"sha256" not in data
                if status != 200:
                    assert list(json.loads(data)) == ["error"]
                return json.loads(data)
            return data
        finally:
            conn.close()

    def post(self, path, status=200, **kwargs):
        return self.request(path, status, post=True, **kwargs)

    def guest(self):
        self.post("/api/guest", renew=True)

    def upload(self, sample):
        return "/api/reports/" + self.post("/api/upload", body=sample, renew=True,
            headers={"Idempotency-Key": str(uuid4())})["report_id"]


@contextmanager
def serve(app):
    with LocalServer(app, 0) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            yield Client(server.server_port)
        finally:
            server.shutdown()
            thread.join()


def session_time(app):
    with app.connect() as conn:
        guest = conn.execute("SELECT * FROM guest_sessions ORDER BY id LIMIT 1").fetchone()
        return guest["last_activity_at"], guest["expires_at"]


def test_guest_flow_and_restart(app, sample, clock):
    with serve(app) as client:
        assert client.request("/api/status")["reports"] == []
        source = client.request("/")
        assert b"New Diagnostic" in source and b"Report History" in source
        assert b"Orders" not in source and b"REBUILD" not in source
        assert b"countdown" in source and b"hidden = !report?.purchasable" in source
        client.guest()
        clock.advance(2)
        assert client.post("/api/diagnostic", renew=True).startswith(b"--")
        assert session_time(app)[0] == clock.value
        clock.advance(2)
        first = client.upload(sample)
        assert session_time(app)[0] == clock.value
        preview = client.request(first)
        assert preview["health_score"] == 70 and preview["seconds_remaining"] == 60
        client.post(first + "/results", 403)
        client.request(first + "/results", 403)
        client.post(first + "/download", 403)
        listing = client.request("/api/status")
        for locked in (preview, listing):
            for private in ("Orders", "issues\": [", "CustomerDB", "REBUILD", "observations", "repair_commands"):
                assert private not in json.dumps(locked)
        clock.advance(2)
        key = {"Idempotency-Key": str(uuid4())}
        client.post(first + "/pay", 400, headers=key, body=b'{"amount":0,"success":true}')
        assert not client.request(first)["paid"]
        confirmed = client.post(first + "/pay", headers=key, renew=True)
        assert session_time(app)[0] == clock.value
        assert client.post(first + "/pay", headers=key) == confirmed
        assert "seconds_remaining" not in client.request(first)
        assert client.post(first + "/results", renew=True)["issues"]
        assert b"-- ALTER INDEX" in client.post(first + "/download", renew=True)
        second = client.upload(sample)
        assert first != second
        client.post(second + "/pay", 409, headers=key)
        client.post("/api/reset")
        assert len(client.request("/api/status")["reports"]) == 2
        for path in (first, second):
            assert client.post(path + "/select", renew=True)["report_id"] == path.split("/")[-1]
        client.post(second + "/download", 403)
        other = Client(client.port)
        other.guest()
        assert not other.request("/api/status")["reports"]
        for action in ["select", "results", "download", "pay"]:
            other.post(first + "/" + action, 404, headers={"Idempotency-Key": str(uuid4())})
        other.request(first, 404)
        client.request("/api/reports/invalid", 400)
        client.request("/api/reports/" + str(uuid4()), 404)
        client.request("/storage/diagnostic_scripts/diagnostic.sql", 404)
        cookie = client.cookie

    clock.advance(61)
    restarted = Reports(app.config, target="test", schema=app.schema, root=app.storage.root)
    restarted.maintenance.run_once(audit=True)
    with serve(restarted) as client:
        client.cookie = cookie
        assert len(client.request("/api/status")["reports"]) == 2
        assert client.request(first + "/results")["issues"]
        assert client.request(second)["seconds_remaining"] == 0
        client.post(second + "/results", 403)
        client.post(second + "/pay", 409, headers={"Idempotency-Key": str(uuid4())})
        assert client.request(second)["files"]["repair"] == "deleted"


def test_only_explicit_success_refreshes(app, sample, clock):
    with serve(app) as client:
        client.guest()
        path = client.upload(sample)
        initial = session_time(app)
        clock.advance(5)
        client.request("/")
        client.request("/favicon.ico", 404)
        client.request("/api/status")
        client.request(path)
        client.post(path + "/download", 403)
        client.post("/api/guest")
        client.post("/api/reset")
        client.post("/api/upload", 400, headers={"Idempotency-Key": str(uuid4())}, body=b"bad")
        assert session_time(app) == initial
        client.post(path + "/select", renew=True)
        assert session_time(app)[0] == clock.value
        assert client.request(path)["seconds_remaining"] == 55
        client.post(path + "/pay", headers={"Idempotency-Key": str(uuid4())}, renew=True)
        after_payment = session_time(app)
        clock.advance(5)
        client.request(path + "/results")
        client.request("/api/status")
        assert session_time(app) == after_payment
        client.post(path + "/results", renew=True)
        assert session_time(app)[0] == clock.value
        clock.advance(1)
        client.post(path + "/download", renew=True)
        assert session_time(app)[0] == clock.value
        clock.advance(90 * 86400)
        client.request("/api/status", 401)
        client.post(path + "/download", 401)
        client.guest()
        assert not client.request("/api/status")["reports"]


def test_no_email_exposure_or_guest_dependency(app, sample):
    key = uuid4()
    with app.connect() as conn:
        conn.execute("""
            INSERT INTO email_messages (operation_id, message_type, recipient, sender)
            VALUES (%s, 'infrastructure_test', 'private@example.com', 'sender@example.com')
        """, (key,))
    with serve(app) as client:
        client.guest()
        assert client.post("/api/diagnostic", renew=True)
        report = client.upload(sample)
        for path in ("/api/status", report):
            data = json.dumps(client.request(path))
            for private in ("example.com", str(key), "recipient", "email_messages", "provider_id"):
                assert private not in data
        client.post("/api/email", 404)
        client.request(f"/api/email/{key}", 404)
        client.post(report + "/results", 403)


def test_request_rejections(app):
    with serve(app) as client:
        for change in ({"Host": "example.com"}, {"Origin": "null"}, {"Origin": None},
                       {"Origin": "https://example.com"}, {"X-Demo-Action": None},
                       {"Sec-Fetch-Site": "cross-site"}):
            client.post("/api/guest", 403, headers=change)
        client.request("/api/status", 403, headers={"Host": "example.com"})
        client.guest()
        for length, status in [(None, 411), ("-1", 400), ("zero", 400), ("1,1", 400),
                               ("0", 400), ("5242881", 413)]:
            client.post("/api/upload", status, headers={"Content-Length": length})
        client.post("/api/upload", 400, headers={"Transfer-Encoding": "chunked"})
        client.post("/api/upload", 415, headers={"Content-Type": "text/plain"}, body=b"bad")
        assert not client.request("/api/status")["reports"]


def test_outage_is_sanitized(app, monkeypatch):
    def unavailable():
        raise psycopg.OperationalError("private details")

    with serve(app) as client:
        client.guest()
        monkeypatch.setattr(app, "connect", unavailable)
        assert "private details" not in client.request("/api/status", 503)["error"]


@pytest.mark.parametrize("duplicate", ["Host", "Origin", "Content-Length"])
def test_duplicate_headers_have_no_side_effects(app, sample, clock, duplicate):
    def file_digests():
        return {p: sha256(p.read_bytes()).digest() for p in app.storage.root.rglob("*") if p.is_file()}

    with serve(app) as client:
        client.guest()
        report = client.upload(sample)
        before = file_digests()
        activity = session_time(app)
        clock.advance(5)
        for path, body in [("/api/upload", sample), (report + "/pay", b"")]:
            error = client.post(path, 400, body=body, duplicate=duplicate,
                                headers={"Idempotency-Key": str(uuid4())})
            assert error == {"error": "Duplicate request header."}
            assert session_time(app) == activity
            assert file_digests() == before
        with app.connect() as conn:
            assert conn.execute("SELECT paid_at FROM reports").fetchall() == [{"paid_at": None}]
            assert not conn.execute("SELECT id FROM payment_attempts").fetchall()
            assert conn.execute("SELECT count(*) FROM report_files").fetchone()["count"] == 2


def test_failed_purchase_retries_and_idempotency_key_conflicts(app, sample, clock):
    with serve(app) as client:
        client.guest()
        first = client.upload(sample)
        key = {"Idempotency-Key": str(uuid4())}
        clock.advance(60)
        failure = client.post(first + "/pay", 409, headers=key)
        app.maintenance.run_once()
        assert client.post(first + "/pay", 409, headers=key) == failure
        client.post(first + "/pay", 409, headers={"Idempotency-Key": str(uuid4())})
        client.post(first + "/results", 403)
        client.post(first + "/download", 403)
        other = Client(client.port)
        other.guest()
        other.post(first + "/pay", 404, headers=key)
        for guest in (client, other):
            path = guest.upload(sample)
            assert guest.post(path + "/pay", 409, headers=key) == {"error": "Purchase unavailable."}
            assert not guest.request(path)["paid"]
        with app.connect() as conn:
            attempts = conn.execute("SELECT status, failure_code FROM payment_attempts ORDER BY id").fetchall()
            assert attempts == [{"status": "failed", "failure_code": code} for code in ("expired", "cleanup")]


def test_upload_replay_and_reduced_size_limit(app, sample, clock):
    with serve(app) as client:
        client.guest()
        body = sample.ljust(1024 * 1024 + 1)
        key = uuid4()
        headers = {"Idempotency-Key": str(key)}
        original = client.post("/api/upload", body=body, headers=headers, renew=True)
        assert client.post("/api/upload", body=body, headers=headers, renew=True) == original
        app.config["uploads"]["max_size_mb"] = 1
        clock.advance(5)
        # Reject the declared length before trying to read the oversized payload.
        client.post("/api/upload", 413, headers=headers | {"Content-Length": str(len(body))})
        token = SimpleCookie(client.cookie)["guest"].value
        with pytest.raises(RequestError) as rejected:
            app.upload(token, key, body)
        assert rejected.value.status == 413
        history = client.request("/api/status")["reports"]
        assert len(history) == 1 and history[0]["report_id"] == original["report_id"]
        assert history[0]["seconds_remaining"] == 55 and history[0]["purchasable"]
