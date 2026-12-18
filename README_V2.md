# Database Paywall Demo V2

A local Windows demo of database diagnostics with a free summary and a
simulated paywall for detailed findings and a generated SQL repair script.

## Project Overview

[The original V1 demo](README.MD) is preserved at `v1.0.0`. Milestone 3 replaces
the temporary application state with PostgreSQL. Each guest can own multiple
reports, return after a restart and buy individual repairs. **Use fictional
data only.** The server retains every report and its diagnostic results
indefinitely. A lost or expired cookie permanently ends guest access.

| V2 status | Scope |
| --- | --- |
| Milestones 1 and 2 completed | V1 preservation, environment setup and centralized configuration |
| Milestone 3 accepted | Technical approval, both development migrations and owner browser acceptance recorded. Owner Git commit and merge pending |
| Milestone 4 planned | Guest access continues. Brevo preparation, readiness confirmation and separate owner authorization are required |
| Milestone 5 planned | Permanent verified accounts and transfer of guest reports |
| Milestones 6–10 planned | Products, Stripe test payments, dashboard, local administration and final testing |

The [V2 roadmap](PLANS.md) covers the full customer journey and approval
requirements. V2 will remain local.

## Technology

- The project runs on Windows with Python 3.12 (verified with 3.12.10).
- Python's standard library HTTP server serves a single HTML page with CSS
  and JavaScript. The application uses JSON configuration and python-dotenv.
- PostgreSQL 18.7 and Psycopg 3 provide persistence. The application needs
  a migrated development database. Integration tests require their own database.
- The existing unittest cases also run under pytest.

## Project Structure

This working tree includes local Milestone 3 files. The virtual environment,
Git metadata and generated caches are omitted.

```text
paywall-demo/
│
├── server.py
├── database.py           (connection validation)
├── migrate.py
├── migrations/
│   ├── 001_core.sql
│   └── 002_integrity_constraints.sql
├── sessions.py           (guest ownership and renewal)
├── diagnostics.py        (validation, scoring and commented SQL)
├── reports.py            (upload, previews, purchases and paid access)
├── storage_files.py      (private filesystem operations)
├── lifecycle.py          (publication, cleanup and reconciliation)
├── config.json
├── requirements.txt
├── requirements-dev.txt
├── pytest.ini
├── .env                  (private, local only)
├── .env.example
├── .gitignore
├── README.MD             (V1)
├── README_V2.md
├── AGENTS.md
├── PLANS.md
├── test_config.py
├── test_database.py
├── tests/
│   ├── conftest.py
│   ├── test_guard.py
│   ├── test_migrations.py
│   ├── test_diagnostics.py
│   ├── test_reports.py
│   ├── test_storage.py
│   ├── test_lifecycle.py
│   ├── test_concurrency.py
│   ├── test_http.py
│   └── test_frontend.js  (standalone simulated DOM checks)
│
├── public/
│   └── index.html
│
├── samples/
│   ├── database_ouput.json
│   └── scoring_test.json
│
└── storage/
    ├── diagnostic_scripts/
    │   └── diagnostic.sql
    ├── uploads/
    │   └── .gitkeep
    └── repair_scripts/
        └── .gitkeep
```

## Getting Started

### 1. Create a virtual environment

Run PowerShell from the repository root. Skip creation if `.venv` already exists.

```powershell
python -m venv .venv
```

Activate the environment in each new PowerShell session.

```powershell
.\.venv\Scripts\Activate.ps1
```

If activation is unavailable, use `.\.venv\Scripts\python.exe` in place of
`python` in the remaining commands.

### 2. Install dependencies

For the application alone, install the runtime requirements.

```powershell
python -m pip install -r requirements.txt
```

For development, the following command includes the runtime requirements and pytest.

```powershell
python -m pip install -r requirements-dev.txt
```

### 3. Configure environment variables

