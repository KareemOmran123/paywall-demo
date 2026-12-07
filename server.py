
from http.server import HTTPServer, BaseHTTPRequestHandler
from http.cookies import SimpleCookie
from pathlib import Path
import json
import secrets
import time
import threading


# For the demo, we're giving unpaid reports 60 seconds before
# deleting them. If the user pays, we'll retain the report for
# another 5 minutes so they have time to download it.
UNPAID_EXPIRY = 60
PAID_EXPIRY = 300


# This is essentially our temporary database. All customer
# reports and repair scripts are held here in limbo.
# In production, we could use something like Redis. (Remote Dictionary Server)
reports = {}

# Makes sure two threads aren't modifying our storage
# at the same time.
lock = threading.Lock()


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
                print("DELETED REPORT:", reports[key]["report_id"])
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
                del reports[session]
                report = None

            # This is our free preview endpoint.
            # We're explicitly deciding what information the
            # customer is allowed to see before they pay.
            if self.path == "/api/status":

                # If there's no report in storage, there's
                # nothing for us to return.
                if not report:
                    self.send_json({"stored": False})
                    return

                # Notice we're only returning the summary
                # and some information about the report status.
                # The actual findings and repair script are
                # still sitting on the backend.
                self.send_json({
                    "stored": True,
                    "session_id": session[:8] + "...",
                    "report_id": report["report_id"],
                    "health_score": report["health_score"],
                    "critical_issues": report["critical_issues"],
                    "warnings": report["warnings"],
                    "paid": report["paid"],
                    "seconds_remaining": max(
                        0,
                        int(report["expires_at"] - time.monotonic())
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

            # Limit upload size to 5MB
            if content_length > 5242880:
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
            
            # Confirm that file was successfully stored
            self.send_json({
                "message": "File uploaded successfully",
                "filename": filename,
                "size_bytes": len(file_data)
            })

            return

        with lock:

            # This simulates a customer uploading their
            # database output and us processing the results.
            if self.path == "/api/create":

                # If this is a new customer, generate a random
                # session token. This is how we distinguish one
                # anonymous customer from another.
                if not session:
                    session = secrets.token_urlsafe(32)

                # Give this particular report its own identifier.
                report_id = secrets.token_hex(6)

                # This is where the generated diagnostic results
                # and repair script would be stored after processing.
                # For now, we're just using hardcoded information
                # to demonstrate the concept.
                reports[session] = {
                    "report_id": report_id,
                    "health_score": 70,
                    "critical_issues": 3,
                    "warnings": 8,

                    # Every new report starts off unpaid.
                    "paid": False,

                    # We're putting an expiration time on the
                    # report so we don't hold abandoned customer
                    # information indefinitely.
                    "expires_at": time.monotonic() + UNPAID_EXPIRY,

                    # This is the information we're holding
                    # in limbo until the customer pays.
                    "private_results": {
                        "issues": [
                            "Index fragmentation on Orders table",
                            "Missing index on Customers table",
                            "Outdated database statistics"
                        ],
                        "repair_script": (
                            "-- DEMO ONLY\n"
                            "-- ALTER INDEX IX_Orders "
                            "ON Orders REBUILD;"
                        )
                    }
                }

                # Logging this so we can actually see reports
                # being created in the backend terminal.
                print("CREATED REPORT:", report_id)

                # We're confirming the report was created,
                # but we're not sending the report itself.
                self.send_json(
                    {"message": "Report created"},
                    session=session
                )

            # This simulates the customer completing payment.
            # In production, this would happen after receiving
            # verified payment confirmation from Stripe.
            elif self.path == "/api/pay":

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

            # This is purely for demonstration purposes.
            # Rather than waiting for the timer, we can manually
            # delete the report and show what happens when
            # the information no longer exists on the backend.
            elif self.path == "/api/reset":

                report = reports.pop(session, None)

                if report:
                    print("DELETED REPORT:", report["report_id"])

                self.send_json({
                    "message": "Report deleted"
                })

            else:
                self.send_json({"error": "Not found"}, 404)


# Everything above defines how the server should behave.
# This section actually starts it.
if __name__ == "__main__":

    # Start a separate background process that continuously
    # cleans up expired reports, even if nobody is on the website.
    threading.Thread(
        target=cleanup_reports,
        daemon=True
    ).start()

    # We're hosting everything locally on our own computer
    # for the purposes of this demonstration.
    server = HTTPServer(("127.0.0.1", 8000), Server)

    print("Website running at http://localhost:8000")
    print("Press Ctrl+C to stop the server.")

    # Keep the server running so it can continue receiving
    # and responding to requests from the frontend.
    server.serve_forever()
