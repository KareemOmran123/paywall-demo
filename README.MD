# Database Paywall Demo

A functional local proof of concept for a self-service database diagnostic and repair platform. Customers can upload diagnostic output, receive a free health assessment, and purchase a customized repair script without creating an account or providing database credentials to the website.

The project demonstrates file handling, anonymous sessions, temporary storage, server-side access control, and automatic cleanup. It does not require external services or third-party Python packages.

## Run locally

Requires Python 3.12 (developed using 3.12.10). From the repository root:

```sh
python server.py
```

Open http://localhost:8000. Use `samples/database_output.json` as the diagnostic output for the demo. Stop the server with Ctrl+C.

## Customer workflow

1. Download the free SQL diagnostic script.
2. In the intended commercial workflow, run it locally against a supported database and export the output. For this demo, use the supplied sample JSON instead; the sample SQL does not produce the complete JSON format.
3. Upload the output file using the single upload button.
4. The backend validates and saves the file, calculates a health score and generates a physical repair script.
5. The customer sees a free summary and has 60 seconds to purchase the detailed results and repair script.
6. Simulate a $50 payment to unlock the detailed findings and download the SQL file. Payment extends retention to five minutes from payment.
7. If the report expires, the backend removes its record and associated physical files. The original local output file can be uploaded again to create a new report.

## Project structure

```text
paywall-demo/
├── server.py
├── README.MD
├── .gitignore
├── public/
│   └── index.html
├── samples/
│   └── database_output.json
└── storage/
    ├── diagnostic_scripts/
    │   └── diagnostic.sql
    ├── uploads/
    │   └── .gitkeep
    └── repair_scripts/
        └── .gitkeep
```

Generated files are excluded from Git using `.gitignore`. Do not commit customer files or generated repair scripts. Previously tracked files must be untracked separately.

## Technical architecture

| Component | Implementation |
| --- | --- |
| Frontend | HTML, CSS, JavaScript |
| Backend | Python standard-library HTTPServer |
| Report metadata | In-memory Python dictionary |
| File storage | Local filesystem outside the public directory |
| Customer identification | Random anonymous session token in an HttpOnly, SameSite cookie |
| Report identification | Random report ID used in generated filenames |
| Payment | Simulated $50 payment |
| Expiration | Server-side monotonic clock and background cleanup thread |
| Visualization | Frontend polls backend status every second |

The backend stores the diagnostic findings, payment status, expiry and file references in memory. Uploaded JSON and generated SQL are physical files. The browser receives only the free summary and limited file metadata until payment is authorized. The visualization is scoped to the current session's report, not a global directory listing.

## Storage lifecycle

- `storage/diagnostic_scripts/`: Generic free SQL script. Never removed by report cleanup.
- `storage/uploads/`: Customer-specific diagnostic output, saved as `<report_id>_output.json`.
- `storage/repair_scripts/`: Generated SQL, saved as `<report_id>_repair.sql` and accessible through a protected endpoint.
- Unpaid reports expire after 60 seconds; paid reports expire five minutes after payment.
- Closing a tab does not pause the backend timer. Reopening the page with the same retained cookie can restore the active report.
- Expiration and manual reset remove report metadata and associated files. A new upload replaces the previous report for that session, including its files.
- Startup cleanup removes leftover generated files because report metadata does not survive a restart.
- Files already downloaded to a customer's device cannot be revoked by server cleanup.

## API endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/` | Serve the website |
| GET | `/api/diagnostic` | Download the free physical SQL file |
| POST | `/api/upload` | Validate, save and process JSON; create report and repair file |
| GET | `/api/status` | Return free summary, countdown and session-scoped file metadata |
| GET | `/api/results` | Return detailed findings after payment |
| POST | `/api/pay` | Simulate payment and extend retention |
| GET | `/api/download` | Deliver the physical repair file after authorization |
| POST | `/api/reset` | Delete the active report and associated files |

Protected endpoints check the session's report, expiration and payment status before releasing content. Unpaid requests return HTTP 403; absent or expired reports return HTTP 404. Invalid diagnostic uploads are rejected with HTTP 400; uploads larger than the demo's 1 MB limit are rejected with HTTP 413.

## Illustrative diagnostic logic

The sample JSON contains table names, object IDs and fictional fragmentation measurements. The score begins at 100.

| Fragmentation | Classification | Score deduction | Proposed SQL Server operation |
| --- | --- | --- | --- |
| 70% or greater | Critical | 20 | Rebuild indexes |
| 30% to below 70% | Warning | 10 | Reorganize indexes |
| Below 30% | No finding | 0 | None |

The minimum score is zero. For example, fragmentation values of 85%, 45% and 5% produce a score of 70/100, one critical issue and one warning. The repair file changes when the uploaded measurements change.

These are demonstration rules, not validated database maintenance recommendations. SQL generation assumes SQL Server and the `dbo` schema. All generated commands are commented out for safety. The free SQL script is read-only but does not collect all the fictional measurements used by the sample JSON.

## Demo verification

All seven development milestones were completed and tested locally by the project developer:

- [x] Storage folder structure
- [x] Free SQL download from disk, including changes without restarting the server
- [x] Real JSON upload and unique generated filenames
- [x] Dynamic report processing and anonymous sessions
- [x] Physical repair generation and protected downloads
- [x] Automatic expiration, manual deletion, report replacement and startup cleanup
- [x] Live file visualization and end-to-end testing

Final testing covered the complete purchase flow, unpaid access rejection, browser-session isolation, return to an existing report, expiration and reupload, and rejection of an invalid diagnostic file. Paid retention was verified beyond the original unpaid expiration window.

## Limitations and production considerations

This is a localhost proof of concept, not a production service. Use fictional sample data only.

- Payment is simulated; the payment endpoint does not verify any real transaction.
- Report metadata is volatile. Restarting the server removes active report access and clears generated files on startup.
- Each anonymous session holds one active report. A new upload can replace a paid report; there is no purchase recovery mechanism.
- The current session cookie may be lost when the browser closes. A production retention policy needs an appropriate persistent cookie and recovery mechanism.
- File deletion is ordinary filesystem deletion, not guaranteed secure erasure. Production cleanup must also account for failed writes, retries, backups and multiple server processes.
- A production implementation should use persistent metadata storage (e.g., PostgreSQL or appropriately configured Redis), private file storage, HTTPS, secure cookies, verified payment webhooks tied to the specific report, rate limits, robust input validation and monitoring.
- Real diagnostic rules and repair scripts must be validated for the supported database platforms, versions and workloads. Review, test and back up databases before applying actual maintenance commands.

## Project status

Local functional demo complete. The next phase, if pursued, would replace the illustrative diagnostic methodology and simulated payment flow with validated database-specific processing and production infrastructure.