Create `.env` from the template only if it is missing.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
```

The server and migration runner use `database.py` to load the private
`.env` file. Enter credentials only there. Keep values out of chat, logs,
documentation and Git. Only the two database variables are used in Milestone 3.
The other names in the template are reserved for later work.

| Variable | Purpose |
|---|---|
| DATABASE_URL | Development database `paywall_demo` used by `database.get_connection()` |
| DATABASE_URL_TEST | Isolated database `paywall_demo_test` for PostgreSQL integration tests |
| STRIPE_SECRET_KEY | Stripe payment credentials |
| STRIPE_WEBHOOK_SECRET | Stripe webhook verification |
| BREVO_API_KEY | Brevo email delivery |
| SENDER_EMAIL | Customer email sender |
| ADMIN_EMAIL | Administrator email |
| APP_SECRET_KEY | Application security |

#### Development database

The owner reports completing development setup on this Windows machine,
including a successful Python connection. Reuse the existing role and
development database. The dependency installation in step 2 includes Psycopg 3
(version 3.3.10 in the current project environment).

For a fresh local development environment, follow these steps.

1. Install PostgreSQL 18.7 on Windows and ensure its local service is running.
   The owner uses pgAdmin 4 to manage the server.
2. Create a login role named `paywall_app`. Create the development database
   `paywall_demo` with that role as owner. Confirm that the application role
   can sign in to that database.
3. In the private `.env`, set `DATABASE_URL` to the development connection
   string for the local PostgreSQL host, configured port, `paywall_demo`
   database and `paywall_app` login. Keep the administrator account separate
   from the application connection.

#### Isolated integration test database

Reuse the owner's existing isolated database. For a fresh installation,
follow the steps below.

1. In pgAdmin 4, connect to the local PostgreSQL server with a role authorized
   to create databases and assign ownership. Under **Databases**, choose
   **Create** and then **Database**.
2. Enter `paywall_demo_test` as the database name, select `paywall_app` as
   **Owner** and save. If it already exists, confirm its name, owner and
   intended use before proceeding. Use this database only for integration tests.
3. Confirm that `paywall_app` can connect to `paywall_demo_test`. In a private
   editor, add `DATABASE_URL_TEST` on a separate line in `.env`. Set it to the
   test connection string using the local host, configured port, application
   login and `paywall_demo_test` database. Leave `DATABASE_URL` pointing to
   `paywall_demo`. Never print or share either connection string.

Use a local libpq keyword connection string with a single host, port,
database name, user and private password, or a simple PostgreSQL URI without
query options. The accepted hosts are `127.0.0.1`, `localhost` (pinned to IPv4)
and `::1` on port 5432. Avoid duplicate keys, services, extra parameters and
environment overrides. The guard rejects `PGSERVICE`, `PGHOSTADDR` and
`PGOPTIONS`. Both database roles must resolve to `paywall_app` for the
current and session user. The helper checks the actual database, both users
and server address and port on each connection before use. A missing or
unsafe test setting stops integration tests. There is no development fallback.

### 4. Apply the reviewed migrations explicitly

A fresh database receives `001_core.sql` and then
`002_integrity_constraints.sql` in one transaction. If the ledger already
contains 001, the runner verifies its name and checksum and applies only 002.
Migration 002 requires a diagnostic code with a non-whitespace character.
A report's payment cannot precede report creation. An attempt's completion
cannot precede attempt creation. Equal timestamps are valid.

Startup rejects a schema with only 001. If existing rows violate a new
constraint, the upgrade rolls back. Preserve the data and ledger and have
the owner and architect review the conflicting records before retrying.

The owner has already applied both migrations to the local development
database. No further migration is needed for this milestone on that installation.
For a fresh or outdated development installation, stop the server, verify
the settings privately, preserve existing data and files, and run the
following command from the project root.

```powershell
.\.venv\Scripts\python.exe migrate.py --target development
```

For the **isolated test database** only, the corresponding command is

```powershell
.\.venv\Scripts\python.exe migrate.py --target test
```

Both commands use the target's public schema. Pytest creates independent
schemas on the verified test connection and applies migrations itself.
`migrate.py` takes a PostgreSQL advisory transaction lock, validates contiguous
versions, names and SHA-256 checksums of normalized SQL text, and commits the
pending batch and ledger together. A repeat run reports zero applied migrations
when current. Never edit applied migrations or adjust the ledger by hand.

**Rollback and recovery.** A failed transaction rolls back its DDL and ledger
writes. Stop on a checksum or identity mismatch. Verify the selected database
and restore the reviewed SQL files from the trusted release. If the connection
dropped during commit, rerun the same target command to check the ledger and
apply only missing work. For an already committed faulty change, keep the
application stopped, preserve a matched database and file backup, and prepare
a reviewed forward migration. Destructive development rollback or restoration
requires separate owner approval. Never start the old destructive server on
retained storage. The following test rehearses rollback of a committed schema
by dropping and rebuilding only a fresh, verified disposable test schema.

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_migrations.py
```

