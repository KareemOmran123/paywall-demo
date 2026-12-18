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
| Milestone 3 completed | Owner browser acceptance and technical approval recorded. Commit `6a4581e` merged in `bb8cbd3` |
| Milestone 4 pending review | Guest access continues. The owner applied migration 003 and received one Brevo test email. Delivery refresh and technical and owner approval remain pending |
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
- The local owner utility uses Python's standard library for outbound HTTPS
  to Brevo. It adds no dependency, listener or guest-facing email feature.

## Project Structure

This working tree includes local Milestone 4 files. The virtual environment,
Git metadata and generated caches are omitted.

```text
paywall-demo/
│
├── server.py
├── database.py           (connection validation)
├── migrate.py
├── migrations/
│   ├── 001_core.sql
│   ├── 002_integrity_constraints.sql
│   └── 003_email_infrastructure.sql
├── email_config.py       (settings and single-address validation)
├── email_templates.py    (in-memory plain text and HTML)
├── email_service.py      (submission, backoff and status refresh)
├── email_store.py        (operation and attempt transactions)
├── brevo.py              (HTTPS client and event mapping)
├── email_tool.py         (local owner commands)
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
│   ├── test_email.py
│   ├── test_brevo.py
│   ├── test_email_service.py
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

The server, email tool and migration runner use `database.py` to load the private
`.env` file. Enter credentials only there. Keep values out of chat, logs,
documentation and Git. Guest diagnostics need no email credentials.
The Stripe and application secret names remain reserved for future work.

| Variable | Purpose |
|---|---|
| DATABASE_URL | Development database `paywall_demo` used by `database.get_connection()` |
| DATABASE_URL_TEST | Isolated database `paywall_demo_test` for PostgreSQL integration tests |
| STRIPE_SECRET_KEY | Stripe payment credentials |
| STRIPE_WEBHOOK_SECRET | Stripe webhook verification |
| BREVO_API_KEY | Standard Brevo REST key for sending and looking up events |
| SENDER_EMAIL | Verified transactional sender |
| ADMIN_EMAIL | Only live test recipient |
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

A fresh database receives `001_core.sql`, `002_integrity_constraints.sql`
and `003_email_infrastructure.sql` in one transaction. The runner checks the
entire applied prefix and applies only the missing versions in order.
Migration 002 requires a diagnostic code with a non-whitespace character.
A report's payment cannot precede report creation. An attempt's completion
cannot precede attempt creation. Equal timestamps are valid.

Migration 003 adds two email tables, indexes and deferred consistency
checks. It leaves guest, report, file and payment data and migrations 001
and 002 untouched. The server and email store require all three versions,
their tables and enabled consistency triggers. If existing rows violate a new
constraint, the upgrade rolls back. Preserve the data and ledger and have
the owner and architect review the conflicting records before retrying.

**The owner has applied 001–003 to development.** The delivery correction
leaves migration 003 and its checksum unchanged. No migration, configuration
change or new dependency is needed to refresh the existing operation.

For a new installation or a reviewed upgrade, only the owner runs the
development command. Stop the local server and email commands, verify the
development setting privately and preserve a matched database and file
backup. Run from the project root. A database at 002 receives one migration.
An up-to-date database receives zero. This command sends no email.

```powershell
.\.venv\Scripts\python.exe migrate.py --target development
```

For the **isolated test database** only, the corresponding optional command is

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
requires separate owner approval. Code that knows only 002 rejects the 003
ledger. Keep the email history and operation IDs intact. An older backup can
omit emails already accepted externally. Reconcile with Brevo before allowing
any further submission after restoration. Never start the old destructive server on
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
  },
  "email": {
    "sender_name": "Database Paywall Demo",
    "timeout_seconds": 10,
    "max_attempts": 3,
    "retry_delays_seconds": [2, 5],
    "max_retry_delay_seconds": 60,
    "event_days": 30
  }
}
```

| Section | Behavior |
| --- | --- |
| Reports | Unpaid file duration in whole seconds, 1 to 2,147,483,647. The deadline is fixed at acceptance. Changes affect new reports only |
| Uploads | Positive whole MiB up to 1024. Keep the 5 MiB default for local use because processing uses memory |
| Diagnostics | Integer thresholds and deductions from 0 through 100. Critical must exceed warning |
| Server | IPv4 loopback only, port 1–65535. Keep the same hostname when returning with a cookie |
| Email sender | Printable display name, 1–80 characters, nonblank |
| Email timeout and attempts | Whole seconds 1–30 per blocking socket operation. Total attempts 1–5 including the first |
| Email delays | Exactly one increasing positive integer per retry. Each must fit the configured cap of 1–300 seconds. Use an empty list for one attempt |
| Email event window | Look back 1–90 whole days on explicit refresh only |

