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


@pytest.fixture(autouse=True)
def mailbox(monkeypatch, mail):
    monkeypatch.setattr(Client, "mail", mail, raising=False)


class Client:
    def __init__(self, port):
        self.host = f"127.0.0.1:{port}"
        self.cookie = None
        self.port = port

    def request(self, path, status=200, *, post=False, body=b"", headers=None, changed=False, duplicate=None):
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
            cookies = response.headers.get_all("Set-Cookie", [])
            assert bool(cookies) == changed
            jar = SimpleCookie(self.cookie or "")
            for field in cookies:
                cookie, = SimpleCookie(field).values()
                assert cookie["httponly"] and cookie["samesite"] == "Strict"
                assert cookie["path"] == "/" and not cookie["domain"]
                if cookie["max-age"] == "0":
                    assert not cookie.value
                    jar.pop(cookie.key, None)
                else:
                    assert cookie["max-age"] == ("604800" if cookie.key == "customer" else "86400")
                    jar[cookie.key] = cookie.value
            self.cookie = "; ".join(c.OutputString(attrs=[]) for c in jar.values())
            for c in jar.values():
                if c.value and c.value.encode() in data:
                    pytest.fail("Credential in response body.")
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

    def sign_in(self, email=None):
        email = email or uuid4().hex + "@example.com"
        self.post("/api/auth/start", changed=True)
        before = SimpleCookie(self.cookie)
        result = self.post("/api/auth/request", body=json.dumps({"email": email}).encode())
        assert result == {"expires_in": 600, "resend_in": 60, "uncertain": False}
        code = self.mail[email]
        verified = self.post("/api/auth/verify", changed=True,
                             body=json.dumps({"email": email, "code": code}).encode())
        assert verified == {"authenticated": True}
        after = SimpleCookie(self.cookie)
        assert "preauth" not in after and "guest" not in after
        assert all(after["customer"].value != c.value for c in before.values())

    def upload(self, sample):
        return "/api/reports/" + self.post("/api/upload", body=sample,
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
        session = conn.execute("SELECT * FROM customer_sessions ORDER BY id LIMIT 1").fetchone()
        return session["last_activity_at"], session["expires_at"]


def test_verified_flow_and_restart(app, sample, clock):
    with serve(app) as client:
        client.request("/api/status", 401)
        source = client.request("/")
        assert b"New Diagnostic" in source and b"Report History" in source
        assert b"Orders" not in source and b"REBUILD" not in source
        assert b"countdown" in source and b"hidden = !report?.purchasable" in source
        client.sign_in()
        clock.advance(2)
        assert client.post("/api/diagnostic").startswith(b"--")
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
        confirmed = client.post(first + "/pay", headers=key)
        assert session_time(app)[0] == clock.value
        assert client.post(first + "/pay", headers=key) == confirmed
        assert "seconds_remaining" not in client.request(first)
        assert client.post(first + "/results")["issues"]
        assert b"-- ALTER INDEX" in client.post(first + "/download")
        second = client.upload(sample)
        assert first != second
        client.post(second + "/pay", 409, headers=key)
        client.post("/api/reset")
        assert len(client.request("/api/status")["reports"]) == 2
        for path in (first, second):
            assert client.post(path + "/select")["report_id"] == path.split("/")[-1]
        client.post(second + "/download", 403)
        other = Client(client.port)
        other.sign_in()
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
        client.sign_in()
        path = client.upload(sample)
        initial = session_time(app)
        clock.advance(5)
        client.request("/")
        client.request("/favicon.ico", 404)
        client.request("/api/status")
        client.request(path)
        client.post(path + "/download", 403)
        client.post("/api/auth/start", 409)
        client.post("/api/reset")
        client.post("/api/upload", 400, headers={"Idempotency-Key": str(uuid4())}, body=b"bad")
        assert session_time(app) == initial
        client.post(path + "/select")
        assert session_time(app)[0] == clock.value
        assert client.request(path)["seconds_remaining"] == 55
        client.post(path + "/pay", headers={"Idempotency-Key": str(uuid4())})
        after_payment = session_time(app)
        clock.advance(5)
        client.request(path + "/results")
        client.request("/api/status")
        assert session_time(app) == after_payment
        client.post(path + "/results")
        assert session_time(app)[0] == clock.value
        clock.advance(1)
        client.post(path + "/download")
        assert session_time(app)[0] == clock.value
        clock.advance(90 * 86400)
        client.request("/api/status", 401)
        client.post(path + "/download", 401)
        client.sign_in()
        assert not client.request("/api/status")["reports"]


def test_no_email_history_exposure(app, sample):
    key = uuid4()
    with app.connect() as conn:
        conn.execute("""
            INSERT INTO email_messages (operation_id, message_type, recipient, sender)
            VALUES (%s, 'infrastructure_test', 'private@example.com', 'sender@example.com')
        """, (key,))
    with serve(app) as client:
        client.sign_in()
        assert client.post("/api/diagnostic")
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
            client.post("/api/auth/start", 403, headers=change)
        client.request("/api/status", 403, headers={"Host": "example.com"})
        client.sign_in()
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
        client.sign_in()
        monkeypatch.setattr(app, "connect", unavailable)
        assert "private details" not in client.request("/api/status", 503)["error"]


@pytest.mark.parametrize("duplicate", ["Host", "Origin", "Content-Length", "Cookie", "X-Demo-Action", "Idempotency-Key"])
def test_duplicate_headers_have_no_side_effects(app, sample, clock, duplicate):
    def file_digests():
        return {p: sha256(p.read_bytes()).digest() for p in app.storage.root.rglob("*") if p.is_file()}

    with serve(app) as client:
        client.sign_in()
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
        client.sign_in()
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
        other.sign_in()
        other.post(first + "/pay", 404, headers=key)
        for customer in (client, other):
            path = customer.upload(sample)
            assert customer.post(path + "/pay", 409, headers=key) == {"error": "Purchase unavailable."}
            assert not customer.request(path)["paid"]
        with app.connect() as conn:
            attempts = conn.execute("SELECT status, failure_code FROM payment_attempts ORDER BY id").fetchall()
            assert attempts == [{"status": "failed", "failure_code": code} for code in ("expired", "cleanup")]


def test_upload_replay_and_reduced_size_limit(app, sample, clock):
    with serve(app) as client:
        client.sign_in()
        body = sample.ljust(1024 * 1024 + 1)
        key = uuid4()
        headers = {"Idempotency-Key": str(key)}
        original = client.post("/api/upload", body=body, headers=headers)
        assert client.post("/api/upload", body=body, headers=headers) == original
        app.config["uploads"]["max_size_mb"] = 1
        clock.advance(5)
        # Reject the declared length before trying to read the oversized payload.
        client.post("/api/upload", 413, headers=headers | {"Content-Length": str(len(body))})
        token = SimpleCookie(client.cookie)["customer"].value
        with pytest.raises(RequestError) as rejected:
            app.upload(token, key, body)
        assert rejected.value.status == 413
        history = client.request("/api/status")["reports"]
        assert len(history) == 1 and history[0]["report_id"] == original["report_id"]
        assert history[0]["seconds_remaining"] == 55 and history[0]["purchasable"]


def test_guest_never_authorizes_and_logout_revokes(app, sample, clock):
    import sessions

    with app.connect() as conn:
        guest = sessions.create_guest(conn)
    with serve(app) as client:
        for cookie in (None, "guest=" + guest, "customer=" + guest, "customer=1001",
                       "customer=" + "A" * 43):
            client.cookie = cookie
            client.request("/api/status", 401)
            client.post("/api/diagnostic", 401)
            client.post("/api/upload", 401, body=sample, headers={"Idempotency-Key": str(uuid4())})
            client.post("/api/reset", 401)
        client.cookie = "guest=" + guest
        client.post("/api/guest", 404)
        client.sign_in("owner@example.com")
        assert client.request("/api/status") == {"customer_id": 1001, "reports": [], "diagnostic_exists": True}
        path = client.upload(sample)
        client.post(path + "/pay", headers={"Idempotency-Key": str(uuid4())})
        original = client.cookie
        client.post("/api/auth/logout", changed=True)
        assert "customer=" not in client.cookie
        for cookie in (client.cookie, original):
            client.cookie = cookie
            client.request("/api/status", 401)
            client.post("/api/diagnostic", 401)
            client.post("/api/upload", 401, body=sample, headers={"Idempotency-Key": str(uuid4())})
            client.request(path, 401)
            client.request(path + "/results", 401)
            for action in ("select", "results", "download", "pay"):
                client.post(path + "/" + action, 401, headers={"Idempotency-Key": str(uuid4())})
        clock.advance(60)
        client.sign_in("owner@example.com")
        assert client.cookie != original
        assert client.request("/api/status")["customer_id"] == 1001
        assert client.post(path + "/download")
        assert client.request(path + "/results")["issues"]


def test_auth_input_forgery_and_privacy(app, mail, capsys, caplog):
    with serve(app) as client:
        path = "/api/auth/request"
        body = b'{"email":"first@example.com"}'
        client.post(path, 400, body=body)
        client.post("/api/auth/start", changed=True)
        for raw in (b"[]", b"{", b'{"email":null}', b'{"email":"one","email":"two"}',
                    b'{"email":"first@example.com","guest_id":1}', b'{"email":"a@b.c\\n"}'):
            client.post(path, 400, body=raw)
        for header in ("Host", "Content-Length", "Origin", "Content-Type", "Cookie", "X-Demo-Action"):
            client.post(path, 400, body=body, duplicate=header)
        client.post(path, 400, headers={"Cookie": client.cookie + "; " + client.cookie}, body=body)
        client.post(path, 413, headers={"Content-Length": "2049"})
        for action in ("request", "verify", "logout"):
            client.post("/api/auth/" + action, 403, headers={"Origin": "null"})
        assert not mail
        sent = client.post(path, body=body)
        client.post(path, 429, body=body)
        pending = client.request("/api/auth/pending")
        email = "first@example.com"
        assert pending == dict(sent, email=email)
        code = mail[email]
        credentials = json.dumps(dict(email=email, code=code)).encode()
        original = client.cookie
        other = Client(client.port)
        other.post("/api/auth/start", changed=True)
        other.post("/api/auth/verify", 400, body=credentials)
        assert not other.request("/api/auth/pending")
        data = client.post("/api/auth/verify", changed=True, body=credentials)
        other.cookie = original
        error = other.post("/api/auth/verify", 400, body=credentials)
        assert code not in str((sent, pending, data, error, capsys.readouterr(), caplog.text))


def test_stale_tab_upload_assertion_never_authorizes(app, sample):
    with serve(app) as client:
        fields = {"Idempotency-Key": str(uuid4()), "X-Demo-Customer": "1001"}
        client.post("/api/upload", 401, body=sample, headers=fields)
        client.sign_in()
        client.post("/api/upload", 401, body=sample, headers=fields | {"X-Demo-Customer": "1002"})
        assert not client.request("/api/status")["reports"]
        client.post("/api/upload", body=sample, headers=fields)
        assert len(client.request("/api/status")["reports"]) == 1
