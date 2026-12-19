# Database Paywall Demo V2

A local Windows demo of database diagnostics with a free summary and
Stripe sandbox Checkout for detailed findings and a generated SQL repair script.
**Local demonstration only.** Start with the [V2 release runbook](#v2-release-runbook).

## Project Overview

[The original V1 demo](README.MD) is preserved at `v1.0.0`. V2
offers two fictional SQL Server demonstrations. Neither measures a real
database's health or security. **Use fictional data only.**

1. Browse the public catalog. Select a diagnostic or sign in for report history.
2. Verify a six-digit email code in the same browser. A signed-in customer
   can proceed directly. The page retains the selected product and version.
3. Download the free SQL and run it locally if desired. Save the single result
   cell as UTF-8 JSON, or use the matching file in `samples/`. Both active
   scripts return fixed examples. The application never runs a diagnostic
   or repair against any database.
4. Upload the JSON. View the free score and issue counts. Start a sandbox
   purchase before time runs out. Server confirmation unlocks the findings
   and commented repair for just that report.
5. Choose **Change product** to browse again. Choose a card in **Report History**
   to highlight it and scroll to the report. Sign out when finished. Accounts, complete results,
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
| Milestone 7 accepted and merged | Owner confirmed migrations through 007 and 532 distinct checks at `f99a52b` |
| Milestone 8 accepted and merged | Customer dashboard, purchase recovery and automatic customer and administrator emails |
| Milestone 9 accepted and merged | Local administration and customer presentation controls |
| Milestone 10 implementation complete | Owner and technical architect release acceptance pending |

## V2 release runbook

Use the accepted Windows installation with PostgreSQL running locally,
migrations 001–008 already applied, the project virtual environment, a
verified Brevo sender, authorized administrator mailbox, and Stripe CLI
signed into the same sandbox as the app. See [environment prerequisites](#3-configure-environment-variables)
for variable names. Keep the private environment and terminal output off
screen. Only fictional diagnostic data belongs in this demo. Brevo sends
real email, including a copy of purchased repairs to the administrator.

**No upgrade or reset is needed.** Avoid rebuilding the database, rotating
settings or editing seeded products just before presenting. Existing catalog
settings can differ from the examples below. Keep the application on
`127.0.0.1:8000`. Do not use a proxy, tunnel or shared workstation.

### Start and stop

1. Open two PowerShell windows at the repository root. In the server window
   run these offline checks. Stop on failure. They do not test delivery.

   ```powershell
   .\.venv\Scripts\python.exe -m pip check
   .\.venv\Scripts\python.exe email_tool.py check
   ```

2. In the listener window, run the [private signing check and filtered Stripe listener](#sandbox-listener-and-private-signing-check).
   Use `stripe login` privately if required. Run the complete pipelines,
   including their filters. Wait for **Sandbox configuration matches** and
   **Stripe listener ready**. Keep the window open. **The CLI signing secret
   still requires rotation.** Treat it as potentially exposed even on a match.
   Resolve with Stripe before broader use. Never display or paste the value.
3. In the server window start the app. Startup verifies the database,
   resumes unpaid cleanup, reconciles payments and processes outstanding mail.
   For an owner-only admin walkthrough set the switch to `'1'` before startup.
   Anyone with local access can administer the app while enabled.

   ```powershell
   $env:LOCAL_ADMIN_ENABLED = '0'
   .\.venv\Scripts\python.exe server.py
   ```

4. Open [the application](http://127.0.0.1:8000/) in a trusted browser profile.
   Stay on the same hostname. Select **Production-style preview** for the
   customer walkthrough. Reloading restores the development presentation.
   Both views use the same development database, Brevo and Stripe sandbox.
5. To shut down, finish pending checkouts and let both receipts submit.
   Sign out, close demo tabs, press **Ctrl+C** in the listener window and
   then **Ctrl+C** in the server window. Wait for both prompts to return.
   Run `$env:LOCAL_ADMIN_ENABLED = '0'` in the server window if enabled.
   Never force a retry after an interrupted or uncertain delivery.

### Owner release checklist

- [ ] Browse before signing in. Select **Index Fragmentation Analysis**.
  Verify your email privately. Download the free SQL and upload
  `samples/fragmentation-v2.json` for v2. There is no need to execute SQL.
  At default settings expect score 70 and locked private findings.
- [ ] Start **Purchase Repair** within the displayed window (default 60 seconds).
  Check the report and price. Use the [sandbox success card](#browser-checklist).
  Verify the webhook response and confirmed payment, then open private
  findings and download the repair. Confirm one customer receipt and one
  administrator notification with the matching zipped SQL.
- [ ] Upload `samples/security-v1.json` under **Database Security Assessment**
  v1. Expect 40 with seeded rules. Let this report expire without starting
  checkout. Its free results remain visible. The earlier purchase still works.
- [ ] Switch to development presentation for the backend visualization
  and inspector. Switch back and check that purchase restrictions remain.
  Avoid showing private details to the audience.
- [ ] Restart and verify the same mailbox from a fresh profile. Allow the
  configured resend cooldown (default 60 seconds). Confirm both history
  entries and the original paid download. A second authorized mailbox in
  a separate profile must have no access to the first customer's history.
- [ ] For local administration, follow the [operator checklist](#milestone-9-owner-acceptance)
  using a separate fictional product. Confirm version activation, pricing
  and disabled access. Restart with administration off and confirm
  `/api/admin` returns 404. Leave the accepted demonstration catalog intact.

### Troubleshooting and repeat demonstrations

| Symptom | Owner action |
| --- | --- |
| Startup or catalog failure | Check local PostgreSQL, port availability, configuration, migration history and matching script files. Stop on a checksum mismatch. Never edit the migration ledger or replace a digest. |
| No verification code or HTTP 429 | Check the recipient privately, spam folder and Brevo logs. Wait for the countdown or rate limit window. Use the original browser for the code. |
| Upload rejected | Re-select the active product and version. Use its matching UTF-8 JSON sample and check the size limit. |
| Pending or unavailable checkout | Check sandbox account, listener status, signing check and connectivity. Resume from history. A redirect alone cannot unlock results. Keep reserved files intact. |
| Missing receipt or unavailable paid file | Use [delivery recovery](#purchase-delivery-and-recovery) and the matched backup. Avoid a second purchase or manual resend. |
| Admin controls absent | Check the switch in the server window, restart and use the direct loopback URL. |

For another run use **New Diagnostic**, or sign out and use another
authorized mailbox. To archive the entire local history and start with an
empty development copy, follow the [owner reset procedure](DEMO_RESET.md).
It requires separate confirmation, verified backups and downtime. It leaves
Stripe and Brevo history intact. The normal demo needs no reset.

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
  Authentication uses Python's secrets, hmac and hashlib modules.
- The [official Stripe Python SDK](https://pypi.org/project/stripe/16.1.0/)
  is pinned at 16.1.0 with its matching API version `2026-10-28.endive`.
  Stripe CLI 1.57.0 forwards v1 snapshot events. Node.js 22 runs the frontend tests.

## Project Structure

This working tree includes local Milestone 10 files. The virtual environment,
Git metadata and generated caches are omitted.

```text
paywall-demo/
│
├── server.py
├── administration.py     (operator settings and catalog commands)
├── database.py           (connection validation)
├── migrate.py
├── migrations/
│   ├── 001_core.sql
│   ├── 002_integrity_constraints.sql
│   ├── 003_email_infrastructure.sql
│   ├── 004_customer_auth.sql
│   ├── 005_diagnostic_catalog.sql
│   ├── 006_stripe_checkout.sql
│   ├── 007_checkout_rejections.sql
│   └── 008_purchase_fulfillment.sql
├── fulfillment.py        (purchase receipts, SQL archives and delivery worker)
├── recover_checkout.py   (owner-only recording of a verified pre-007 rejection)
├── payments.py           (reservations, event ledger and reconciliation)
├── stripe_provider.py    (sandbox SDK, request terms and signature checks)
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
├── DEMO_RESET.md         (optional owner-only archive and reset)
├── AGENTS.md
├── PLANS.md
├── test_config.py
├── test_database.py
├── tests/
│   ├── conftest.py
│   ├── test_guard.py
│   ├── test_migrations.py
│   ├── fake_stripe.py
│   ├── test_stripe_provider.py
│   ├── test_payments.py
│   ├── test_email.py
│   ├── test_brevo.py
│   ├── test_email_service.py
│   ├── test_diagnostics.py
│   ├── test_catalog.py
│   ├── test_admin.py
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
│   ├── admin.html        (conditionally embedded local controls)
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
    │   ├── maintenance-review-v1.sql (operator artifact, not seeded)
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
| STRIPE_SECRET_KEY | Required sandbox API credential for server-side calls |
| STRIPE_PUBLISHABLE_KEY | Optional sandbox key, validated when present. Hosted Checkout needs no browser SDK |
| STRIPE_WEBHOOK_SECRET | Required local Stripe CLI signing secret |
| BREVO_API_KEY | Standard Brevo REST key for sending and looking up events |
| SENDER_EMAIL | Verified transactional sender |
| ADMIN_EMAIL | Required single recipient for administrator purchase notifications and owner infrastructure tests |
| APP_SECRET_KEY | Server-only key for verification-code HMACs |
| LOCAL_ADMIN_ENABLED | Optional local operator switch, disabled by default. Read once at startup |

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
`003_email_infrastructure.sql`, `004_customer_auth.sql`,
`005_diagnostic_catalog.sql`, `006_stripe_checkout.sql`,
`007_checkout_rejections.sql` and `008_purchase_fulfillment.sql` in one transaction. The runner checks the
entire applied prefix and applies only the missing versions in order.
Migration 002 requires a diagnostic code with a non-whitespace character.
A report's payment cannot precede report creation. An attempt's completion
cannot precede attempt creation. Equal timestamps are valid.

Migration 003 adds two email tables, indexes and deferred consistency
checks. It leaves guest, report, file and payment data and migrations 001
and 002 untouched. The server and email store require all eight versions,
their tables and enabled consistency triggers. If existing rows violate a new
constraint, the upgrade rolls back. Preserve the data and ledger and have
the owner and architect review the conflicting records before retrying.

**The owner has applied 001–006 to development.** Migration 004 adds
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

**Migration 006** extends `payment_attempts` and adds `payment_events`
for a total of 14 tables including the migration ledger. It preserves
the report and customer rows, frozen prices, legacy payments, file state
and checksums of 001–005. Only a Stripe attempt initiated before the deadline
can confirm late. Foreign keys, unique indexes and deferred guards protect
ownership, price, one pending Stripe attempt and one success per report.
The application requires both new reservation triggers at startup.

**Migration 007** adds a creation call counter and an optional Stripe
rejection request ID. It permits a pending attempt to fail with
`stripe_rejected` only when unbound and without payment or reconciliation
evidence. Existing attempts retain a null counter. No data is rewritten
and the table count remains 14. The 006 migration stays unchanged.

**Migration 008** creates `purchase_fulfillment` (15 tables including the ledger)
and extends the email message type check for both purchase audiences. It
leaves 001–007 intact and creates no jobs for previously successful payments.
Keep the queue, payment history and email ledger together during recovery.

For a new installation or a reviewed upgrade, only the owner runs the
development command. Stop the local server and email commands, verify the
development setting privately and preserve a matched database and file
backup. Keep the reviewed versioned SQL files in place. Run from the project
root. A database at 007 receives one migration.
An up-to-date database receives zero. This command sends no email.

```powershell
.\.venv\Scripts\python.exe migrate.py --target development
```

Expect `Verified development database. Applied 1 migration(s).` when upgrading
from 007. The development command targets the public schema. For automated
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
requires separate owner approval. Code that knows only 007 rejects the 008
ledger. Preserve Stripe references, idempotency keys and reservations. A local
rollback cannot undo provider activity. Reconcile open or paid Sessions with
the sandbox before resuming purchases or cleanup from a restored backup.
Keep the email history and operation IDs intact. An older backup can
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
| Reports | Window to start payment in whole seconds, 1 to 2,147,483,647. Fixed at upload. A pending Stripe attempt protects both files past the deadline |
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
operations, resumes authorized cleanup, starts separate file and payment
workers and serves HTTP.
An unavailable database or unsupported migration version stops startup.
Startup never applies migrations and never sweeps the storage directories.
Only published, active database entries appear in the catalog. A fresh
installation will not list the tracked `maintenance-review-v1.sql` by
filename alone. Preserve any matching operator-created metadata and files
together. Use the two seeded offerings for a reproducible walkthrough.

## Milestone 9 owner acceptance

Owner functional acceptance passed. These steps remain available for repeat checks.

**Setup on the accepted Milestone 8 installation.** Keep migrations 001–008,
existing dependencies and the private environment unchanged. No migration
or provider setup is required. Stop the previous server. Back up `config.json`,
PostgreSQL and matching private storage before changing the catalog. Startup
resumes normal cleanup, pending payments and queued Brevo deliveries.
From the repository root in a trusted PowerShell session run

```powershell
$env:LOCAL_ADMIN_ENABLED = '1'
.\.venv\Scripts\python.exe server.py
```

Open http://127.0.0.1:8000/ using the configured port. Any user or process
with local access can administer this demo while enabled. Use a trusted
Windows account and browser. Never forward, proxy or tunnel this server.
The configured host, bound address and peer must all be IPv4 loopback.
Forwarded requests are rejected for administration. Normal Host and
same-origin checks apply, including Origin and the explicit action header
for writes. Customer authentication and report ownership remain separate.
The view selector grants no privileges. The server omits the panel and
returns 404 for valid local admin requests when disabled.

**Browser checklist**

1. Switch between Customer and Administrator. In a signed-in workflow,
   compare Development / demo with Production-style preview. The latter
   hides storage details and the API inspector. The checkout timer and
   customer access checks remain. Both use the development database, Brevo
   and Stripe sandbox. This is a page-only preference. Reload resets it.
2. In Application settings, try equal warning and critical thresholds.
   Verify rejection. Save a valid change to unpaid file lifetime, upload
   size or fragmentation scoring. Confirm the running value stays unchanged
   until restart. Check that a previous report retains its original deadline,
   score and price. Restore the initial values and restart after testing.
3. Create a third category and a disabled product in it. Codes are permanent,
   start with a lowercase letter and allow up to 48 lowercase letters,
   digits or hyphens. Set a repair price in USD cents from 50 to 99,999,999.
   Confirm the product is absent from the customer catalog.
4. In Diagnostic scripts choose the new product. Try an invalid file,
   then upload a reviewed UTF-8 SQL draft up to 1 MiB. For a fictional
   example, use a separate copy of `security-v1.sql` with the new product
   code and version in its JSON. Choose `security-v1` and set its deductions.
   Keep the same identity in a copy of the sample JSON. Review the local
   source and [output contract](#output-contracts-and-scoring) before
   publishing. Validation checks text, filename, size and supported rules.
   It cannot certify SQL safety or inspect the result of running SQL.
5. Publish, activate, then enable the product. Verify the customer price
   and authenticated download. Upload the matching fictional JSON. Edit
   the product name and price, activate another reviewed version and
   disable the product. Verify version history, the original report and a
   previous paid download. A new sign-in sends real Brevo mail. No new
   purchase is required for these checks.
6. Stop with Ctrl+C and restart with the switch disabled. Verify the view
   selector is gone and `/api/admin` returns 404. Presentation remains available.

```powershell
$env:LOCAL_ADMIN_ENABLED = '0'
.\.venv\Scripts\python.exe server.py
```

**Recovery and limits.** Save one form at a time. A save reloads the panel.
The server validates the full configuration and atomically replaces
`config.json`. To roll back settings, restore the previous validated file
and restart. Catalog edits apply immediately. Re-enable a prior compatible
version or disable the product or category to withdraw it. Fragmentation
v1 is historical only because its SQL does not emit the required JSON.
Retain all version files with the database, including new local artifacts.
Review tracked settings in GitHub Desktop. New versioned operator uploads
are ignored by default. Back them up with PostgreSQL and review them separately.
There is no deletion, credential editor, separate admin login or live mode.

Run regression checks from the repository root with the existing isolated
`DATABASE_URL_TEST` configuration. The unittest cases overlap pytest.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_admin.py
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m unittest discover -v
node --test tests/test_frontend.js
```

**Milestone 9 verification.** All 557 distinct checks passed on Windows.
The 529 pytest cases include the 10 focused administration tests and all
16 unittest cases. All 28 Node checks passed. The owner confirmed functional acceptance.

## Milestone 8 owner acceptance

**Manual functional acceptance passed.** The owner verified real Brevo delivery
for both recipients, background fulfillment, attachment contents, restart
persistence, duplicate prevention and customer recovery. The follow-up removed
the redundant dropdown. Report cards are the sole selection control for all
history lengths. The steps below remain available for repeat testing.

**Owner actions only.** Stop the server and email tools. Back up the development
database and matching private storage together. Confirm the existing private
`ADMIN_EMAIL` is a mailbox authorized to receive customer addresses and SQL.
Check the Brevo sender and sandbox settings privately. No new dependency is
required. Run these commands from the repository root in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe email_tool.py check
.\.venv\Scripts\python.exe migrate.py --target development
.\.venv\Scripts\python.exe server.py
```

Expect one migration from 007. Stop on any error and follow
[migration recovery](#4-apply-the-reviewed-migrations-explicitly). The offline email
check validates syntax only. Starting the server resumes eligible queued mail
and pending Stripe reconciliation. Use the [filtered sandbox listener](#sandbox-listener-and-private-signing-check)
in a second window. Keep the listener output private.

1. Visit `http://127.0.0.1:8000/`. Choose **Sign in for report history**.
   Verify a mailbox you control. Check customer ID, verified address, empty or
   existing history and any historical simulated or Stripe purchases. Expect
   no historical receipts. Use fictional samples and two distinct controlled
   mailboxes for customer and administrator.
2. Upload both products. Compare date, version, score, price and state.
   Let an additional unpaid report expire. Confirm its preview remains
   locked and no repair download or purchase is available. Check cancelled
   and declined attempts send no mail. Resume one open Checkout from history.
3. Complete a sandbox card purchase for each product. Close the customer
   tab after payment without relying on the return page. Keep the local
   server and listener running. Check both inboxes and spam for one message
   per purchase per role. Compare customer ID, report reference, product,
   amount, currency and UTC date. Check recovery instructions and the
   administrator copy's customer email. Extract each ZIP and compare the
   SQL bytes with the corresponding dashboard download. Never run the SQL.
4. Refresh and restart. Verify no duplicates. Sign in with the same email
   in a private window using a new six-digit code. Recover both purchases,
   view findings and download repairs. Verify a second account cannot see
   or retrieve those reports. Sign out and check account details disappear.

The card-only interface was accepted and merged with Milestone 8.

## Milestone 7 owner acceptance

**Accepted and merged.** The following is historical guidance for the 007 upgrade.
Use the V2 release runbook above for the current release. Only the owner should perform these
steps. Use a trusted private Windows session, test data, a sandbox account
and a verified mailbox you control. Verification requests can send real
Brevo email. No real cards, public webhook tunnels or live Stripe mode.

### Server and migration

Stop the local server and email tools. Back up the development database and
its matching private files. Run in PowerShell from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe migrate.py --target development
```

With 001–006 already applied, expect one new migration. Stop on any
identity, checksum or migration error and use [migration recovery](#4-apply-the-reviewed-migrations-explicitly).
After migration, follow the recovery procedure below if the obsolete
request failed during acceptance. Then start the server in this window.

```powershell
.\.venv\Scripts\python.exe server.py
```

### Recover the rejected Checkout

Keep the server stopped. This procedure is only for the original pre-007
creation failure. It records a rejection locally and makes no Stripe calls.

1. In the correct Stripe sandbox's request logs, find the original
   `POST /v1/checkout/sessions` HTTP 400 for the obsolete
   `payment_method_types` field. Verify the report, creation time and
   idempotency key against the request's `client_reference_id`. Review **all**
   requests for that key, including replays. Confirm every call was rejected
   and no Checkout Session or payment exists. An empty search or timeout
   alone is insufficient. If evidence is incomplete, leave the attempt
   protected and review with the architect.
2. After the original 32-minute reservation window has elapsed and 007 is
   applied, run the following owner command from the repository root.

   ```powershell
   .\.venv\Scripts\python.exe recover_checkout.py
   ```

3. Enter the original `client_reference_id` UUID and Stripe request ID
   privately at the prompts. Type `REJECTED` only after the checks above.
   The utility relies on your provider verification. It checks the development
   database and migration history and locks the report. It refuses new-format,
   linked, paid, event-linked, already terminal or still in-window
   attempts. Expect `Recorded rejected attempt.` once. A repeat makes no
   change. Never clear identifiers, force a status or delete files by hand.
4. Restart the server and listener. The original unpaid deadline still
   applies. Overdue files become eligible for ordinary cleanup and the free
   preview stays in history. Upload a fresh matching sample and click
   **Purchase Repair** within 60 seconds. Confirm one new Checkout in Stripe
   with a fresh key, then complete the [browser checklist](#browser-checklist).

### Sandbox listener and private signing check

Open a second PowerShell window in the repository root. Use the same sandbox
for the CLI and server. If needed, use `stripe login` privately and confirm
the sandbox in the browser. See the [Stripe CLI guide](https://docs.stripe.com/cli).
If PowerShell cannot find the installed WinGet CLI, this optional command
adds its directory only for the current window.

```powershell
$env:Path = "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Stripe.StripeCli_Microsoft.Winget.Source_8wekyb3d8bbwe;$env:Path"
```

Run the complete pipeline below. It compares the CLI secret to the effective
server setting in memory. Never run the secret-printing command on its own.
Continue only after `Sandbox configuration matches`. This checks format and
signing configuration. The browser test verifies actual account access.

```powershell
stripe version
stripe listen --print-secret 2>$null | .\.venv\Scripts\python.exe -c "import sys, os, hmac, stripe_provider; from server import CONFIG; s=sys.stdin.buffer.read().strip(); ok=bool(s) and stripe_provider.configured(CONFIG['server']) is not None and hmac.compare_digest(s,os.environ['STRIPE_WEBHOOK_SECRET'].encode()); print('Sandbox configuration matches' if ok else 'STOP - check CLI and private settings'); sys.exit(0 if ok else 1)"
```

The CLI normally prints the signing secret on startup. Keep the following
output filter attached. It shows readiness and HTTP status codes only.
Keep the listener running until all browser checks finish. Stop with Ctrl+C.

```powershell
stripe listen --events checkout.session.completed,checkout.session.expired,checkout.session.async_payment_succeeded,checkout.session.async_payment_failed,payment_intent.payment_failed --forward-to http://127.0.0.1:8000/api/stripe/webhook 2>&1 | ForEach-Object {
    if ("$_" -match 'Ready!') { Write-Output 'Stripe listener ready' }
    elseif ("$_" -match '\[(\d{3})\]') { Write-Output "Webhook HTTP $($Matches[1])" }
    elseif ("$_" -match 'error|failed to') { Write-Output 'Check CLI connection and local server privately' }
}
```

**Unresolved credential risk.** The owner rotated the previously exposed API,
email, database and application secrets. The local CLI signing secret could
not be rotated independently. Treat it as potentially exposed. Matching it
does not resolve the incident. Keep the listener and app strictly local,
protect all output, and resolve rotation with Stripe before broader use.
The server independently retrieves Stripe state before granting access or
releasing files. Invalid sandbox configuration disables payments. No
simulation fallback exists. Leave SDK logging off.

### Browser checklist

Open [the local demo](http://127.0.0.1:8000) using this exact host throughout.
Use only [Stripe's test cards](https://docs.stripe.com/testing) in hosted
sandbox Checkout. Enter any future expiry, any three-digit CVC and fictional
billing details as required. Each purchase is for one report.

1. Select a product, verify your email, download its free script and upload
   the matching sample. Check the free score, denied private results and
   hidden repair download. Note the displayed price and report ID.
2. Click **Purchase Repair** before the countdown ends. Try a double-click.
   Check one hosted card Checkout and the saved USD amount, normally USD 50.00.
   Leave it open past the original 60 seconds. In a second tab, find the
   locked, protected report in history. **Resume Checkout** should return
   to the same Session.
3. Use **4242 4242 4242 4242** for success. Check the return to the original
   report and a successful webhook HTTP response. Pending may be brief.
   Only after confirmation, open **View Private Results**, download the
   commented SQL and check the report and version. A different unpaid report
   must stay locked. Confirm one successful payment for this report in the
   sandbox Dashboard, even after refreshing.
4. Upload a second sample. Use **4000 0000 0000 0002** for a generic decline.
   Verify the report stays locked. Retry with the success card in the same
   Checkout and verify the purchase.
5. Start a new Checkout and use Stripe's back link. Expect cancellation
   once Stripe confirms expiry. Retry only if the original window is open.
   After the deadline, the unpaid preview stays visible and files are removed.
   Also let an untouched report expire without starting Checkout.
6. Restart the server with another Checkout pending. Resume it from history.
   Check prior Stripe purchases and, where available, an earlier **Legacy
   simulation**. Reopen findings and download each paid repair. Verify that
   signing in as a different customer gives separate history.

If a webhook fails, check the listener, sandbox, configured port and private
signing check. The recovery worker can confirm payment independently, so an
unlocked report alone does not prove the listener works. Avoid a second
purchase while the original outcome is uncertain. Record results without
credentials, Checkout links, codes or private provider identifiers.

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
Milestone 8 corrects the initial file status when no product is selected.

### Milestone 6 regression checklist

This records the earlier simulated flow. For current purchase steps follow
[Milestone 7 owner acceptance](#milestone-7-owner-acceptance).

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
uploads, selections, explicit findings requests, repair downloads and new
Checkout reservations renew inactivity. A reservation commits before provider
I/O. Page loads, status polls, automatic results, reset, cancellation, webhooks
and reconciliation never renew access. Logout revokes the presented session and clears
the cookie. The page clears private state on logout, authentication loss or
account change. No browser storage API holds credentials or codes.

The application and database listen on loopback. Hosted Checkout opens at Stripe.
The server checks the Host name and port and rejects cross-site API requests.
Browser POSTs must supply the
matching HTTP Origin and the `X-Demo-Action` header with value `explicit`.
The page sends these requests through same-origin fetch. API responses and
downloads use no-store. No static route serves private storage.

| Request | Behavior |
| --- | --- |
| GET /api/catalog | Public active categories and offerings with prices and versions. No credentials, storage paths, scripts or customer data |
| GET /api/admin | Enabled local operator only. Catalog, version history and six saved and running numeric settings |
| POST /api/admin | Enabled local operator only. Save settings, create or update categories and products, add drafts, publish or activate versions |
| POST /api/auth/start | Prepare browser and pre-authentication cookies for an explicit request |
| POST /api/auth/request | Submit the email in JSON and return expiry and resend timing |
| GET /api/auth/pending | Recover an outstanding form for the bound browser without sending mail |
| POST /api/auth/verify | Submit email and six digits in JSON to establish the customer session |
| POST /api/auth/logout | Revoke this session and clear its cookie |
| GET /api/account | Read the authenticated customer ID and verified email without session renewal or inspector output |
| GET /api/status | Read customer ID, owned history and diagnostic availability without renewal |
| POST /api/diagnostic | Download the verified active version's SQL as an attachment |
| POST /api/upload | Submit the selected version's UTF-8 JSON with a positive Content-Length and application/json content type |
| GET /api/reports/{id} | Read the free preview |
| POST /api/reports/{id}/select | Select an owned report explicitly |
| POST /api/reports/{id}/checkout | Begin or resume one Stripe Checkout. Requires an Idempotency-Key and empty body |
| POST /api/reports/{id}/cancel | Request expiry for the owned report and original attempt key |
| GET /checkout-return | Serve only the static page on return from Stripe. No customer action or access grant |
| POST /api/stripe/webhook | Signed v1 snapshot events. No browser authentication, Origin or action header required |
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

The catalog selection uses the URL fragment (for example `#security-v1`).
A reload restores it only if still listed. Checkout uses a separate temporary
fragment for the outcome, report UUID and, on cancellation, original request
key. The page clears that fragment and reads authenticated history. The page reads
the catalog at entry and when changing products. The server checks again
on every new operation. If pricing changes while a page is open, check
the report's own price on the purchase button before confirming. Selection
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

Checkout retries for an open reservation reuse its Stripe Session, even across
tabs with different request keys. Failed and terminal request keys cannot
start another payment. A fresh key must pass all eligibility checks. A key
used for another report cannot authorize or disclose that report.

### Catalog and published versions

- `diagnostic_categories` holds stable codes, display names, descriptions,
  display order and availability. `diagnostic_products` links each stable
  product code to a category, description, display name, positive price
  in integer minor units, currency and availability. Stripe purchases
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

**Local management.** The internal functions in `catalog.py` operate within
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

Milestone 9 exposes operator controls. File validation and a digest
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
- `payment_attempts` supports pending, succeeded, failed, cancelled and expired
  states. New attempts use Stripe. Each attempt uses the original report
  price. A composite foreign key enforces the amount and currency for the
  specific report. Completed attempts cannot be rewritten or deleted.
  A partial unique index permits one success per report. Deferred checks
  require the success timestamp and report payment to agree at commit.

### File lifetime, payment and failure recovery

Keep all reports, results, ownership, file metadata and payment history
indefinitely. A purchase keeps both physical files indefinitely. An unpaid
report retains its preview after file expiry. The server continues to enforce
the paywall after expiry. Resume a pending Checkout from history. With no
reservation, an expired window, cleanup claim or unavailable files prevent
a new purchase. Submit new diagnostic output for a new report. The server never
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
report without a reservation, then rechecks payment, reservation and each
file under lock before deletion. Missing files
after authorization count as removed. The worker checks for due work every
second in bounded batches. File errors are recorded separately with retry
delays from 2 to 60 seconds. A locked Windows file may remain until retry.
Release the lock or correct access permissions and let reconciliation resume.

Periodic integrity checks and downloads flag missing or damaged paid files.
Restore only a verified matching file from a trusted backup. Paid results
remain accessible from PostgreSQL. The inspector shows lifecycle states,
never private paths, storage keys or credential fragments.

### Stripe Checkout and payment lifecycle

[Hosted Checkout](https://docs.stripe.com/api/checkout/sessions/create)
uses one card payment with quantity one and inline price data. The
`allowed_payment_method_types` filter includes only `card`. Cards must be
eligible and enabled in the sandbox. The browser
sends no purchase fields. The server uses the report's immutable product name,
price and currency, the customer's verified email, and internal correlation
IDs. The USD card range is [50 to 99,999,999 minor units](https://docs.stripe.com/currencies).
Adaptive pricing is off. There is no cart, subscription, coupon, browser
payment SDK or manual Dashboard price setup. The return origin comes from
the validated loopback host and port in `config.json`. Restart after changing
settings. Keep the original origin available until all Checkouts finish.

| State | Customer access and file policy |
| --- | --- |
| Unpaid | Preview only. Start before `reports.unpaid_expiry_seconds` elapses, normally 60 seconds. Both original files must pass integrity checks |
| Failed eligibility | No Checkout. An expired deadline or irreversible cleanup claim blocks a new purchase. A repaired file can qualify before the original deadline with a fresh key |
| Creating or open | One committed pending attempt protects both files. The Session expiry is fixed at reservation time plus 32 minutes to allow for Stripe's 30-minute minimum. Resume the same open Session from history |
| Processing, cancelling or uncertain | Private access stays locked. Keep both files through timeouts, closure of the browser and restarts. A completed but unpaid Session remains pending |
| Cancelled or expired | Release the reservation only after retrieving an expired, unpaid Session. Normal cleanup uses the unchanged original deadline |
| Succeeded | Record the confirmation time on the payment and report in one transaction. Keep both files permanently. Report any missing or invalid file without reversing the purchase |

**Reservation and recovery.** A client UUID identifies the request. A separate
server UUID provides the [Stripe idempotency key](https://docs.stripe.com/api/idempotent_requests).
The server locks the owned report and checks publication, time, file integrity,
payment and cleanup. It commits the pending attempt and fixed expiry before
network I/O. No database transaction spans a Stripe request. After creation
the server binds the provider ID and independently
[retrieves the Session](https://docs.stripe.com/api/checkout/sessions/retrieve).
A declined card can be retried in the same open Checkout. A cancellation
return requests [expiry](https://docs.stripe.com/api/checkout/sessions/expire)
for the matching attempt through a same-origin authenticated POST. A fresh
retrieval resolves the race between cancellation and payment.

The SDK uses 3-second connect and 5-second read timeouts. Total request time can exceed either
timeout. The SDK performs no hidden retries.
A dedicated worker checks up to four due attempts per pass, waiting five
seconds between passes. New reservations are due after 20 seconds if
interrupted. Open Sessions are normally checked every minute. Processing
or cancellation is checked after 10 seconds. Provider failures back off
from 10 seconds to five minutes. Browser polls query PostgreSQL only.

For new attempts the server commits a call count before each create request.
A first-call Stripe invalid-request 400, authentication 401 or permission 403
ends an unbound attempt unless Stripe indicates retry or a key conflict.
After a possible earlier submission, only a provider-confirmed replay of a
definitive rejection can close it automatically. Timeouts, conflicts,
rate limits, server errors and ambiguous responses preserve protection.
An ordinary validation failure after a timeout cannot disprove a prior
success. Terminal rejection stops retries. A new purchase requires a new
key and the original eligibility checks. See [Stripe's retry guidance](https://docs.stripe.com/error-low-level).
Server warnings include the operation, HTTP status, SDK exception class,
recognized parameter and validated request ID where available. Messages,
payloads, keys, signatures and customer data are excluded.

An interrupted post-007 creation replays the same parameters and key while more
than 30 minutes of the frozen Session lifetime remain. Pre-007 unbound
attempts always use lookup only to avoid changing a request under its
original key. Later recovery
looks for one matching Session in the original creation window, on a single
page of up to 100 Sessions. It never issues a fresh creation for an old
uncertain attempt. An ambiguous or missing match, inaccessible account,
unresolved processing state or repeated provider error can protect files
indefinitely. Review these cases privately in the sandbox with the architect.
Leave the reservation, identifiers and files intact. Do not force payment
or cleanup by editing database rows.

**Events and confirmation.** The exact `POST /api/stripe/webhook` route
checks local Host, a single signature header and the original JSON bytes
(up to 256 KiB) with the [official webhook verifier](https://docs.stripe.com/webhooks)
and its 300-second tolerance. Keep the Windows clock synchronized.
The listener forwards the five [snapshot event types](https://docs.stripe.com/api/events/types)
listed in the command above. Malformed, invalidly signed or live events
are rejected. Unrelated valid events and processed duplicates receive a
successful acknowledgement. Temporary failures return HTTP 503 for retry.

The ledger stores the event ID, type, provider, object ID, linked attempt
where known, receipt and processing times, status and limited reason.
It stores no raw event, signature or card details. A failed PaymentIntent
can point to a candidate attempt, but the retrieved Session must confirm
the association. The server follows [Stripe's fulfillment pattern](https://docs.stripe.com/checkout/fulfillment).
It checks the stored Session ID, mode, test flag, attempt, report, customer,
amount, currency, reference, expiry and PaymentIntent. Only a complete and
paid Session with a matching payment identity can authorize access. The
report lock and one-success index serialize concurrent confirmations.
Interrupted event processing can finish on redelivery or reconciliation.
Stale events cannot undo success. Return fragments never authorize access,
payment or cleanup.

**Earlier purchases.** Existing simulated payments appear as **Legacy
simulation**. They keep the original findings, repair access, provider,
timestamps and payment history. No Stripe identifiers are fabricated.
The previous `/pay` action returns 404. The API inspector omits the hosted
Checkout URL and provider credentials. Treat the actual hosted link as private.

## Transactional email

The server uses Brevo for explicit verification requests and confirmed Stripe
purchases. Polling, viewing history, logout and cleanup never enqueue email.
The owner utility operates independently of the web server and cleanup.
Local Windows access to the project, environment and database defines the
operator boundary. Email operations remain outside the administration panel.

### Purchase delivery and recovery

The same transaction that records a verified Stripe success inserts one
`purchase_fulfillment` row per audience, keyed by payment and audience,
with a unique operation UUID. Both webhook handling and background
reconciliation use this transition. Browser activity is unnecessary. An
earlier pending Checkout newly confirmed after upgrade can generate mail.

A server thread locks one due obligation at a time, skipping locked rows.
It checks the successful Stripe payment against its paid report and verified
owner. The receipt uses frozen terms and the local confirmation time in UTC.
The worker reads and validates the retained repair using its stored size and
digest. It never regenerates SQL from current catalog settings. Each recipient
gets one ZIP containing the original report-specific SQL file because
[Brevo's attachment list](https://developers.brevo.com/reference/send-transac-email)
includes ZIP and omits SQL. Only the customer message includes recovery steps.

The worker commits the email ledger and attempt claim before calling Brevo.
The existing email retry limits below apply independently to each operation.
Restart resumes unclaimed jobs and due safe retries. Configuration or repair
problems set `blocked_by` and defer local checks by one minute without sending.
Correct private settings and restart, or recover the exact file from a trusted
backup. A retry cannot switch recipient or sender once the message exists.
Email failures never revoke purchased access.

Inspect privately in pgAdmin using this read-only query.

```sql
SELECT q.payment_id, q.audience, q.operation_id, q.blocked_by,
       m.status, m.attempt_count, a.retry_delay_seconds
FROM purchase_fulfillment q
LEFT JOIN email_messages m USING (operation_id)
LEFT JOIN email_delivery_attempts a
  ON a.message_id = m.id AND a.attempt_number = m.attempt_count
ORDER BY q.payment_id DESC, q.audience;
```

A null status means no submission yet. A temporary failure without a retry
delay has stopped. After five minutes a stale submission becomes uncertain.
Use the existing status and refresh commands below with the operation UUID
to investigate ambiguous outcomes. Never reset jobs or automatically resend.
Provider acceptance does not guarantee inbox delivery. Delivery evidence
requires explicit refresh. There is no automatic resend for bounces or
permanent failures. Customers retain verified website recovery.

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
  `temporary_failure`. Verification and infrastructure mail have no automatic restart or stored payload.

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

Templates render plain text and escaped HTML in memory. The client sends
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

### Milestone 10 verification record

**558 distinct checks passed** on Windows. All 530 pytest cases passed
in 399.56 seconds, including the 16 cases also passing under unittest.
All 28 Node checks passed. There were no skips or failures. Dependency
consistency and whitespace checks passed. No release-blocking application
defect was identified. The release changes leave runtime code untouched.

The added regression can be repeated with

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_fulfillment.py::test_catalog_change_between_upload_and_checkout
```

It verifies passwordless access, catalog withdrawal and repricing after
upload, original checkout terms, a repeated signed webhook across restart,
returning customer access and one matching repair archive per recipient.
Existing tests cover isolated customers, guest transfer, payment denial,
file expiry and retention, provider failures, admin restrictions, publishing
and both presentation modes. Tests used disposable storage, isolated schemas
on the verified test database, mock providers and a simulated frontend DOM.

The tracked-file inspection found no matching credential values or generated
customer files. The environment template has blank values. Ignore rules now
cover new versioned operator uploads and common database backups. Keep all
backups private regardless of filename. This check covers the current tree,
not historical exposure. The three seeded script digests matched migration 005.

The optional reset was reviewed statically against the migration tables
and was never run. No development changes, provider transactions or live
mail were used for verification. The owner and technical architect still
need to accept the [local walkthrough](#owner-release-checklist).

### Milestone 8 verification record

All **545 distinct checks passed** on Windows, up from 532. The full
commands above returned 519 pytest passes, 16 overlapping unittest passes
and 26 Node passes. No failures or skips. Dependency consistency passed.
The frontend suite runs the real page script in a simulated DOM. PostgreSQL
tests use verified isolated schemas, disposable files and mocked transports.
Coverage includes upgrade from 007 with historical Stripe and simulated
purchases, concurrent claims, duplicate events, conservative recovery,
attachment bytes for both products, and fresh-browser verification after
restart. A seven-report regression checks card selection, highlighting,
scrolling and historical purchase access without a dropdown.

Focused commands included the following.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_reports.py -xq --tb=short
.\.venv\Scripts\python.exe -m pytest tests/test_fulfillment.py tests/test_migrations.py -q --tb=short
.\.venv\Scripts\python.exe -m pytest tests/test_migrations.py::test_008_keeps_historical_stripe_access_without_mail -q --tb=short
.\.venv\Scripts\python.exe -m pip check
```

### Milestone 7 verification record

After the compatibility fix, **510 pytest and 22 Node cases passed**
for **532 distinct checks**, including the 16 overlapping unittest cases.
No failures or skips. Tests exercised the actual serialized card filter,
the pinned SDK field contract, migration from 006, sanitized diagnostics,
cached rejection, ambiguous creation, key replacement, duplicate prevention
and guarded recovery. All provider interactions were mocked. The owner
confirmed sandbox authentication and connectivity separately. The owner subsequently confirmed Milestone 7 acceptance.

The clean baseline at `c3b5841` passed 433 pytest cases and 16 Node cases
(449 distinct). The original Milestone 7 Windows run passed **504 pytest and 22 Node
cases**, giving **526 distinct checks**, 77 more than the baseline. All
16 unittest cases passed separately and are already included in pytest.
There were no failures or skips. The commands above are the full regression
commands. Dependency consistency also passed with
`.\.venv\Scripts\python.exe -m pip check`.

Focused runs included the following commands.

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_migrations.py tests/test_lifecycle.py::test_live_database_clock -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_reports.py tests/test_concurrency.py tests/test_lifecycle.py tests/test_catalog.py tests/test_http.py tests/test_transfer.py -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_stripe_provider.py -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_payments.py -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_payments.py -k http -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_payments.py -k "out_of_range or worker or unlinked or unknown_expired or loss_during or lost_create or duplicate or http_retry" -x
.\.venv\Scripts\python.exe -m pytest -v tests/test_payments.py -k "without_redelivery or expire_reply_lost" -x
```

- PostgreSQL checks used only `DATABASE_URL_TEST` and verified
  `paywall_demo_test`, both database identities and loopback before schema
  operations. Tests used random disposable schemas and temporary report
  storage. They covered fresh installation, upgrade, rollback, migration
  replay, ownership, immutable snapshots, legacy payments and cleanup races.
- The real SDK encoded requests against a mock transport and verified
  synthetic signatures over original bytes. Integration tests replaced
  provider calls and blocked outbound HTTPS. Cases include ambiguous
  commits, lost replies, restart without redelivery, simultaneous requests,
  mismatches, declines, cancellation, expiry and missing paid files.
- Node executed the page script in a simulated DOM. Loopback HTTP tests used
  real handlers. The offline settings check confirmed format only. CLI
  version and listener flags were checked locally. Actual CLI signing
  agreement, provider connectivity, hosted browser behavior and Dashboard
  outcomes await owner testing. No development migration, real email or
  Stripe transaction was performed during verification.

### Milestone 7 change inventory

| Area | Files |
| --- | --- |
| New application files | `migrations/006_stripe_checkout.sql`, `migrations/007_checkout_rejections.sql`, `payments.py`, `stripe_provider.py`, `recover_checkout.py` |
| Updated application files | `migrate.py`, `lifecycle.py`, `reports.py`, `server.py`, `public/index.html`, `requirements.txt`, `.env.example` |
| New in `tests/` | `fake_stripe.py`, `test_payments.py`, `test_stripe_provider.py` |
| Updated in `tests/` | `conftest.py`, `test_catalog.py`, `test_concurrency.py`, `test_frontend.js`, `test_http.py`, `test_lifecycle.py`, `test_migrations.py`, `test_reports.py`, `test_transfer.py` |
| Documentation | `PLANS.md`, `README_V2.md` |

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
local server relies on PostgreSQL for coordination. A verification request occupies
its request thread through bounded retries. Purchase mail runs independently
while the server is running. Interrupted in-flight sends require review. Challenge and session metadata currently remain
in PostgreSQL. Review retention and production abuse controls before deployment.

### Other planned work

Refund and dispute access changes require separate owner policy and
authorization. Release acceptance remains pending. Independent source review
is deferred until after the demo.
See [PLANS.md](PLANS.md) for scope.

## Development Notes

The owner manages milestone branches through GitHub Desktop, integrating
reviewed milestones into `development/v2` and eventually `main`. The implementation
branch is `milestone/10-final-integration`. Codex may inspect Git state only.

Follow [AGENTS.md](AGENTS.md). Inspect existing work, obtain approval for
the milestone, make focused changes, run the regression suite, update this
README and report results. Stop for owner and technical architect review
before starting the next milestone.