All six email settings are required. Unknown email keys and booleans in
numeric fields fail validation. Keep API credentials and addresses out of JSON.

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

Browser and database traffic stays on loopback. The server checks the Host name and port and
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

## Transactional email

Only an explicit local owner command needs external access. The web server
never submits mail, reads the email tables for guests or calls Brevo while
polling reports. Email commands do not start the web server or file cleanup.
Local Windows access to the project, environment and database defines the
operator boundary. There is no separate admin login in this milestone.

### Owner email acceptance

**Current operation — refresh only.** The owner validated configuration and
received the infrastructure email. Its submission was `accepted` with one
attempt. The mailbox showed a rewritten `brevosend.com` sender. The old
client rejected that form in simulated events. Its generic error left the
cause of the live failure unconfirmed.

Use the original operation UUID. If the original PowerShell variable is
still set, skip the first line. Do not generate another UUID or resend.

```powershell
$operation = Read-Host "Original operation UUID"
.\.venv\Scripts\python.exe email_tool.py status $operation
.\.venv\Scripts\python.exe email_tool.py refresh $operation
.\.venv\Scripts\python.exe email_tool.py status $operation
```

Look for `delivered` and one attempt in the saved result. A delivery event
confirms handoff to the receiving mail system. Mailbox receipt is a separate
check. Record status and attempt count without sharing private identifiers,
addresses or message content.

| Refresh result | Meaning and action |
| --- | --- |
| `Provider lookup failed` | The request failed. An HTTP status appears when available. Check connectivity, event-read permissions or rate limits as appropriate. |
| `Event validation failed` | The response was malformed, incomplete or could not be linked safely. The label identifies the failed check, such as recipient, message ID or operation tag. Compare with Brevo's private logs. |
| Still `accepted` | No event advanced the saved status. Allow for reporting delays and check the event window. |

