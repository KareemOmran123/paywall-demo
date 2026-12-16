
from http.server import HTTPServer, BaseHTTPRequestHandler
from http.cookies import SimpleCookie
from pathlib import Path
from dotenv import load_dotenv
import json
import secrets
import time
import threading
import os

# Locate configuration file in the main project folder.
CONFIG_PATH = Path(__file__).parent / "config.json"

# Load private environment variables from .env file
load_dotenv(Path(__file__).parent / ".env")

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
        "server"
    ]

    for section in required_sections:
        if section not in config or not isinstance(config[section], dict):
            raise RuntimeError(
                f"Configuration error: Missing or invalid section '{section}'"
            )

    # Make sure every required setting exists.
    required_settings = {
        "reports": [
            "unpaid_expiry_seconds",
            "paid_retention_seconds"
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
        1
    )

    validate_integer(
        config["reports"]["paid_retention_seconds"],
        "reports.paid_retention_seconds",
        1
    )

    # Validate upload settings.
    validate_integer(
        config["uploads"]["max_size_mb"],
        "uploads.max_size_mb",
        1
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
    if not isinstance(config["server"]["host"], str) or not config["server"]["host"].strip():
        raise RuntimeError(
            "Configuration error: server.host must be a non-empty string"
        )

    validate_integer(
        config["server"]["port"],
        "server.port",
        1,
        65535
    )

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

# Pull report expiration settings from config.json
UNPAID_EXPIRY = CONFIG["reports"]["unpaid_expiry_seconds"]
PAID_EXPIRY = CONFIG["reports"]["paid_retention_seconds"]

# Convert the configured upload limit from MB to bytes.
MAX_UPLOAD_SIZE = CONFIG["uploads"]["max_size_mb"] * 1024 * 1024

# Pull diagnostic scoring rules from config.json.
CRITICAL_THRESHOLD = CONFIG["diagnostics"]["critical_threshold"]
WARNING_THRESHOLD = CONFIG["diagnostics"]["warning_threshold"]

CRITICAL_SCORE_DEDUCTION = CONFIG["diagnostics"]["critical_score_deduction"]
WARNING_SCORE_DEDUCTION = CONFIG["diagnostics"]["warning_score_deduction"]

# Pull server hosting settings from config.json.
SERVER_HOST = CONFIG["server"]["host"]
SERVER_PORT = CONFIG["server"]["port"]

# This is essentially our temporary database. All customer
# reports and repair scripts are held here in limbo.
# In production, we could use something like Redis. (Remote Dictionary Server)
reports = {}

# Makes sure two threads aren't modifying our storage
# at the same time.
lock = threading.Lock()

# Read customer upload file and generate report based on information in the file. 
def process_output_file(path):

    # Read physical file from storage folder
    data = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(data, dict):
        raise ValueError("Invalid output file format")

    tables = data.get("tables")

    if not isinstance(tables, list):
        raise ValueError("Invalid output file format")

    health_score = 100
    critical_issues = 0
    warnings = 0
    issues = []

    # Store proposed repair command for each issue found
    repair_commands = []

    # Go through each table and check for issues based on the output file data.
    for table in tables:

        table_name = table["table_name"]
        fragmentation = table["fragmentation"]

        if not isinstance(table_name, str):
            raise ValueError("Invalid table name")

        if not isinstance(fragmentation, (int, float)):
            raise ValueError("Invalid fragmentation")

        if not 0 <= fragmentation <= 100:
            raise ValueError("Invalid fragmentation value")

        # Anything at or above our configured critical threshold is a critical issue.
        if fragmentation >= CRITICAL_THRESHOLD:

            critical_issues += 1
            health_score -= CRITICAL_SCORE_DEDUCTION

            issues.append(
                f"{table_name}: {fragmentation}% fragmentation (Critical)"
            )

            # Generate a proposed repair for this specific table
            safe_name = table_name.replace("]", "]]")

            repair_commands.append(
                f"ALTER INDEX ALL ON [dbo].[{safe_name}] REBUILD;"
            )

        # Anything at or above our warning threshold but below critical is a warning.
        elif fragmentation >= WARNING_THRESHOLD:

            warnings += 1
            health_score -= WARNING_SCORE_DEDUCTION

            issues.append(
                f"{table_name}: {fragmentation}% fragmentation (Warning)"
            )

            # Generate less intensive maintenance recommendation for this specific table
            safe_name = table_name.replace("]", "]]")

            repair_commands.append(
                f"ALTER INDEX ALL ON [dbo].[{safe_name}] REORGANIZE;"
            )

    # Return generated report to backend
    return {
        "health_score": max(0, health_score),
        "critical_issues": critical_issues,
        "warnings": warnings,
        "issues": issues,
        "repair_commands": repair_commands
    }

# Take repair recommendations from diagnostic engine and turn them into an actual SQL file on the backend
def generate_repair_file(report_id, generated_report):

    filename = f"{report_id}_repair.sql"

    path = (
        Path(__file__).parent
        / "storage"
        / "repair_scripts"
        / filename
    )

    # Adds basic information to the top of the script
    lines = [
        "-- Database Repair Script",
        f"-- Report ID: {report_id}",
        "-- Generated by Paywall Demo",
        "-- DEMONSTRATION PURPOSES ONLY",
        "-- All commands are disabled for safety",
        ""
    ]

    # Add repair commands based on the issues identified in the customers uploaded file
    for command in generated_report["repair_commands"]:

        for line in command.splitlines():
            lines.append(f"-- {line}")

    if not generated_report["repair_commands"]:
        lines.append("-- No repair commands required under demo rules.")

    # Physically save generated script to storage folder
    path.write_text("\n".join(lines), encoding="utf-8")

    print("REPAIR SCRIPT CREATED:", filename)

    return path

# When the customer report is no longer needed we need to delete the physical files associated with it. 
def delete_report_files(report):

    # These are the two customer-specific files we are temporarily holding on the backend
    for key in ("upload_path", "repair_path"):

        file_path = report.get(key)

        if file_path:
            path = Path(file_path)

            # Make sure file exists before deleting
            if path.is_file():
                path.unlink()
                print("FILE DELETED:", path.name)

# This runs continuously in the background and checks whether
# any of our stored reports have expired.
def cleanup_reports():
    while True:
        with lock:
            now = time.monotonic()

            # Identify all reports that have passed their
            # expiration time.
            expired = [
                key for key, report in reports.items()
                if report["expires_at"] <= now
            ]

            # If the customer never paid and their time is up,
            # we no longer need to hold their report or script.
            # Paid reports are also deleted once their retention
            # period expires.
            for key in expired:
                report = reports[key]

                # Delete physical files first. If deletion fails, retain report so cleanup can try again
                try:
                    delete_report_files(report)

                except OSError as error:
                    print("CLEANUP FAILED:", error)
                    continue

                # Once files are gone, remove the report itself from temp memory.
                print("DELETED REPORT:", report["report_id"])

                del reports[key]

        # We're checking for expired reports every second.
        time.sleep(1)


# This is where we're defining how the backend responds
# to requests coming in from the customer's browser.
class Server(BaseHTTPRequestHandler):

    # Since we're not requiring users to create an account,
    # we need another way of identifying them.
    # We're doing that through an anonymous session cookie.
    def get_session(self):
        cookies = SimpleCookie(self.headers.get("Cookie", ""))

        if "session_id" in cookies:
            return cookies["session_id"].value

        return None


    # This is just a reusable function for sending information
    # from the backend to the frontend.
    def send_json(self, data, status=200, session=None):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")

        # We don't want the browser caching sensitive reports.
        self.send_header("Cache-Control", "no-store")

        # If this is a new customer session, we're giving their
        # browser a cookie so we can recognize them later
        # without requiring a login.
        if session:
            self.send_header(
                "Set-Cookie",
                f"session_id={session}; Path=/; HttpOnly; SameSite=Strict"
            )

        self.end_headers()
        self.wfile.write(json.dumps(data).encode())


    # GET requests are essentially the frontend asking
    # the backend for information.
    def do_GET(self):

        # If the customer is just visiting the website,
        # send them the HTML page.
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()

            path = Path(__file__).parent / "public" / "index.html"
            self.wfile.write(path.read_bytes())
            return

        # This allows the customer to download free script from backend folder.
        if self.path == "/api/diagnostic":

            path = (
                Path(__file__).parent
                / "storage"
                / "diagnostic_scripts"
                / "diagnostic.sql"
            )

            # Make sure the file actually exists before trying to send it to the client.
            if not path.is_file():
                self.send_json({"error": "Script not found"}, 404)
                return

            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header(
                "Content-Disposition",
                'attachment; filename="diagnostic.sql"'
            )
            self.end_headers()

            # Read the contents of the diagnostic script file and send it to the client.
            self.wfile.write(path.read_bytes())
            return

        # Before returning any report information, we need
        # to figure out which customer is making the request.
        session = self.get_session()

        with lock:

            # Retrieve only the report associated with
            # this customer's anonymous session.
            report = reports.get(session)

            # Double-check that the report hasn't expired.
            # We don't want to release an expired report even
            # if our background cleanup hasn't run yet.
            if report and report["expires_at"] <= time.monotonic():

                # Even if background cleanup has not run yet, we do not want to allow access to expired reports
                try:
                    delete_report_files(report)
                    print("DELETED REPORT:", report["report_id"])
                    del reports[session]

                except OSError as error:
                    print("CLEANUP FAILED:", error)

                report = None

            # This is our free preview endpoint.
            # We're explicitly deciding what information the
            # customer is allowed to see before they pay.
            if self.path == "/api/status":

                # Locate our free diagnostic script so the frontend can confirm whether it exists
                diagnostic_path = (
                    Path(__file__).parent
                    / "storage"
                    / "diagnostic_scripts"
                    / "diagnostic.sql"
                )

                diagnostic_exists = diagnostic_path.is_file()

                # If the customer doesnt have an active report, there are no customer specific files to display
                if not report:
                    self.send_json({
                        "stored": False,
                        "diagnostic_exists": diagnostic_exists,
                        "upload_exists": False,
                        "repair_exists": False
                    })
                    return

                # Retrieve the actual file locations associated with this customers report
                upload_path = Path(report["upload_path"]) if report.get("upload_path") else None
                repair_path = Path(report["repair_path"]) if report.get("repair_path") else None

                # Physically check whether both files exists. We are no longer assuming they exist just because the report is stored in memory
                upload_exists = upload_path is not None and upload_path.is_file()
                repair_exists = repair_path is not None and repair_path.is_file()

                # Notice we're only returning the summary
                # and some information about the report status.
                # The actual findings and repair script are
                # still sitting on the backend.
                self.send_json({
                    "stored": True,
                    "diagnostic_exists": diagnostic_exists,
                    "upload_exists": upload_exists,
                    "repair_exists": repair_exists,

                    "upload_filename": upload_path.name if upload_exists else None,
                    "repair_filename": repair_path.name if repair_exists else None,

                    "upload_size": upload_path.stat().st_size if upload_exists else 0,
                    "repair_size": repair_path.stat().st_size if repair_exists else 0,
                    "session_id": session[:8] + "...",
                    "report_id": report["report_id"],
                    "health_score": report["health_score"],
                    "critical_issues": report["critical_issues"],
                    "warnings": report["warnings"],
                    "paid": report["paid"],
                    "seconds_remaining": max(
                        0,
                        int(report["expires_at"] - time.monotonic())
                    ),
                    "expiry_duration_seconds": (
                        PAID_EXPIRY if report["paid"] else UNPAID_EXPIRY
                    )
                })

            # This is the endpoint the customer needs to access
            # in order to retrieve their actual results and script.
            elif self.path == "/api/results":

                # First, make sure their report still exists.
                # If it's been deleted, there's nothing to unlock.
                if not report:
                    self.send_json(
                        {"error": "Report expired or does not exist"},
                        404
                    )
                    return

                # THIS IS THE ACTUAL PAYWALL.
                # We're checking payment status on the backend,
                # not the frontend. If they haven't paid,
                # we reject the request and stop right here.
                if not report["paid"]:
                    self.send_json(
                        {"error": "Payment required"},
                        403
                    )
                    return

                # The only way to reach this line is if the
                # customer's report exists and has been paid for.
                # We can now release the private information.
                self.send_json(report["private_results"])

            # This is where the customer requests their actual repair script from the backend storage folder
            elif self.path == "/api/download":

                # Make sure customer report still exists
                if not report:
                    self.send_json(
                        {"error": "Report expired or does not exist"}, 404
                    )
                    return 

                # Apply same paywall to physical file downloads. Doesnt read the file until payment is confirmed
                if not report["paid"]:
                    self.send_json(
                        {"error": "Payment required"}, 403
                    )
                    return

                # Retrieve location of this customers script
                repair_path = report.get("repair_path")

                if not repair_path:
                    self.send_json(
                        {"error": "Repair script not found"}, 404
                    )
                    return
                path = Path(repair_path)

                # Confirm physical file exists
                if not path.is_file():
                    self.send_json(
                        {"error": "Repair script not found"}, 404
                    )
                    return

                # Payment has been confirmed so now we read the physical file and send it to the customer
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "application/octet-stream"
                )
                self.send_header(
                    "Content-Disposition",
                    f'attachment; filename="{path.name}"'
                )
                self.send_header("Cache-Control", "no-store")
                self.end_headers()

                self.wfile.write(path.read_bytes())
                return

            # If someone requests an endpoint that doesn't
            # exist, we're not returning anything useful.
            else:
                self.send_json({"error": "Not found"}, 404)


    # POST requests are the frontend asking the backend
    # to perform an action or change something.
    def do_POST(self):

        session = self.get_session()

        # Receive the output file that the customer uploades and store it in the backend.
        if self.path == "/api/upload":

            # Figure out how much data the browser is sending
            content_length = int(self.headers.get("content-Length", 0))

            # Make sure customer sends something
            if content_length <= 0:
                self.send_json({"error": "No file uploaded"}, 400)
                return

            # Check max upload size configured for the application
            if content_length > MAX_UPLOAD_SIZE:
                self.send_json({"error": "File too large"}, 413)
                return

            # Read the content of the uploaded file
            file_data = self.rfile.read(content_length)

            # Make sure its a valid JSON
            try:
                json.loads(file_data)
            except (ValueError, UnicodeError):
                self.send_json({"error": "Invalid JSON file"}, 400)
                return

            # Give each upload its own filename so customers uploading files with the same name don't overwrite each other.
            upload_id = secrets.token_hex(6)
            filename = f"{upload_id}_output.json"

            # Determine where file should be stored
            path = (
                Path(__file__).parent
                / "storage"
                / "uploads"
                / filename
            )

            # Write the uploaded file to the folder
            path.write_bytes(file_data)

            print("FILE UPLOADED:", filename)

            # Read customer file and generate report
            try:
                generated_report = process_output_file(path)
            except (ValueError, KeyError, TypeError):
                path.unlink(missing_ok=True)
                self.send_json(
                    {"error": "Invalid output file format"}, 400
                )
                return

            # Generate physical repair script using findings from customers uploaded file
            repair_path = generate_repair_file(
                upload_id,
                generated_report
            )

            # Identify customer without login
            if not session:
                session = secrets.token_urlsafe(32)

            # Store generated report against their session
            with lock:

                # if customer already has a report remove old files before replacing it
                previous_report = reports.get(session)

                if previous_report:
                    try:
                        delete_report_files(previous_report)
                    except OSError as error:
                        print("CLEANUP FAILED:", error)

                        # Remove the newly generated files since we couldnt replace previous report
                        delete_report_files({
                            "upload_path": str(path),
                            "repair_path": str(repair_path)
                        })

                        self.send_json({
                            "error": "Unable to replace previous report"
                        }, 500)

                        return

                    print("REPLACED REPORT:", previous_report["report_id"])
                # Temp database holding customer specific report information and references to the physical files.
                reports[session] = {
                    "report_id": upload_id,
                    "health_score": generated_report["health_score"],
                    "critical_issues": generated_report["critical_issues"],
                    "warnings": generated_report["warnings"],
                    
                    # Keep track of where their uploaded file is stored
                    "upload_path": str(path),

                    # Keep track of where this customers repair script lives
                    "repair_path": str(repair_path),

                    # Report starts off unpaid
                    "paid": False,

                    # Start the expiration timer for this report
                    "expires_at": time.monotonic() + UNPAID_EXPIRY,

                    # This is the information we're holding in limbo until the customer pays.
                    "private_results": {
                        "issues": generated_report["issues"],
                    }
                }

            print("CREATED REPORT:", upload_id)
            
            # Confirm that file was successfully stored
            self.send_json({
                "message": "File uploaded and report generated",
                "filename": filename,
                "size_bytes": len(file_data)
            }, session=session)

            return

        with lock:

            if self.path == "/api/pay":

                report = reports.get(session)

                # Make sure the report still exists and hasn't
                # expired before allowing the purchase.
                if not report or report["expires_at"] <= time.monotonic():
                    self.send_json(
                        {"error": "Report expired or does not exist"},
                        404
                    )
                    return

                # Once payment is confirmed, we're changing
                # the status of this specific customer's report.
                if not report["paid"]:
                    report["paid"] = True

                    # Since they've paid, we're extending the
                    # expiration time so they have enough time
                    # to retrieve and download their script.
                    report["expires_at"] = (
                        time.monotonic() + PAID_EXPIRY
                    )

                print("PAID REPORT:", report["report_id"])

                # We're confirming payment here. The customer
                # can now request the previously locked results.
                self.send_json({
                    "message": "Payment successful"
                })

            # Allows to manually delete a customer report and its 
            elif self.path == "/api/reset":

                report = reports.get(session)
                if report:
                    try:
                        delete_report_files(report)
                    except OSError as error:
                        print("CLEANUP FAILED:", error)

                        self.send_json({
                            "error": "Unable to delete report files"
                        }, 500)

                        return

                    del reports[session]

                    print("DELETED REPORT:", report["report_id"])

                self.send_json({
                    "message": "Report and associated files deleted"
                })

            else:
                self.send_json({"error": "Not found"}, 404)


# Everything above defines how the server should behave.
# This section actually starts it.
if __name__ == "__main__":

    # Since the report metadata is currently stored in memory restarting the server
    # means we lose our report records. Clear any leftover customer files from previous runs
    storage_path = Path(__file__).parent / "storage"

    for folder, pattern in (
        ("uploads", "*_output.json"),
        ("repair_scripts", "*_repair.sql")
    ):
        folder_path = storage_path / folder

        for file_path in folder_path.glob(pattern):

            if file_path.is_file():
                file_path.unlink()
                print("STARTUP CLEANUP:", file_path.name)

    # Start a separate background process that continuously
    # cleans up expired reports, even if nobody is on the website.
    threading.Thread(
        target=cleanup_reports,
        daemon=True
    ).start()

    # We're hosting everything locally on our own computer
    # for the purposes of this demonstration.
    server = HTTPServer((SERVER_HOST, SERVER_PORT), Server)

    print(f"Website running at http://{SERVER_HOST}:{SERVER_PORT}")
    print("Press Ctrl+C to stop the server.")

    # Keep the server running so it can continue receiving
    # and responding to requests from the frontend.
    server.serve_forever()
