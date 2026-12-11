# Database Paywall Demo

## Overview

A local proof of concept for a self-service database diagnostic and repair platform. Customers can upload diagnostic output, receive a free health assessment, and purchase a customized repair script without creating an account or sharing database credentials.

No external services, third-party Python packages or real payment providers are required.

## Running locally

Requires Python 3.12. From the project root:

```bash
python server.py
```

Open http://localhost:8000 and upload `samples/database_output.json`.

## Customer workflow

1. Download the free diagnostic SQL script.
2. Run the script locally against a supported database and export diagnostic output (simulated with the supplied sample JSON in this demo).
3. Upload the JSON output to the website.
4. The backend validates and saves the upload, calculates a health score and generates a customer-specific SQL repair file.
5. Review the free summary. Detailed findings and repair files remain private.
6. Simulate a $50 payment to unlock the detailed results and download the physical repair file.

## Architecture

- Frontend: HTML, CSS and JavaScript in `public/index.html`.
- Backend: Python HTTP server in `server.py`.
- Report metadata: in-memory Python dictionary, keyed by anonymous session.
- File storage: local filesystem outside the public directory.
- Authorization: server-side session, expiration and payment checks.
- Payment: simulated only.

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

Generated uploads and repair scripts are runtime files and should not be committed to Git. The `.gitkeep` files preserve the empty directories.

## API endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/` | Serve the website |
| GET | `/api/diagnostic` | Download the free SQL file |
| POST | `/api/upload` | Validate and store JSON; generate report and repair file |
| GET | `/api/status` | Return free preview and report status |
| GET | `/api/results` | Return detailed findings after payment |
| GET | `/api/download` | Download the physical repair file after payment |
| POST | `/api/pay` | Simulate payment and extend retention |
| POST | `/api/reset` | Delete current report and associated files |

The original `/api/create` simulation is a legacy route and is not used by the current upload workflow.

## Paywall and retention

The server stores the complete report metadata and references to the physical upload and repair files. The browser receives only the free summary until payment. Protected requests return HTTP 403 for unpaid reports or HTTP 404 for missing or expired reports. The download endpoint reads the SQL file from disk only after authorization.

Unpaid reports expire after 60 seconds; simulated payment extends retention to five minutes. Expiration removes both the report record and its physical upload and repair files. A background thread checks expiration every second, and GET requests also enforce the deadline. Manual reset deletes the current report and its files. Uploading a replacement removes the previous report files, including paid files in this demo. Startup cleanup removes orphaned generated files matching the upload and repair filename patterns. The original diagnostic script, sample input and .gitkeep files are preserved.

## Illustrative diagnostic rules

The sample JSON contains fictional table fragmentation measurements. Scores begin at 100, with 20 points deducted for each measurement of 70% or greater and 10 points for each measurement from 30% to below 70%. Scores cannot fall below zero. Generated SQL proposes SQL Server index maintenance using the supplied table names and assumes the `dbo` schema. All generated commands are commented out for safety.

## Development progress

- [x] Create backend storage structure.
- [x] Implement free diagnostic downloads.
- [x] Accept and store actual uploads.
- [x] Process uploaded files and generate dynamic reports.
- [x] Generate physical repair scripts and protect downloads.
- [x] Automatically delete expired and superseded customer files.
- [ ] Complete backend visualization and end-to-end testing.

## Verified behavior through Step 6

- Unpaid expiration removes both generated files and report metadata.
- Manual reset removes both files.
- Replacement uploads remove the previous files.
- Simulated payment extends retention to five minutes; files remain downloadable beyond the original 60-second deadline.
- Restart clears orphaned generated files.

These results reflect local tests completed during development.

## Limitations

- Payment is simulated; no real payment verification exists.
- The free SQL collector does not yet export the full sample JSON schema.
- Diagnostic rules are illustrative, not validated maintenance recommendations.
- Report metadata is lost on server restart; generated files are cleared during startup.
- Each new upload replaces the previous report, even if purchased.
- The current frontend storage indicators do not independently check physical file existence; this is the final milestone.
- Deletion removes local files, not previously downloaded copies or securely erased disk sectors.
- Each anonymous session holds one active report.
- No production authentication, durable purchase recovery or deployment security.

Use fictional sample data only. Do not execute generated demo SQL against production databases.

## Production considerations

Persistent report metadata, verified payment webhooks, secure session management, private file storage, automated retention, input validation, rate limiting and validated database-specific repair logic would be required for a commercial deployment.