A refresh never sends mail. Failed lookups and rejected reports leave
submission history intact. A local status check needs no API key. If events
lag, wait before repeating only the refresh. Brevo lists
[rate limits](https://developers.brevo.com/docs/api-limits) for event reports
of five requests per minute on the general tier. For unresolved outcomes,
inspect [Brevo's event logs](https://help.brevo.com/hc/en-us/articles/35699922048146-View-and-export-your-event-logs)
privately using the operation tag (UUID without hyphens), time and recipient.
Avoid the resend control and review discrepancies with the architect.

#### First test on a new installation only

The owner has confirmed the account email, verified sender, REST key and
local settings. The account must permit transactional email and event reads.
For a new installation, follow Brevo's [sender and API prerequisites](https://developers.brevo.com/docs/send-a-transactional-email).
Use the configured verified sender and a mailbox the owner controls.
Addresses must be single ASCII mailboxes with DNS domains. Display-name
syntax, quoted local parts, address lists and control characters are rejected.

1. After technical review and the development migration in step 4 above,
   check configuration offline. This validates presence and syntax only.

   ```powershell
   .\.venv\Scripts\python.exe email_tool.py check
   ```

2. After a successful check, generate an operation ID **once**. Save the
   printed UUID before sending. Keep this PowerShell window open.

   ```powershell
   $operation = .\.venv\Scripts\python.exe email_tool.py new-id
   $operation
   ```

3. **Live owner action.** Run the following line only when ready to send
   one harmless test to `ADMIN_EMAIL`. Type `SEND` at the interactive prompt.
   Redirected input, absent confirmation or extra arguments cannot send.

   ```powershell
   .\.venv\Scripts\python.exe email_tool.py send-test $operation --confirm
   ```

4. Check the mailbox and spam folder. Use the [refresh procedure](#owner-email-acceptance)
   with that same UUID. Preserve it even if the send was interrupted.

### Submission and recovery

`EmailService.submit` takes a server-controlled UUID v4, recipient and
rendered email. One unique `email_messages.operation_id` identifies one
logical request across restarts. A replay returns existing state. A change
of recipient, type or sender conflicts. Content is never hashed for
idempotency. The caller must use a new UUID for an intentionally distinct
message, including any future fresh verification challenge.

Each message has zero to five `email_delivery_attempts` linked by the
`message_id` foreign key. Unique attempt numbers, one active attempt per
message, a unique non-null provider ID when present, row locks and deferred
checks protect history and chronology. Each attempt records UTC start and
completion times, outcome, safe category, HTTP status when available and
any planned retry delay. Acceptance and delivery timestamps are local UTC
observations. `provider_event_at` uses the provider's separate clock.

```mermaid
flowchart TD
    A["email_messages · unique operation UUID"] --> B[recorded]
    B --> C["submitting · claim and commit"]
    C --> D["email_delivery_attempts · one row per attempt"]
    D --> E["HTTPS POST outside the transaction"]
    E --> F[accepted]
    E --> G[temporary_failure]
    G -->|safe retry in original process| C
    E --> H[permanent_failure]
    E --> I[uncertain]
    C -->|stale claim| I
    I -->|matching evidence| J[Event reconciliation]
    F -->|owner refresh| J
    J --> K[deferred]
    J --> L[delivery_failed]
    J --> M[delivered]
    J -->|request event| F
    K -->|later refresh| J
```

- The creator commits `recorded`, then commits the attempt and
  `submitting` state before each POST. It holds no database transaction
  during network I/O or sleep. One transaction closes the attempt and
  updates its parent. The [send endpoint](https://developers.brevo.com/reference/send-transac-email)
  must return HTTP 201 and a single validated bracketed message ID for
  `accepted`. A provider ID collision cannot link two operations.
- Only failures before HTTP transmission and explicit HTTP 429 rejection
  allow automatic retries. With defaults the two waits are 2 and 5 seconds.
  Use the longest of the configured delay, `Retry-After` (seconds or HTTP date)
  and Brevo's [reset header](https://developers.brevo.com/docs/limit-headers)
  interpreted in seconds. An invalid or excessive wait stops retries.
  An exhausted `temporary_failure` remains visible. Certificate validation,
  authentication, permission and recognized input rejections stop permanently.
- All retries use the same UUID in the JSON `headers.idempotencyKey`.
  Brevo documents a [30-minute batch window](https://developers.brevo.com/docs/heterogenous-versions-batch-emails).
  Single-send protection relies on local durable coordination. A duplicate
  response never authorizes a new request. PostgreSQL cannot atomically
  commit a provider action. Exactly-once delivery cannot be guaranteed.
- An ambiguous timeout, disconnect after connection, server error, redirect,
  duplicate or malformed success becomes `uncertain`. A failed final commit
  prompts a conditional update on the original claim. If possible it keeps
  the known provider ID. A process crash or sustained outage can leave
  `submitting`. Local status, replay or refresh closes a claim at least five
  minutes old as `uncertain`. This conservative cutoff never permits a resend.
  Stopping before claim leaves `recorded`. Stopping during backoff leaves
  `temporary_failure`. There is no automatic restart or stored payload.

### Delivery evidence and privacy

One refresh uses the [transactional event report](https://developers.brevo.com/reference/get-email-event-report)
by message ID, or a URL-encoded array containing the operation tag if the ID
is missing. The client checks the entire report before changing status.

- Every row must have the exact stored recipient and the same valid bracketed
  `messageId`. If a provider ID is already stored, every ID must match it
  exactly. The database prevents two operations from claiming the same ID.
- Without a stored ID, **every row** must carry the exact operation tag.
  With a stored ID, the tag may be absent or an [empty string](https://developers.brevo.com/changelog/2020/11/11).
  The client accepts a single tag in `tag` as text, a one-item list or its
  compact JSON encoding. A `tags` list must contain only that tag. Conflicting
  or extra tags invalidate the report.
- Brevo may omit `from`, report the original sender or supply a rewritten
  mailbox. The client allows one consistent rewrite under
  [brevosend.com](https://help.brevo.com/hc/en-us/articles/16045394674066-Troubleshooting-Domain-authentication)
  or [t-sender-sib.com](https://help.brevo.com/hc/en-us/articles/14925263522578-Comply-with-Gmail-Yahoo-and-Microsoft-s-requirements-for-email-senders),
  including subdomains. Sender addresses never establish a match or replace
  the stored sender.
- Duplicate JSON fields, conflicting identifiers, unrelated rows and a full
  page of 100 events invalidate the report. Recognized events require a
  timestamp with a time zone, converted to UTC. A missing event, unknown
  event type, expired window or failed lookup cannot prove non-delivery.

| Brevo event | Effect on local message |
| --- | --- |
| `requests` | Evidence of acceptance |
| `deferred`, `softBounces` | Temporary delivery issue. Leave retries to Brevo |
| `hardBounces`, `bounces`, `blocked`, `invalid`, `error` | Record delivery failure |
| `delivered` | Confirm delivery and preserve it against older or conflicting events |

Events advance in the priority order shown. Repeated events do not change
timestamps. A later refresh can confirm delivery after a reported failure.
Reconciliation keeps the original attempt outcome for auditing. See
[Brevo's report definitions](https://help.brevo.com/hc/en-us/articles/208858829-Review-your-transactional-email-reports).

Both templates render plain text and escaped HTML in memory. The client sends
only HTML, following the [single body type guidance](https://developers.brevo.com/docs/send-a-transactional-email).
The future verification template accepts six supplied ASCII digits and an
expiry of 1–1440 minutes. It creates no codes, challenges or accounts.
Automated rendering uses fictional inputs. The live utility offers only
the harmless infrastructure template.

HTTPS uses the fixed host `api.brevo.com`, verified certificates, a socket
timeout and a 1 MiB response limit. Redirects are never followed. The timeout
is per blocking socket operation, so DNS and the whole exchange may take
longer. The local history stores addresses, identifiers and outcome metadata.
Protect the database and backups. No body, verification code, credential,
attachment or raw provider error is saved in these tables. Brevo processes
message contents and may retain logs and previews. Review the account's
[retention and preview settings](https://help.brevo.com/hc/en-us/articles/4415743225746-Configure-a-custom-retention-period-for-your-transactional-logs-and-email-previews)
before future use with sensitive data.

## Automated verification

Run from the repository root in PowerShell with development dependencies
installed and the isolated test setting configured.

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m unittest discover -v
node --test tests/test_frontend.js
git diff --check
```

The Milestone 3 baseline passed 128 pytest cases (67 offline and 61
PostgreSQL) and seven frontend tests, for 135 distinct checks. The
Milestone 4 Windows run passed **294 pytest cases** with 200 offline and
94 PostgreSQL cases. All 16 overlapping unittest cases passed separately.
No integration tests were skipped. The focused command below passed 185
of the same cases.

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_email_service.py tests/test_http.py tests/test_migrations.py tests/test_email.py tests/test_brevo.py
```

| Coverage | Cases | Environment |
| --- | ---: | --- |
| Configuration and connection helper | 16 | Unittest, including two mocked connection tests |
| Input, scoring, storage and safety guards | 51 | Offline, including mocked identities and a Windows junction |
| Email settings, addresses, templates and CLI safeguards | 64 | Offline |
| Brevo transport, errors, events and request validation | 69 | Mocked HTTPS |
| Migrations, upgrade, integrity checks and rollback | 12 | Real PostgreSQL |
| Email history, retries, recovery, refresh and owner flow | 30 | Real PostgreSQL and mocked HTTPS |
| Sessions, ownership, snapshots, retries and constraints | 16 | Real PostgreSQL |
| Publication, payment failures, retention and recovery | 21 | Real PostgreSQL and disposable files |
| Lock ordering, contention and deadline races | 5 | Real PostgreSQL connections |
| Guest workflow, restart, requests, authorization and email isolation | 10 | Loopback HTTP and real PostgreSQL |

The 94 database tests use random schemas inside `paywall_demo_test`. Setup
and teardown verify identity on the same connection. Tests use disposable
storage outside the project. Controlled clocks, injected failures and actual
PostgreSQL locks cover boundary conditions without waiting for full lifetimes.
Tests cover fresh 001–003 schemas, upgrades from 001 and 002, exact 001/002
checksums, transactional failure after email DDL, preserved purchase rows
and zero work on repeat. The test fixtures remove email settings from the
test process, inject fictional values when needed and block live HTTPS.
All provider calls are mocked. The development database and real delivery
are outside the automated suite.

Separately, seven frontend tests passed using the existing Node.js 22
built-in test runner, a simulated DOM and mocked HTTP responses. Node is
only needed for this standalone check. Together with pytest this gives
**301 distinct passing automated checks**. The [browser acceptance record](#owner-acceptance-record)
covers Milestone 3. The [email acceptance record](#owner-email-acceptance)
tracks the remaining live refresh.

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
guest access. Late payment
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

Stripe Checkout in test mode requires account setup and owner confirmation
before Milestone 7. Product
categories, script versioning, the customer dashboard and local administration
are planned. Milestone 8 will use Brevo for purchase receipts, verified
customer script delivery and administrator notifications with the purchased
script. The development inspector stays visible until Milestone 9 adds local
view management. See [PLANS.md](PLANS.md) for scope.

## Development Notes

The owner manages milestone branches through GitHub Desktop, integrating
reviewed milestones into `development/v2` and eventually `main`. The implementation
branch is `milestone/04-brevo`. Codex may inspect Git state only.

Follow [AGENTS.md](AGENTS.md). Inspect existing work, obtain approval for
the milestone, make focused changes, run the regression suite, update this
README and report results. Stop for owner and technical architect review
before starting the next milestone.