### 5. Configure the local demo

`server.py` validates `config.json` on import. Restart to apply changes.
This example matches the repository defaults.

```json
{
  "reports": {
    "unpaid_expiry_seconds": 60
  },
  "uploads": {
    "max_size_mb": 5
  },
  "diagnostics": {
    "critical_threshold": 70,
    "warning_threshold": 30,
    "critical_score_deduction": 20,
    "warning_score_deduction": 10
  },
  "server": {
    "host": "127.0.0.1",
    "port": 8000
  }
}
```

| Section | Behavior |
| --- | --- |
| Reports | Unpaid file duration in whole seconds, 1 to 2,147,483,647. The deadline is fixed at acceptance. Changes affect new reports only |
| Uploads | Positive whole MiB up to 1024. Keep the 5 MiB default for local use because processing uses memory |
| Diagnostics | Integer thresholds and deductions from 0 through 100. Critical must exceed warning |
| Server | IPv4 loopback only, port 1–65535. Keep the same hostname when returning with a cookie |

### 6. Start the application

```powershell
.\.venv\Scripts\python.exe server.py
```

Open [the local demo](http://127.0.0.1:8000). Stop with Ctrl+C. Startup verifies
development identity, migration history, required tables and consistency
triggers before opening storage. It reconciles a bounded batch of interrupted
operations, resumes authorized cleanup, starts the worker and serves HTTP.
An unavailable database or unsupported migration version stops startup.
Startup never applies migrations and never sweeps the storage directories.

## Owner acceptance record

The owner and technical architect approved the Milestone 3 implementation.
The owner ran the development migration command and received
`Verified development database. Applied 2 migration(s).` Versions 001 and
002 are applied to `paywall_demo`. The owner then started the application
and verified the following behavior in the browser and PostgreSQL.

| Check | Observed result |
| --- | --- |
| Startup and guest ownership | The page rendered successfully. PostgreSQL showed one guest record. |
| First report and payment | The score was 70/100. PostgreSQL confirmed the simulated USD 50.00 purchase, and the guest could access the purchased findings. |
| Independent second report | The score was 50/100. Its unpaid files were deleted at expiry and its record remained. Both files for the paid report stayed available. |
| Restart and isolation | History persisted across restart. PostgreSQL retained two reports and two diagnostic snapshots. A separate browser session showed empty history. |
| Interrupted upload | Retrying after the server interruption created exactly one new report, bringing the total to three. |
| Invalid JSON | The page displayed a correction message and hid Retry Upload. The report count remained three. |

## Repeatable browser checks

1. Download the free diagnostic script. It lists SQL Server tables and IDs.
   The sample script does not produce fragmentation JSON. The server never
   executes scripts. Use the supplied fictional files for this workflow.
2. Upload `samples/database_ouput.json` (spelling as stored). Expect 70/100,
   one critical issue and one warning. Try private results before purchase.
   Expect HTTP 403 and a preview without table names or repair commands.
3. Before the unpaid timer expires, simulate the $50.00 purchase. Expect the
   countdown to disappear and the findings and repair download to unlock.
   All proposed SQL commands must be commented. No money moves.
4. Choose **New Diagnostic**. The selection clears and history remains.
   Upload `samples/scoring_test.json`. Expect 50/100, two critical issues
   and one warning. The new report is selected and locked independently.
5. Leave the second report unpaid past its deadline. Expect the preview to
   remain, purchase to be disabled and both physical file states to become
   deleted after cleanup. Select the first report again and verify access.
6. Restart the server and reopen the same origin in the same browser.
   Check both reports, paid findings and download again. A fresh private
   browser session should have no history. Confirm that polling and refreshing
   the page do not issue a new cookie. Keep cookie contents private.
7. With the page open, stop the server and choose a sample file. Expect
   **Retry Upload** to appear even if guest initialization fails. Restart
   the server and click Retry Upload without reloading the page. Expect one
   new report. Repeat the offline selection and choose New Diagnostic to
   discard the pending file. Retry Upload should disappear.
8. Select an invalid JSON file. Expect a correction message and no retry
   button. Select a valid sample to start a new upload.

## Application architecture

### Ownership and browser requests

The page starts a guest session on an explicit diagnostic action. The
host-only `guest` cookie contains a token generated from 32 random bytes.
It has a 90-day Max-Age, HttpOnly, SameSite=Strict and Path=/. Local loopback
HTTP does not require HTTPS. PostgreSQL stores only the SHA-256 digest.
The token proves ownership. An expired, revoked or unknown token cannot
authorize a report. Starting a fresh session grants no earlier history.
No independent guest recovery, permanent account or customer ID exists.

Successful diagnostic downloads, uploads, selections, explicit findings
requests, repair downloads and first purchases renew both the server deadline
and cookie for 90 days. Page loads, polling, automatic findings retrieval,
reset and rejected actions never extend the deadline. Session expiry leaves
all data and the separate unpaid file deadlines unchanged.

All traffic is loopback only. The server checks the Host name and port and
rejects foreign origins and cross-site fetches. Browser POSTs must supply the
matching HTTP Origin and the `X-Demo-Action` header with value `explicit`.
The page sends these requests through same-origin fetch. API responses and
downloads use no-store. No static route serves private storage.

| Request | Behavior |
| --- | --- |
| GET /api/status | Poll guest history and diagnostic availability without renewing access |
| POST /api/guest | Establish a fresh guest if necessary, or preserve the valid cookie unchanged |
| POST /api/diagnostic | Download the free diagnostic SQL |
| POST /api/upload | Submit UTF-8 JSON with a positive Content-Length and application/json content type |
| GET /api/reports/{id} | Read the free preview |
| POST /api/reports/{id}/select | Select an owned report explicitly |
| POST /api/reports/{id}/pay | Make a simulated purchase with no client payment fields |
| GET or POST /api/reports/{id}/results | Read paid results automatically or explicitly, respectively |
| POST /api/reports/{id}/download | Retrieve the verified paid repair |
| POST /api/reset | Acknowledge New Diagnostic. Selection lives in the page |

Report IDs and upload and purchase `Idempotency-Key` values are canonical
UUID v4 identifiers. The server checks the guest and specific report on every
protected action. A missing or foreign report returns 404. Unpaid private
access returns 403. Duplicate Host, Origin and Content-Length headers on
upload or purchase requests return 400 before any state change.

### Upload and purchase retries

The page keeps the selected file and upload key in memory during a network
or temporary service failure, including a failure while starting a guest
session. Use **Retry Upload** on the same page. Refreshing the page clears
the pending file. Check history first if a response was lost. Selecting a
file again creates a fresh key. New Diagnostic clears pending data even
when the server is offline. Terminal input errors clear the retry control
and prompt the user to correct the file or choose another.

The current request size limit applies before retry lookup. If the limit
falls below a previously accepted file's size, resubmission returns 413.
The existing report stays in authorized history with its original access
rules. Within the limit, the same guest, key and SHA-256 content digest
identify the original upload. The server reuses the existing report, snapshot,
file records and deadline and can resume interrupted publication. It runs
current validation and scoring only for new operations. A mismatched guest
or different content cannot claim the old report.

A purchase retry for the same owned report and key returns the original
success or controlled failure without creating or changing an attempt.
Even after a later success, a failed key still returns its original failure.
A fresh purchase key remains subject to all eligibility checks. A key used
for another report cannot authorize or disclose that report.

### Diagnostics and persistence

Supply a `tables` array with a printable, nonblank `table_name` and numeric
`fragmentation` from 0 to 100 per table. Optional fields are a top-level
`database_name` and signed 32-bit integer `object_id` on each table. Names
are limited to 128 characters. Extra or duplicate fields, booleans in numeric
fields and non-finite values are rejected. The fictional score starts at 100
and floors at zero. By default, 70% and above costs 20 points and proposes
rebuilding indexes. From 30% up to 70% costs 10 and proposes reorganizing
indexes. The generator assumes the SQL Server dbo schema.

| Sample | Score | Critical | Warnings | Commented commands |
| --- | ---: | ---: | ---: | ---: |
| `database_ouput.json` | 70 | 1 | 1 | 2 |
| `scoring_test.json` | 50 | 2 | 1 | 3 |

- `schema_migrations` stores version, name, checksum and applied time.
- `guest_sessions` owns multiple `reports` through a mandatory foreign key.
  Internal IDs use bigint identities. Persistent timestamps are UTC.
- Each report keeps an immutable JSONB snapshot with healthy observations,
  findings, validated metadata, recommendations, ordered commands, scoring
  rules and versions. Relational preview columns must match the snapshot.
  The database holds no extra archive of raw upload bytes.
- `report_files` keeps exactly one upload and one repair per report. It stores
  server-generated UUID keys, sizes, SHA-256 digests and per-file state.
- `payment_attempts` supports pending, succeeded, failed and cancelled states.
  The only provider is simulated. Each attempt is for 5,000 USD minor units.
  A partial unique index permits one success per report. Deferred checks
  require the success timestamp and report payment to agree at commit.

### File lifetime, payment and failure recovery

Keep all reports, results, ownership, file metadata and payment history
indefinitely. A purchase keeps both physical files indefinitely. An unpaid
report retains its preview after file expiry. The server continues to enforce
the paywall after expiry. To purchase when time is up, cleanup has begun or
required files are unavailable, submit a new output. The server never
regenerates expired files.

Files are staged as private `.part` files in their destination folders.
The server commits the report with both staged rows, publishes the files,
verifies size and digest and marks the report ready. A lost commit response
requires reconciliation by durable keys before removing staged files. If the
database stays unavailable, leave the files in place. Restart and the worker
can finish tracked moves. Untracked remnants from a crash before commit and
unknown legacy files require owner investigation. Never bulk-delete them.

Guest actions acquire the guest lock first, then any operation lock, then the
owned report and its files. Maintenance starts with the report lock. Payment
checks the fresh time after locking and again after verifying both files.
Successful payment and the paid timestamp commit together. Cleanup checks
the same report, commits irreversible authorization for an overdue unpaid
report, then rechecks each file under lock before deletion. Missing files
after authorization count as removed. The worker checks for due work every
second in bounded batches. File errors are recorded separately with retry
delays from 2 to 60 seconds. A locked Windows file may remain until retry.
Release the lock or correct access permissions and let reconciliation resume.

Periodic integrity checks and downloads flag missing or damaged paid files.
Restore only a verified matching file from a trusted backup. Paid results
remain accessible from PostgreSQL. The inspector shows lifecycle states,
never private paths, storage keys or credential fragments.

## Automated verification

Run from the repository root in PowerShell with development dependencies
installed and the isolated test setting configured.

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m unittest discover -v
node --test tests/test_frontend.js
git diff --check
```

Before the review corrections, 109 pytest cases and 16 overlapping unittest
cases passed. The corrected Windows run passed **128 unique pytest tests**
with 67 offline and 61 PostgreSQL cases. All 16 overlapping unittest cases
passed again. No integration tests were skipped.

| Coverage | Cases | Environment |
| --- | ---: | --- |
| Configuration and connection helper | 16 | Unittest, including two mocked connection tests |
| Input, scoring, storage and safety guards | 51 | Offline, including mocked identities and a Windows junction |
| Migrations, upgrade, integrity checks and rollback | 10 | Real PostgreSQL |
| Sessions, ownership, snapshots, retries and constraints | 16 | Real PostgreSQL |
| Publication, payment failures, retention and recovery | 21 | Real PostgreSQL and disposable files |
| Lock ordering, contention and deadline races | 5 | Real PostgreSQL connections |
| Guest workflow, restart, requests and authorization | 9 | Loopback HTTP and real PostgreSQL |

The 61 database tests use random schemas inside `paywall_demo_test`. Setup
and teardown verify identity on the same connection. Tests use disposable
storage outside the project. Controlled clocks, injected failures and actual
PostgreSQL locks cover boundary conditions without waiting for full lifetimes.
The test CLI applied only 002 to the existing 001 public schema, then zero
on repeat. A fresh disposable schema received both versions.

Separately, seven frontend tests passed using the existing Node.js 22
built-in test runner, a simulated DOM and mocked HTTP responses. Node is
only needed for this standalone check. The technical architect independently
reran all seven successfully and verified both migration checksums.

The 128 pytest cases and seven standalone frontend tests account for
**135 distinct passing automated checks**. The overlapping unittest run
and independent rerun add no extra cases. The owner completed
[manual browser acceptance](#owner-acceptance-record) separately.

## Limitations and next milestones

V2 remains restricted to Windows and loopback-only access.
This is a single-machine demonstration with a shared local database role,
a standard-library HTTP server, HTTP cookies and trusted local directories.
Keep storage private and outside web roots. Path checks reject symlinks,
junctions, reparse points and hard-linked files. They assume no hostile local
process swaps paths between checks and I/O. File and database transactions
are separate. Reconciliation cannot replace a missing backup. Use fictional
data, especially on a machine with synced folders.

V3 defers public deployment, operational monitoring, production backup and
disaster recovery, administrator authentication, MFA, advanced role-based
access, production script security and advanced privacy controls. See
[PLANS.md](PLANS.md) for boundaries and account gates. Milestone 4 retains
guest access and requires completed Brevo account preparation, confirmed
readiness and separate owner authorization. Late payment
confirmation after cleanup remains a Milestone 7 decision.

### Milestone 5 — Verified customer ownership

Milestone 5 introduces permanent customer accounts with sequential PostgreSQL
IDs starting at 1001 and increasing by one. Customers will register and verify
their email through Brevo. After verification, the application will transfer
reports only from the active guest session proven by the existing browser
cookie. This includes reports whose files have been removed. The transfer
preserves results, remaining files, payment state, cleanup state and unpaid
file deadlines. New reports belong directly to the permanent customer.

Both diagnostic downloads and uploads will require an authenticated customer
with verified email. Guest tokens cannot authorize either operation or access
transferred reports. Returning customers regain access through verified email
without a password and keep their ID and history. This cannot recover a
lost or expired guest session. Milestone 5 must explicitly migrate the
guest-only ownership constraints and `preserve_report` trigger through an
additive migration that preserves single ownership and immutable snapshots.

### Other planned work

Brevo transactional email and Stripe Checkout in test mode require account
setup and owner confirmation before Milestones 4 and 7, respectively. Product
categories, script versioning, the customer dashboard and local administration
are planned. Milestone 8 will use Brevo for purchase receipts, verified
customer script delivery and administrator notifications with the purchased
script. The development inspector stays visible until Milestone 9 adds local
view management. See [PLANS.md](PLANS.md) for scope.

## Development Notes

The owner manages milestone branches through GitHub Desktop, integrating
reviewed milestones into `development/v2` and eventually `main`. The implementation
branch is `milestone/03-postgresql`. Codex may inspect Git state only.

Follow [AGENTS.md](AGENTS.md). Inspect existing work, obtain approval for
the milestone, make focused changes, run the regression suite, update this
README and report results. Stop for owner and technical architect review
before starting the next milestone.
