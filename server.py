"""Loopback-only customer demo. Start only against an already migrated database."""

from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import json
import os
import re
import secrets
import threading
from uuid import UUID

import psycopg

import administration
import catalog
from email_config import validate_email_settings
from reports import Reports
import sessions
from fulfillment import Fulfillment
from sessions import RequestError
from storage_files import artifact_name, check_path

CONFIG_PATH = Path(__file__).parent / "config.json"

# Retrieve environment variables and optionally require a value
def get_env_variable(name, required=False):

    value = os.getenv(name)

    if required and not value:
        raise RuntimeError(
            f"Missing required environment variable: {name}"
        )

    return value

# Make sure a configuration setting is a whole number
# and falls within the range we allow.
def validate_integer(value, setting_name, minimum, maximum=None):

    if type(value) is not int:
        raise RuntimeError(
            f"Configuration error: {setting_name} must be an integer"
        )

    if value < minimum:
        raise RuntimeError(
            f"Configuration error: {setting_name} must be at least {minimum}"
        )

    if maximum is not None and value > maximum:
        raise RuntimeError(
            f"Configuration error: {setting_name} cannot exceed {maximum}"
        )

# Check that the entire configuration file contains
# the settings our application needs.
def validate_config(config):

    # Make sure all required configuration sections exist.
    required_sections = [
        "reports",
        "uploads",
        "diagnostics",
        "server",
        "auth",
        "email"
    ]

    for section in required_sections:
        if section not in config or not isinstance(config[section], dict):
            raise RuntimeError(
                f"Configuration error: Missing or invalid section '{section}'"
            )

    # Make sure every required setting exists.
    required_settings = {
        "reports": [
            "unpaid_expiry_seconds"
        ],
        "uploads": ["max_size_mb"],
        "diagnostics": [
            "critical_threshold",
            "warning_threshold",
            "critical_score_deduction",
            "warning_score_deduction"
        ],
        "server": ["host", "port"]
    }

    for section, settings in required_settings.items():
        for setting in settings:
            if setting not in config[section]:
                raise RuntimeError(
                    f"Configuration error: Missing setting '{section}.{setting}'"
                )

    # Validate report expiration settings.
    validate_integer(
        config["reports"]["unpaid_expiry_seconds"],
        "reports.unpaid_expiry_seconds",
        1, 2147483647
    )

    # Validate upload settings.
    validate_integer(
        config["uploads"]["max_size_mb"],
        "uploads.max_size_mb",
        1, 1024
    )

    # Validate diagnostic thresholds and deductions.
    diagnostics = config["diagnostics"]

    for setting in (
        "critical_threshold",
        "warning_threshold",
        "critical_score_deduction",
        "warning_score_deduction"
    ):
        validate_integer(
            diagnostics[setting],
            f"diagnostics.{setting}",
            0,
            100
        )

    # Critical threshold must be higher than warning threshold.
    if diagnostics["critical_threshold"] <= diagnostics["warning_threshold"]:
        raise RuntimeError(
            "Configuration error: Critical threshold must be higher than warning threshold"
        )

    # Validate server settings.
    if config["server"]["host"] != "127.0.0.1":
        raise RuntimeError(
            "Configuration error: server.host must be 127.0.0.1"
        )

    validate_integer(
        config["server"]["port"],
        "server.port",
        1,
        65535
    )
    validate_email_settings(config["email"])
    auth = config["auth"]
    limits = {
        "code_lifetime_seconds": (60, 86400), "max_attempts": (1, 10),
        "resend_cooldown_seconds": (1, 3600), "email_requests_per_hour": (1, 20),
        "browser_requests_per_hour": (1, 100), "app_requests_per_hour": (1, 1000),
        "inactivity_seconds": (1, 604800), "absolute_seconds": (1, 2592000),
    }
    if auth.keys() != limits.keys():
        raise RuntimeError("Missing or unknown authentication settings.")
    for setting, bounds in limits.items():
        validate_integer(auth[setting], f"auth.{setting}", *bounds)
    if auth["code_lifetime_seconds"] % 60:
        raise RuntimeError("Use whole minutes for the verification email.")
    if auth["inactivity_seconds"] > auth["absolute_seconds"]:
        raise RuntimeError("Inactivity cannot exceed the maximum session lifetime.")

