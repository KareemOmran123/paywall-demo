"""Local-only guest diagnostic demo. Start only against an already migrated database."""

from http.server import HTTPServer, BaseHTTPRequestHandler
from http.cookies import SimpleCookie, CookieError
from pathlib import Path
import json
import os
import re
import threading
from uuid import UUID

import psycopg

from email_config import validate_email_settings
from reports import Reports
from sessions import LIFETIME, RequestError
from storage_files import check_path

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


class LocalServer(HTTPServer):
    def __init__(self, app, port):
        self.app = app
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

    def reply(self, body, status=200, *, cookie=None, filename=None, html=False):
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
        if cookie:
            self.send_header("Set-Cookie", f"guest={cookie}; Max-Age={int(LIFETIME.total_seconds())}; "
                             "Path=/; HttpOnly; SameSite=Strict")
        self.end_headers()
        self.wfile.write(body)

    def header(self, name):
        values = self.headers.get_all(name, [])
        if len(values) > 1:
            raise RequestError(400, "Duplicate request header.")
        return values[0] if values else None

    def validate_request(self, post):
        port = self.server.server_port
        host = self.header("Host")
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:
            allowed.update({"127.0.0.1", "localhost"})
        origin = self.header("Origin")
        if (host not in allowed or (post or origin is not None) and origin != f"http://{host}"
                or self.header("Sec-Fetch-Site") not in (None, "none", "same-origin")
                or post and self.header("X-Demo-Action") != "explicit"):
            raise RequestError(403, "Same-origin request required.")
        if self.header("Transfer-Encoding") is not None:
            raise RequestError(400, "Unsupported transfer encoding.")
        cookies = SimpleCookie()
        cookies.load(self.header("Cookie") or "")
        return cookies["guest"].value if "guest" in cookies else None

    def upload_body(self):
        length = self.header("Content-Length")
        if length is None:
            raise RequestError(411, "Content-Length required.")
        if not re.fullmatch(r"[0-9]{1,12}", length) or not int(length):
            raise RequestError(400, "Invalid upload length.")
        size = int(length)
        if size > self.server.app.config["uploads"]["max_size_mb"] * 1024 * 1024:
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
            token = self.validate_request(post)
            self.route(post, token)
        except RequestError as error:
            self.reply({"error": str(error)}, error.status)
        except (CookieError, TimeoutError):
            self.reply({"error": "Invalid or incomplete request."}, 400)
        except (OSError, RuntimeError, psycopg.Error):
            self.reply({"error": "Service unavailable. Please retry."}, 503)
        except Exception:
            self.reply({"error": "Request failed."}, 500)

    def route(self, post, token):
        app = self.server.app
        if not post:
            if self.path == "/":
                page = check_path(Path(__file__).absolute().parent / "public" / "index.html")
                return self.reply(page.read_bytes(), html=True)
            if self.path == "/api/status":
                return self.reply(app.history(token))
        else:
            if self.path == "/api/upload":
                body = self.upload_body()
                key = uuid_value(self.header("Idempotency-Key"))
                return self.reply(app.upload(token, key, body), cookie=token)
            if self.header("Content-Length") not in (None, "0"):
                raise RequestError(400, "This action accepts no data.")
            if self.path == "/api/guest":
                return self.reply({"message": "Guest ready."}, cookie=app.guest(token))
            if self.path == "/api/diagnostic":
                return self.reply(app.diagnostic(token), filename="diagnostic.sql", cookie=token)
            if self.path == "/api/reset":
                return self.reply({"message": "Selection cleared. History retained."})

        match = re.fullmatch(r"/api/reports/([^/]+)(?:/(select|results|pay|download))?", self.path)
        if match:
            report_id = uuid_value(match[1])
            action = match[2]
            if not post and not action:
                return self.reply(app.summary(token, report_id))
            if action == "results":
                return self.reply(app.results(token, report_id, explicit=post), cookie=token if post else None)
            if post and action == "select":
                return self.reply(app.summary(token, report_id, select=True), cookie=token)
            if post and action == "pay":
                purchased = app.pay(token, report_id, uuid_value(self.header("Idempotency-Key")))
                return self.reply({"paid": True, "message": "Simulated payment confirmed."},
                                  cookie=token if purchased else None)
            if post and action == "download":
                return self.reply(app.download(token, report_id), cookie=token, filename="repair.sql")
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


def start():
    validate_config(CONFIG)
    app = Reports(CONFIG)
    app.maintenance.run_once(audit=True)
    stop = threading.Event()
    background = threading.Thread(target=worker, args=(app.maintenance, stop), daemon=True)
    background.start()
    try:
        with LocalServer(app, CONFIG["server"]["port"]) as server:
            print(f"Website running at http://127.0.0.1:{server.server_port}")
            server.serve_forever()
    finally:
        stop.set()
        background.join()


if __name__ == "__main__":
    try:
        start()
    except KeyboardInterrupt:
        pass
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except (OSError, psycopg.Error):
        raise SystemExit("Startup failed. Check PostgreSQL, migrations, storage and listening port.") from None
