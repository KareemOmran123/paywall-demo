# Database Paywall Demo V2

A local Windows demo of database diagnostics with a free summary and a
simulated paywall for detailed findings and a generated SQL repair script.

## Project Overview

[The original V1 demo](README.MD) is preserved at `v1.0.0`. Milestone 6
offers two fictional SQL Server demonstrations. Neither measures a real
database's health or security. **Use fictional data only.**

1. Browse the public catalog. Select a diagnostic or sign in for report history.
2. Verify a six-digit email code in the same browser. A signed-in customer
   can proceed directly. The page retains the selected product and version.
3. Download the free SQL and run it locally if desired. Save the single result
   cell as UTF-8 JSON, or use the matching file in `samples/`. Both active
   scripts return fixed examples. The application never runs a diagnostic
   or repair against any database.
4. Upload the JSON. View the free score and issue counts. Each simulated
   purchase unlocks the findings and commented repair for just that report.
5. Choose **Change product** to browse again. Select any earlier report from
   **Report History**. Sign out when finished. Accounts, complete results,
   payment history and paid files remain indefinitely.

| Category | Product | Download and matching sample | Repair |
| --- | --- | --- | ---: |
| Performance | Index Fragmentation Analysis | `fragmentation-v2.sql` and `fragmentation-v2.json` | USD 50.00 |
| Security | Database Security Assessment | `security-v1.sql` and `security-v1.json` | USD 50.00 |