# Read the application settings when the server starts.
def load_config():

    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as config_file:
            config = json.load(config_file)

    except FileNotFoundError as error:
        raise RuntimeError("config.json could not be found") from error

    except json.JSONDecodeError as error:
        raise RuntimeError("config.json contains invalid JSON") from error

    if not isinstance(config, dict):
        raise RuntimeError("config.json must contain a JSON object")

    # Make sure all settings are valid before application uses them.
    validate_config(config)

    return config

# Keep the loaded settings available throughout the application.
CONFIG = load_config()


def uuid_value(value):
    try:
        parsed = UUID(value or "")
        if parsed.version == 4 and str(parsed) == value:
            return parsed
    except ValueError:
        pass
    raise RequestError(400, "Expected a canonical UUID v4.")


class LocalServer(ThreadingHTTPServer):
    def __init__(self, app, port):
        self.app = app
        self.local_admin = os.getenv("LOCAL_ADMIN_ENABLED") == "1"
        super().__init__(("127.0.0.1", port), Server)

    def handle_error(self, request, client_address):
        print("Request failed.")


class Server(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        # Never log caller-controlled request lines, headers or diagnostics.
        pass

    def send_error(self, code, message=None, explain=None):
        self.reply({"error": "Invalid request."}, code)

    def reply(self, body, status=200, *, cookies=(), filename=None, html=False):
        mime = "application/json"
        if filename:
            mime = "application/octet-stream"
        elif html:
            mime = "text/html; charset=utf-8"
        else:
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        for name, value, lifetime in cookies:
            self.send_header("Set-Cookie", f"{name}={value}; Max-Age={lifetime}; "
                             "Path=/; HttpOnly; SameSite=Strict")
        self.end_headers()
        self.wfile.write(body)

    def header(self, name):
        values = self.headers.get_all(name, [])
        if len(values) > 1:
            raise RequestError(400, "Duplicate request header.")
        return values[0] if values else None

    def validate_request(self, post):
        for name in ("Content-Length", "Content-Type", "Idempotency-Key", "X-Demo-Action",
                     "X-Diagnostic-Product", "X-Diagnostic-Version", "X-Demo-Customer"):
            self.header(name)
        port = self.server.server_port
        host = self.header("Host")
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:
            allowed.update({"127.0.0.1", "localhost"})
        origin = self.header("Origin")
        webhook = post and self.path == "/api/stripe/webhook"
        landing = not post and self.path == "/checkout-return"
        if host not in allowed or not webhook and (
                (post or origin is not None) and origin != f"http://{host}"
                or not landing and self.header("Sec-Fetch-Site") not in (None, "none", "same-origin")
                or post and self.header("X-Demo-Action") != "explicit"):
            raise RequestError(403, "Same-origin request required.")
        if self.header("Transfer-Encoding") is not None:
            raise RequestError(400, "Unsupported transfer encoding.")
        if webhook or landing:
            return {}
        raw = self.header("Cookie") or ""
        cookies = {}
        for field in raw.split(";"):
            name, _, value = field.strip().partition("=")
            if name in ("guest", "customer", "browser", "preauth"):
                if name in cookies:
                    raise RequestError(400, "Duplicate cookie.")
                cookies[name] = value
        return cookies

    def upload_body(self, limit):
        length = self.header("Content-Length")
        if length is None:
            raise RequestError(411, "Content-Length required.")
        if not re.fullmatch(r"[0-9]{1,12}", length) or not int(length):
            raise RequestError(400, "Invalid upload length.")
        size = int(length)
        if size > limit:
            raise RequestError(413, "File too large.")
        if (self.header("Content-Type") or "").split(";")[0].lower() != "application/json":
            raise RequestError(415, "Expected application/json.")
        body = self.rfile.read(size)
        if len(body) != size:
            raise RequestError(400, "Incomplete upload.")
        return body

    def do_GET(self):
        self.handle_route(False)

    def do_POST(self):
        self.handle_route(True)

    def handle_route(self, post):
        try:
            self.route(post, self.validate_request(post))
        except RequestError as error:
            self.reply({"error": str(error)}, error.status)
        except TimeoutError:
            self.reply({"error": "Invalid or incomplete request."}, 400)
        except (OSError, RuntimeError, psycopg.Error):
            self.reply({"error": "Service unavailable. Please retry."}, 503)
        except Exception:
            self.reply({"error": "Request failed."}, 500)

    def auth_fields(self, names):
        def unique(pairs):
            fields = dict(pairs)
            if len(fields) != len(pairs):
                raise ValueError
            return fields

        try:
            fields = json.loads(self.upload_body(2048).decode("utf-8"), object_pairs_hook=unique)
            if isinstance(fields, dict) and fields.keys() == names:
                return fields
        except (ValueError, RecursionError):
            pass
        raise RequestError(400, "Invalid sign-in details.")

    def sign_in(self, cookies):
        app = self.server.app
        browser, binding = cookies.get("browser"), cookies.get("preauth")
        if cookies.get("customer"):
            with app.connect() as conn:
                try:
                    sessions.authenticated(conn, cookies["customer"])
                except RequestError:
                    pass
                else:
                    raise RequestError(409, "Already signed in. Refresh this page.")
        if self.path == "/api/auth/start":
            if self.header("Content-Length") not in (None, "0"):
                raise RequestError(400, "This action accepts no data.")
            if not sessions.token_hash(browser):
                browser = secrets.token_urlsafe(32)
            if not sessions.token_hash(binding):
                binding = secrets.token_urlsafe(32)
            return self.reply({}, cookies=[("browser", browser, 86400), ("preauth", binding, 86400)])
        if self.path == "/api/auth/request":
            fields = self.auth_fields({"email"})
            result = app.auth.request(fields["email"], browser, binding, cookies.get("guest"))
            return self.reply(result)
        fields = self.auth_fields({"email", "code"})
        login = app.auth.verify(fields["email"], fields.pop("code"), browser, binding, cookies.get("guest"))
        changes = [("customer", login.token, app.config["auth"]["absolute_seconds"]), ("preauth", "", 0)]
        if login.guest_revoked:
            changes.append(("guest", "", 0))
        return self.reply({"authenticated": True}, cookies=changes)

    def diagnostic_selection(self):
        return catalog.selection(self.header("X-Diagnostic-Product"), self.header("X-Diagnostic-Version"))

    def admin_allowed(self):
        return (self.server.local_admin
                and self.server.app.config["server"]["host"] == "127.0.0.1"
                and self.server.server_address[0] == "127.0.0.1"
                and self.client_address[0] == "127.0.0.1"
                and not any(key.lower() == "forwarded" or key.lower().startswith("x-forwarded-")
                            for key in self.headers))

    def route(self, post, cookies):
        app = self.server.app
        token = cookies.get("customer")
        if self.path == "/api/admin":
            if not self.admin_allowed():
                raise RequestError(404, "Not found.")
            if post:
                return self.reply(administration.apply(
                    app, self.upload_body(1_400_000), CONFIG_PATH, load_config, validate_config))
            return self.reply(administration.overview(app, load_config()))
        if not post:
            if self.path in ("/", "/checkout-return"):
                page = check_path(Path(__file__).absolute().parent / "public" / "index.html")
                content = page.read_bytes()
                if self.admin_allowed():
                    panel = check_path(page.parent / "admin.html")
                    content = content.replace(b"<!-- local administration -->", panel.read_bytes())
                return self.reply(content, html=True)
            if self.path == "/api/catalog":
                return self.reply(app.list_catalog())
            if self.path == "/api/account":
                with app.connect() as conn:
                    session = sessions.authenticated(conn, token)
                    account = conn.execute("SELECT id AS customer_id, email FROM customers WHERE id=%s",
                                           (session["customer_id"],)).fetchone()
                return self.reply(account)
            if self.path == "/api/status":
                return self.reply(app.history(token))
            if self.path == "/api/auth/pending":
                return self.reply(app.auth.pending(cookies.get("browser"), cookies.get("preauth")))
        else:
            if self.path == "/api/stripe/webhook":
                signature = self.header("Stripe-Signature")
                if not signature:
                    raise RequestError(400, "Missing Stripe signature.")
                app.payments.webhook(self.upload_body(256 * 1024), signature)
                return self.reply({"received": True})
            if self.path in ("/api/auth/start", "/api/auth/request", "/api/auth/verify"):
                return self.sign_in(cookies)
            if self.path == "/api/upload":
                with app.connect() as conn:
                    session = sessions.authenticated(conn, token)
                    # A stale tab must not upload into a newly signed-in account.
                    # This optional assertion can only deny an authenticated action.
                    expected = self.header("X-Demo-Customer")
                    if expected is not None and expected != str(session["customer_id"]):
                        raise RequestError(401, "Account changed. Reload before uploading.")
                body = self.upload_body(app.config["uploads"]["max_size_mb"] * 1024 * 1024)
                key = uuid_value(self.header("Idempotency-Key"))
                return self.reply(app.upload(token, key, body, self.diagnostic_selection()))
            if self.header("Content-Length") not in (None, "0"):
                raise RequestError(400, "This action accepts no data.")
            if self.path == "/api/auth/logout":
                with app.connect() as conn:
                    sessions.logout(conn, token)
                return self.reply({"authenticated": False}, cookies=[("customer", "", 0), ("preauth", "", 0)])
            if self.path == "/api/diagnostic":
                selection = self.diagnostic_selection() or catalog.LEGACY_SELECTION
                return self.reply(app.diagnostic(token, selection), filename=artifact_name(*selection))
            if self.path == "/api/reset":
                with app.connect() as conn:
                    sessions.authenticated(conn, token)
                return self.reply({"message": "Selection cleared. History retained."})

        match = re.fullmatch(r"/api/reports/([^/]+)(?:/(select|results|checkout|cancel|download))?", self.path)
        if match:
            report_id = uuid_value(match[1])
            action = match[2]
            if not post and not action:
                return self.reply(app.summary(token, report_id))
            if action == "results":
                return self.reply(app.results(token, report_id, explicit=post))
            if post and action == "select":
                return self.reply(app.summary(token, report_id, select=True))
            if post and action in ("checkout", "cancel"):
                key = uuid_value(self.header("Idempotency-Key"))
                if action == "cancel":
                    return self.reply(app.cancel_checkout(token, report_id, key))
                return self.reply(app.checkout(token, report_id, key))
            if post and action == "download":
                return self.reply(app.download(token, report_id), filename="repair.sql")
        raise RequestError(404, "Not found.")


def worker(maintenance, stop):
    tick = 0
    while not stop.wait(1):
        tick += 1
        try:
            maintenance.run_once(audit=tick % 15 == 0)
        except (RuntimeError, OSError, psycopg.Error):
            print("Maintenance unavailable. Will retry.")
            stop.wait(4)


def payment_worker(payments, stop):
    # Keep provider timeouts off the file maintenance thread.
    while not stop.is_set():
        try:
            payments.run_once()
        except (RuntimeError, OSError, psycopg.Error):
            print("Payment reconciliation unavailable. Will retry.")
        stop.wait(5)


def start():
    validate_config(CONFIG)
    app = Reports(CONFIG)
    app.maintenance.run_once(audit=True)
    stop = threading.Event()
    background = threading.Thread(target=worker, args=(app.maintenance, stop), daemon=True)
    reconciliation = threading.Thread(target=payment_worker, args=(app.payments, stop), daemon=True)
    delivery = threading.Thread(target=Fulfillment(app).run, args=(stop,), daemon=True)
    delivery.start()
    background.start()
    reconciliation.start()
    try:
        with LocalServer(app, CONFIG["server"]["port"]) as server:
            print(f"Website running at http://127.0.0.1:{server.server_port}")
            server.serve_forever()
    finally:
        stop.set()
        background.join()
        reconciliation.join(timeout=5)
        delivery.join(timeout=5)


if __name__ == "__main__":
    try:
        start()
    except KeyboardInterrupt:
        pass
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except (OSError, psycopg.Error):
        raise SystemExit("Startup failed. Check PostgreSQL, migrations, storage and listening port.") from None