| V2 status | Scope |
| --- | --- |
| Milestones 1 and 2 completed | V1 preservation, environment setup and centralized configuration |
| Milestone 3 completed | Owner browser acceptance and technical approval recorded. Commit `6a4581e` merged in `bb8cbd3` |
| Milestone 4 merged and functionally accepted | Owner verified live Brevo delivery and reconciliation. 301 distinct automated checks passed. Comprehensive independent review is deferred until after the V2 demonstration |
| Milestone 5 merged and functionally accepted | Migration 004, all ten tables, 367 distinct automated checks and 11/11 owner browser tests confirmed. Merged in `7114413` |
| Milestone 6 accepted by the owner | Owner applied migration 005 to development, confirmed all 13 tables and completed [manual browser acceptance](#milestone-6-manual-acceptance). 449 distinct automated checks passed |
| Milestones 7–10 planned | Stripe test payments, dashboard, local administration and final testing |

The [V2 roadmap](PLANS.md) covers the full customer journey and approval
requirements. V2 will remain local.

## Technology

- The project runs on Windows with Python 3.12 (verified with 3.12.10).
- Python's standard library HTTP server serves a single HTML page with CSS
  and JavaScript. The application uses JSON configuration and python-dotenv.
- PostgreSQL 18.7 and Psycopg 3 provide persistence. The application needs
  a migrated development database. Integration tests require their own database.
- The existing unittest cases also run under pytest.
- The server and owner utility use standard-library HTTPS for Brevo.
  Authentication uses Python's secrets, hmac and hashlib modules. Milestone 6
  adds no dependencies, settings or environment variables. Node.js 22 runs
  the standalone frontend tests.

## Project Structure

This working tree includes local Milestone 6 files. The virtual environment,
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
│   ├── 003_email_infrastructure.sql
│   ├── 004_customer_auth.sql
│   └── 005_diagnostic_catalog.sql
├── catalog.py            (catalog queries, draft storage and publication)
├── authentication.py     (challenges, rate limits, verification and transfer)
├── email_config.py       (settings and single-address validation)
├── email_templates.py    (in-memory plain text and HTML)
├── email_service.py      (submission, backoff and status refresh)
├── email_store.py        (operation and attempt transactions)
├── brevo.py              (HTTPS client and event mapping)
├── email_tool.py         (local owner commands)
├── sessions.py           (guest proof, customer sessions and revocation)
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
├── .gitattributes        (stable LF checkout for versioned SQL)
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
│   ├── test_catalog.py
│   ├── test_reports.py
│   ├── test_storage.py
│   ├── test_lifecycle.py
│   ├── test_concurrency.py
│   ├── test_authentication.py
│   ├── test_transfer.py
│   ├── test_http.py
│   └── test_frontend.js  (standalone simulated DOM checks)
│
├── public/
│   └── index.html
│
├── samples/
│   ├── database_ouput.json
│   ├── scoring_test.json
│   ├── fragmentation-v2.json
│   └── security-v1.json
│
└── storage/
    ├── diagnostic_scripts/
    │   ├── diagnostic.sql         (original legacy file)
    │   ├── fragmentation-v1.sql   (historical)
    │   ├── fragmentation-v2.sql
    │   └── security-v1.sql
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
documentation and Git. Preserve the owner's existing file. The server requires
a strong `APP_SECRET_KEY` before opening storage. Use a cryptographically random
secret generated from at least 32 random bytes, encoded as printable ASCII.
Startup checks for 43–1024 non-space printable ASCII characters and at least ten
distinct characters. These format checks cannot measure randomness. Changing
the key invalidates outstanding codes. Existing authenticated sessions retain
their own expiry and revocation rules. Check Brevo settings offline using
`python email_tool.py check`. Missing or invalid sender or API credentials
block new code requests without returning private settings to the browser.

| Variable | Purpose |
|---|---|
| DATABASE_URL | Development database `paywall_demo` used by `database.get_connection()` |
| DATABASE_URL_TEST | Isolated database `paywall_demo_test` for PostgreSQL integration tests |
| STRIPE_SECRET_KEY | Reserved for Milestone 7 |
| STRIPE_WEBHOOK_SECRET | Reserved for Milestone 7 |
| BREVO_API_KEY | Standard Brevo REST key for sending and looking up events |
| SENDER_EMAIL | Verified transactional sender |
| ADMIN_EMAIL | Recipient of the explicit owner infrastructure test only |
| APP_SECRET_KEY | Server-only key for verification-code HMACs |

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

A fresh database receives `001_core.sql`, `002_integrity_constraints.sql`,
`003_email_infrastructure.sql`, `004_customer_auth.sql` and
`005_diagnostic_catalog.sql` in one transaction. The runner checks the
entire applied prefix and applies only the missing versions in order.
Migration 002 requires a diagnostic code with a non-whitespace character.
A report's payment cannot precede report creation. An attempt's completion
cannot precede attempt creation. Equal timestamps are valid.

Migration 003 adds two email tables, indexes and deferred consistency
checks. It leaves guest, report, file and payment data and migrations 001
and 002 untouched. The server and email store require all five versions,
their tables and enabled consistency triggers. If existing rows violate a new
constraint, the upgrade rolls back. Preserve the data and ledger and have
the owner and architect review the conflicting records before retrying.

**The owner has applied 001–005 to development.** Migration 004 adds
`customers`, `customer_sessions` and
`verification_challenges`, plus indexes and foreign keys. It makes
`reports.guest_session_id` nullable and adds `customer_id`, `original_guest_id`
and `transferred_at`. Existing rows retain their guest owner. Exactly one
current owner is required. The existing `immutable_report` trigger uses a
revised `preserve_report` function that permits the single recorded guest
transfer while retaining snapshot and deadline protections. No data or files
are removed.

**Migration 005** adds three catalog tables for a
total of 13 application tables including the ledger. It seeds two categories,
two products and three published versions. The existing diagnostic code and
version pair becomes a foreign key. Original reports remain associated with
fragmentation v1. Temporary column defaults backfill the original product name,
5,000 minor units and USD, then are removed for new inserts. Unknown historical
code or version pairs abort the upgrade for review. No report JSON, files,
IDs, deadlines, file states, ownership, guest provenance, payments or access
rights are rewritten. The SQL and normalized checksums of 001–004 are unchanged.

For a new installation or a reviewed upgrade, only the owner runs the
development command. Stop the local server and email commands, verify the
development setting privately and preserve a matched database and file
backup. Keep the reviewed versioned SQL files in place. Run from the project
root. A database at 004 receives one migration.
An up-to-date database receives zero. This command sends no email.

```powershell
.\.venv\Scripts\python.exe migrate.py --target development
```

Expect `Verified development database. Applied 1 migration(s).` when upgrading
from 004. The development command targets the public schema. For automated
testing, run pytest. It uses only random, disposable schemas on the verified
test connection. No manual test migration is needed.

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
requires separate owner approval. Code that knows only 004 rejects the 005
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
  "auth": {
    "code_lifetime_seconds": 600,
    "max_attempts": 5,
    "resend_cooldown_seconds": 60,
    "email_requests_per_hour": 5,
    "browser_requests_per_hour": 10,
    "app_requests_per_hour": 60,
    "inactivity_seconds": 86400,
    "absolute_seconds": 604800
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
| Diagnostics | Fragmentation thresholds and deductions are integers from 0 through 100. Critical must exceed warning. Security deductions live in the published version |
| Server | IPv4 loopback only, port 1–65535. Keep the same hostname when returning with a cookie |
| Code lifetime | 600 seconds. Use whole minutes expressed in seconds, 60–86400, to match the email template |
| Incorrect attempts and resend | 5 guesses per challenge (1–10), 60 seconds between requests to one address (1–3600) |
| Requests in one rolling hour | 5 per address (1–20), 10 per browser (1–100), 60 application-wide (1–1000) |
| Customer sessions | 86400 idle seconds (1–604800), 604800 maximum seconds (1–2592000). Idle must fit within the maximum |
| Email sender | Printable display name, 1–80 characters, nonblank |
| Email timeout and attempts | Whole seconds 1–30 per blocking socket operation. Total attempts 1–5 including the first |
| Email delays | Exactly one increasing positive integer per retry. Each must fit the configured cap of 1–300 seconds. Use an empty list for one attempt |
| Email event window | Look back 1–90 whole days on explicit refresh only |

All email and auth settings are required. Unknown keys in these sections and booleans in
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

The owner accepted Milestone 5 after 11/11 browser checks, including real
verification mail, permanent customer IDs, returning access, guest transfer,
customer isolation, simulated payments and restarts.

## Milestone 6 manual acceptance

**The owner completed browser acceptance** after applying migration 005 to
`paywall_demo` and confirming all 13 expected PostgreSQL tables. The owner
verified scoring, repair generation and simulated purchases for both Index
Fragmentation Analysis and Database Security Assessment. Unpaid files expired
while historical reports remained available. Authenticated access persisted
across server restarts.

Independent source-code review is deferred until after the V2 demonstration.
With no product selected, the diagnostic file status can show `Checking...`.
This minor display issue can be addressed during Milestone 8 dashboard work.

### Checklist for repeat testing

Use the same browser profile
and hostname for returning access. The **Send verification code**
and **Resend code** actions in the browser contact live Brevo. Use mailboxes
you control. Keep codes and cookies private. Leave earlier customer files intact.

1. Open the site signed out. Check Performance and Security, one product in
   each, with free diagnostics and simulated USD 50.00 repairs. The sign-in
   option for history should work even without a selection. No download,
   upload or private history should be available before verification.
2. Select Security. Check Database Security Assessment, version 1 and price.
   Request one code. Reload in the same tab and confirm both the pending
   form and selection return without a second send. Verify and check the
   returning customer ID and history. Check the old paid repair and expired
   preview if available. New accounts normally start at 1001 on a fresh
   database and sequence gaps are valid.
3. Download `security-v1.sql`. Inspect its demonstration notice and fixed
   JSON. Upload `samples/fragmentation-v2.json` while Security is selected.
   Expect a rejection, no new history item and no retry button.
4. Upload `samples/security-v1.json`. Expect 40/100, two critical issues
   and one warning. Try private results before payment and check HTTP 403.
   The preview must omit database and table names, detailed findings and commands.
5. Before the timer expires, unlock this report. Check permission, role
   and configuration findings. Download the repair and match the report
   ID and security v1. Every command must be commented. No money moves.
6. Choose **Change product** and select Performance. No new code should be
   needed. Confirm version 2 and download `fragmentation-v2.sql`. Upload
   `samples/database_ouput.json` (original spelling) or the tagged
   `samples/fragmentation-v2.json`. Expect 70/100. Confirm the Security
   purchase did not unlock this report. Pay separately and inspect the
   commented index rebuild and reorganize commands.
7. Choose **New Diagnostic** to clear report selection. Upload
   `samples/scoring_test.json` under Performance. Expect 50/100. Leave it
   unpaid beyond the default 60 seconds. After cleanup both file states
   should show deleted. The preview remains and purchase stays disabled.
   Check that both paid repairs still download from history.
8. Return to Security. Try invalid JSON, then a valid file. Check that
   another unpaid report expires independently and prior entries remain.
   Reopen a Performance report while Security is selected and verify the
   preview, price and repair correspond to that historical report.
9. Restart the server. Check history, previously paid findings and both
   repairs. With the page open, stop the server once more, select a file,
   restart and use **Retry Upload** without reloading. Expect one report.
   Switching products clears a pending retry and preserves saved history.
10. Sign out and confirm the ID, inspector, results, retry and history clear.
    In a private window verify a different address. Check separate history
    and a 404 for the first customer's report URL. Return using the original
    email after the cooldown. Verify the same ID and reports.

The automated tests cover price edits, deactivation, version replacement,
corrupt artifacts, ownership races and migration failure. Keep development
data and published scripts unchanged when testing those conditions.

## Application architecture

### Ownership and browser requests

The verified email workflow uses the existing single ASCII mailbox validator.
Lowercase both parts of the address. Preserve dots and plus suffixes. No
provider alias rules, whitespace, internationalized addresses, quoted local
parts or display names are supported. A unique canonical address selects one
customer. Accounts have creation and verified timestamps. The PostgreSQL
BIGINT identity starts at 1001, increments by one and is never recycled.
Concurrent first verifications use the winning row. Returning customers keep
their original ID. The server never accepts an ID as proof of identity.

**Challenge and limits.** An explicit start prepares two 24-hour cookies.
The browser marker supports rate limiting across sign-outs. The pre-authentication
cookie binds the code to this sign-in. PostgreSQL keeps their SHA-256 digests.
A short transaction takes a dedicated advisory lock, checks the trailing hour
and cooldown, invalidates any outstanding challenge for this browser and
commits the new challenge before sending. The per-email cooldown applies
across browsers. Each browser must verify its own code. Changing the form
alone sends nothing. A new request replaces the browser's previous code.
Limits include failed and interrupted sends. Refreshes and restarts preserve
the counters. Removing cookies can reset the browser marker. Email and global
limits still apply. Rejections do not disclose account existence.

Generate six ASCII digits with `secrets.randbelow`, preserving leading zeros.
Store only HMAC-SHA-256 over a domain label, challenge UUID, canonical email
and code using `APP_SECRET_KEY`. Compare with `hmac.compare_digest`. Failed
six-digit guesses commit before the error response. The final guess invalidates
the challenge. Expiry is exclusive. Verification locks the challenge and
checks time again after waiting for ownership locks. Single-use consumption,
account creation or lookup, guest transfer and a fresh session commit together.
A lost sign-in reply can be checked by reloading. If no session cookie reached
the browser, request a new code after cooldown. A consumed code cannot be reused.

**Submission races.** Each challenge reserves a fresh operation UUID. The
`email_messages` row matching that UUID, recipient and verification type is
the authoritative submission state. It can be absent if the process stopped
before EmailService recorded it. There is no open challenge transaction
during Brevo communication. Bounded safe retries reuse the operation, body
and original deadline. An accepted, deferred or delivered message is eligible.
An uncertain submission is also eligible **only with the correct code and
bound browser**. Check the inbox before intentionally resending. A missing,
recorded, temporarily failed, permanently failed or delivery-failed message
cannot authorize verification. A still-submitting message returns a retry
response without consuming a guess. The existing local status check converts
a five-minute stale claim to uncertain. No delivery event, automatic resend
or provider lookup is required. A late response cannot revive a superseded
challenge. Reloading can recover the pending form with the original cookies.

**Guest transfer.** The server records the active guest ID proven by the
existing 90-day guest cookie at code request. At verification it locks the
same guest, then that guest's reports in ID order, and rechecks expiry and
revocation. In one transaction it revokes the guest and transfers every report
to the verified customer. Original IDs, timestamps, results, unpaid deadlines,
payment attempts, entitlements, file metadata and cleanup state stay intact.
Transfer touches no files. Missing, swapped, expired or revoked proof leaves
the guest data untouched and still permits customer registration. A matching
email alone cannot recover guest reports. Future uploads belong directly to
the authenticated customer. There is no new guest registration endpoint.

**Customer sessions.** All cookies are host-only, Path=/, HttpOnly and
SameSite=Strict. Successful verification clears the pre-authentication cookie
and any revoked guest cookie. A new customer token uses 32 independent
random bytes. Only its SHA-256 digest is stored. The cookie's Max-Age is the
absolute lifetime. The server enforces the earlier idle deadline and never
extends access beyond the absolute deadline. Successful diagnostic downloads,
uploads, selections, explicit findings requests, repair downloads and first
purchases renew inactivity. Page loads, status polls, automatic results, reset
and failed actions do not. Logout revokes the presented session and clears
the cookie. The page clears private state on logout, authentication loss or
account change. No browser storage API holds credentials or codes.

Browser and database traffic stays on loopback. The server checks the Host name and port and
rejects foreign origins and cross-site fetches. Browser POSTs must supply the
matching HTTP Origin and the `X-Demo-Action` header with value `explicit`.
The page sends these requests through same-origin fetch. API responses and
downloads use no-store. No static route serves private storage.

| Request | Behavior |
| --- | --- |
| GET /api/catalog | Public active categories and offerings with prices and versions. No credentials, storage paths, scripts or customer data |
| POST /api/auth/start | Prepare browser and pre-authentication cookies for an explicit request |
| POST /api/auth/request | Submit the email in JSON and return expiry and resend timing |
| GET /api/auth/pending | Recover an outstanding form for the bound browser without sending mail |
| POST /api/auth/verify | Submit email and six digits in JSON to establish the customer session |
| POST /api/auth/logout | Revoke this session and clear its cookie |
| GET /api/status | Read customer ID, owned history and diagnostic availability without renewal |
| POST /api/diagnostic | Download the verified active version's SQL as an attachment |
| POST /api/upload | Submit the selected version's UTF-8 JSON with a positive Content-Length and application/json content type |
| GET /api/reports/{id} | Read the free preview |
| POST /api/reports/{id}/select | Select an owned report explicitly |
| POST /api/reports/{id}/pay | Make a simulated purchase with no client payment fields |
| GET or POST /api/reports/{id}/results | Read paid results automatically or explicitly, respectively |
| POST /api/reports/{id}/download | Retrieve the verified paid repair |
| POST /api/reset | Clear the page's report selection and pending file. No saved data changes |

The browser sends `X-Diagnostic-Product` and `X-Diagnostic-Version` together
on both diagnostic POSTs. For example, `security` and `1` select Security v1.
The code is a lowercase ASCII slug and the version is a canonical positive
integer. A missing half, malformed value or duplicate header returns 400.
Omitting both retains the old client route for fragmentation v2 only. It
uses the same authentication, eligibility and integrity checks. The earlier
v1 report replay exception below never creates a report. Unknown, inactive,
draft and superseded choices return 409 for new work. An unavailable or
damaged artifact returns 503. Neither case falls back to another script.

Only the public selection is kept in the URL fragment (for example
`#security-v1`). A reload restores it only if still listed. The page reads
the catalog at entry and when changing products. The server checks again
on every new operation. If pricing changes while a page is open, check
the report's own price on the unlock button before confirming. Selection
never restricts access to a different report in the customer's history.

Report IDs and upload and purchase `Idempotency-Key` values are canonical
UUID v4 identifiers. The server checks the authenticated customer and specific report on every
protected action. Missing or expired authentication returns 401. On upload,
the page includes an expected customer ID to reject stale tabs after an account
switch. This extra check can only reject a request. A missing or foreign report returns 404. Unpaid private
access returns 403. Duplicate Host, Origin and Content-Length headers on
upload or purchase requests return 400 before any state change.

### Upload and purchase retries

The page keeps the selected file and upload key in memory during a network
or temporary service failure. Use **Retry Upload** on the same page. Refreshing the page clears
the pending file. Check history first if a response was lost. Selecting a
file again creates a fresh key. New Diagnostic clears pending data even
when the server is offline. Terminal input errors clear the retry control
and prompt the user to correct the file or choose another.

The current request size limit applies before retry lookup. If the limit
falls below a previously accepted file's size, resubmission returns 413.
The existing report stays in authorized history with its original access
rules. Within the limit, the same customer, key, product, version and SHA-256
content digest identify the original upload. A headerless retry can also
recover the matching fragmentation v1 operation accepted before 005. Exact
replays survive product deactivation. The server reuses the existing report, snapshot,
file records and deadline and can resume interrupted publication. It runs
current validation and scoring only for new operations. A mismatched customer
or different content cannot claim the old report.

A purchase retry for the same owned report and key returns the original
success or controlled failure without creating or changing an attempt.
Even after a later success, a failed key still returns its original failure.
A fresh purchase key remains subject to all eligibility checks. A key used
for another report cannot authorize or disclose that report.

### Catalog and published versions

- `diagnostic_categories` holds stable codes, display names, descriptions,
  display order and availability. `diagnostic_products` links each stable
  product code to a category, description, display name, positive price
  in integer minor units, currency and availability. Simulated purchases
  support USD only. No currency conversion is performed.
- `diagnostic_script_versions` uses the product code and positive version
  number as its key. It stores an artifact name and SHA-256, an allowlisted
  evaluator, JSONB processing settings, creation, publication and last
  activation times. A null publication time means draft. Only published
  versions can be active. A partial unique index permits one active version
  per product. A trigger blocks changing published content, contract or
  publication time and deleting published rows.
- `GET /api/catalog` lists categories with eligible products in display
  order. New downloads and uploads hold shared locks on the active category,
  product and version through the read or report commit. Inactive products
  and versions remain available for interpreting previous results. No
  customer route can create, edit or publish a catalog entry.
- All diagnostic artifacts stay in `storage/diagnostic_scripts/`. The server
  derives a single filename from the code and version, checks it against
  the row, rejects links and unsafe paths, and verifies the exact bytes
  before serving or accepting new output. The repository pins LF endings
  for these versioned files. Keep the original `diagnostic.sql` and its
  historical v1 text. That script lists table names and IDs. Both current
  scripts emit matching fictional JSON. To recover a missing or corrupt
  file, have the owner restore the exact reviewed bytes from a trusted
  backup. Never update a published digest to match a changed file.

**Future management.** The internal functions in `catalog.py` operate within
the caller's verified PostgreSQL transaction. Use `create_category` and
`update_category` for ordering and availability. `create_product` creates
an inactive USD product. `update_product` controls its name, description,
price and availability. `add_draft` accepts a simple SQL filename, UTF-8
text up to 1 MiB and a supported contract. It uses exclusive creation under
the derived filename. The input name never becomes a path. An interrupted
database commit can leave an unreferenced file. Review the row and file,
retry identical bytes if the row is absent or choose a fresh version.
Never bulk-delete artifacts. `publish` verifies the artifact and freezes
the contract. `activate` verifies again and switches versions atomically.
Enable the product and category for browsing. Keep older versions.

Milestone 9 will expose operator controls. File validation and a digest
cannot establish SQL safety or evaluator compatibility. The operator must
review the script and its expected JSON. A compatible product can reuse
an existing evaluator with its own code and version. A new schema or repair
algorithm can require reviewed Python code, tests and a new migration to
extend the allowlist. No uploaded code supplies server logic.

### Output contracts and scoring

New examples carry `diagnostic_code` and integer `diagnostic_version` at the
top level. Both must exactly match the selected catalog version. A filename
never selects an evaluator. The server rejects extra keys, duplicates,
malformed JSON, invalid types and mismatched metadata before staging
either file. A
`database_name` is optional for both contracts. Names must be printable,
nonblank and at most 128 characters.

**Performance** uses `fragmentation-v1` with the published processing source
`diagnostics` in validated `config.json`. The two legacy samples omit both
identity fields. Untagged table data is accepted only by the original
fragmentation contract on v1 or v2, subject to active-version checks.

Supply a `tables` array with a printable, nonblank `table_name` and numeric
`fragmentation` from 0 to 100 per table. Optional fields are a top-level
`database_name` and signed 32-bit integer `object_id` on each table. Names
are limited to 128 characters. Extra or duplicate fields, booleans in numeric
fields and non-finite values are rejected. The fictional score starts at 100
and floors at zero. By default, 70% and above costs 20 points and proposes
rebuilding indexes. From 30% up to 70% costs 10 and proposes reorganizing
indexes. The generator assumes the SQL Server dbo schema, doubles closing
brackets in identifiers and rejects SQLCMD substitution syntax.

**Security** uses `security-v1`. Its `checks` object requires exactly four
booleans. True flags an issue. False records a healthy observation.
`public_write_access` and `excessive_owners` are critical and deduct 25
points each. `trustworthy_enabled` and `guest_access` are warnings and deduct
10 each. These integer deductions are stored on the version and may range
from 0 to 100. Scores start at 100 and floor at zero. Recommendations
illustrate revoking excessive permissions, removing a fictional role member,
disabling TRUSTWORTHY and revoking guest access. SQL uses fixed example
names. Both generators include a report ID and version in new repair
headers and comment every proposed command.

| Sample | Score | Critical | Warnings | Commented commands |
| --- | ---: | ---: | ---: | ---: |
| `database_ouput.json` | 70 | 1 | 1 | 2 |
| `scoring_test.json` | 50 | 2 | 1 | 3 |
| `fragmentation-v2.json` | 70 | 1 | 1 | 2 |
| `security-v1.json` | 40 | 2 | 1 | 3 |

### Historical reports and payment

- `schema_migrations` stores version, name, checksum and applied time.
- `guest_sessions` retains historical guest ownership and provenance.
  `customers` owns new and transferred reports. `customer_sessions` tracks
  login, activity, deadlines and revocation. `verification_challenges` records
  attempt counts, binding, operation IDs, digests and terminal states. Its
  time indexes support request limits. Persistent timestamps are UTC.
- Each report keeps an immutable JSONB snapshot with healthy observations,
  findings, validated metadata, recommendations, ordered commands, scoring
  rules and versions. Relational preview columns must match the snapshot.
  The report's product code and version identify its published evaluator.
  The name, result schema version, price and currency are frozen at creation.
  A database trigger checks new snapshots against published versions and
  product terms. Report access never recalculates historical findings.
  The database holds no extra archive of raw upload bytes.
- `report_files` keeps exactly one upload and one repair per report. It stores
  server-generated UUID keys, sizes, SHA-256 digests and per-file state.
- `payment_attempts` supports pending, succeeded, failed and cancelled states.
  The only provider is simulated. Each attempt uses the original report
  price. A composite foreign key enforces the amount and currency for the
  specific report. Completed attempts cannot be rewritten or deleted.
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

Customer actions lock the authenticated session, then any operation key, then the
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

The server uses Brevo for explicit verification requests. Report polling,
customer history, logout, cleanup and simulated purchases never send mail.
The owner utility operates independently of the web server and cleanup.
Local Windows access to the project, environment and database defines the
operator boundary. No administrator interface is included.

### Owner email acceptance

The owner confirmed live delivery and delivery reconciliation for Milestone 4.
No further infrastructure test is pending. For future investigations use the
following read-only provider lookup and local status procedure. A refresh
can update the saved event evidence without submitting a new message.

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
message, including every fresh verification challenge.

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
The verification template accepts six supplied ASCII digits and an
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
before using live verification mail.

## Automated verification

Run from the repository root in PowerShell with development dependencies
installed and the isolated test setting configured.

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m unittest discover -v
node --test tests/test_frontend.js
git diff --check
```

### Milestone 6 verification record

The Windows baseline on `7114413` passed 355 pytest cases, 16 overlapping
unittest cases and 12 standalone frontend tests (367 distinct checks).
The final Milestone 6 run passed **433 pytest cases and 16 standalone
frontend checks**, or **449 distinct checks**, with no skips. The 16
unittest cases also passed separately and are included in pytest.

Focused commands used during implementation follow. The full run includes
the later additions to these files.

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_migrations.py -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_diagnostics.py tests/test_reports.py tests/test_lifecycle.py tests/test_concurrency.py tests/test_http.py tests/test_transfer.py -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_diagnostics.py tests/test_catalog.py -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_storage.py tests/test_http.py -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_migrations.py tests/test_catalog.py tests/test_transfer.py tests/test_reports.py -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_migrations.py -k "004"
```

- PostgreSQL tests require `DATABASE_URL_TEST`. The connection guard verified
  the database as `paywall_demo_test`, the loopback endpoint and both
  identities before schema operations. Fixtures used random disposable
  schemas and temporary storage. No development migration or customer data
  was used. Upgrade tests compare the original checksums through 004, full
  report snapshots, ownership, payment and file rows and actual repair bytes.
  They cover fresh 001–005, upgrades from 001–004, repeat and concurrent
  runs, a deliberate 005 rollback, expired files and unknown legacy data.
- Tests exercise publication, deactivation during upload, a third category,
  historical pricing, same-key replays, two independent purchases, rejection
  before staging, unsafe names, integrity failures, cleanup and restart.
  SQL samples are compared to their JSON as text. Tests never execute them.
- Authentication tests retain guest proof, verification, cooldown, expiry,
  concurrency and cross-customer checks. Mail uses fictional settings,
  mocked provider exchanges and a live HTTPS block. No real email was sent.
- Node runs the actual page script in a simulated DOM with mocked HTTP.
  It checks catalog rendering, selection through sign-in and reload, retries,
  switching, old prices, account changes and private state clearing. Loopback
  HTTP tests exercise the real handlers. The owner separately completed
  [manual browser acceptance](#milestone-6-manual-acceptance).

If the Windows pytest cache or default temporary directory is inaccessible,
the following optional setup from Milestone 5 assigns a fresh test directory
in the current PowerShell session before running pytest.

```powershell
$env:PYTEST_ADDOPTS="-p no:cacheprovider --basetemp=$($env:TEMP.Replace('\','/'))/paywall_pytest_$([guid]::NewGuid().ToString('N'))"
```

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
[PLANS.md](PLANS.md) for boundaries and account gates. Production requires
HTTPS and Secure cookies. Local HTTP cookies are shared across ports on the
same host. Use a trusted local machine and browser profile. This threaded
local server relies on PostgreSQL for coordination. A Brevo request occupies
its request thread through bounded retries. Interrupted sends have no durable
body or background resend. Challenge and session metadata currently remain
in PostgreSQL. Review retention and production abuse controls before deployment.
Late payment confirmation after cleanup remains a Milestone 7 decision.

### Other planned work

Stripe Checkout in test mode requires account setup and owner confirmation
before Milestone 7. The customer dashboard and local administration are
planned. Milestone 8 will use Brevo for purchase receipts, verified
customer script delivery and administrator notifications with the purchased
script. The development inspector stays visible until Milestone 9 adds local
view management. See [PLANS.md](PLANS.md) for scope.

## Development Notes

The owner manages milestone branches through GitHub Desktop, integrating
reviewed milestones into `development/v2` and eventually `main`. The implementation
branch is `milestone/06-diagnostic-products`. Codex may inspect Git state only.

Follow [AGENTS.md](AGENTS.md). Inspect existing work, obtain approval for
the milestone, make focused changes, run the regression suite, update this
README and report results. Stop for owner and technical architect review
before starting the next milestone.
