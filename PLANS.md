# Database Paywall Demo V2 roadmap

V2 is a customer-facing workflow running on the owner's Windows computer.
It ends with a local release. The [engineering rules](AGENTS.md) apply to
every milestone. See [README_V2.md](README_V2.md) for what runs today.

| Phase | Status | Evidence or next decision |
| --- | --- | --- |
| Preparation | Baseline confirmed | Repository assessment, instructions, roadmap and pytest setup |
| 1. V1 preservation and V2 preparation | **Completed** | V1 tag `v1.0.0`, work in `4047bb1`, merged in `a16cc0d` |
| 2. Centralized application configuration | **Completed** | Work in `e7054d0`, merged in `c7c510a` |
| 3. PostgreSQL database architecture and integration | **Completed** | Work in `6a4581e`, merged in `bb8cbd3` |
| 4. Brevo email infrastructure | **Merged and functionally accepted** | Work in `9091642`, merged in `c918834`. Owner confirmed live delivery and reconciliation. 301 automated checks passed |
| 5. Customer registration, email verification and authentication | **Merged and functionally accepted** | Work in `1f883eb`, merged in `7114413`. 367 distinct automated checks and 11/11 owner browser tests passed |
| 6. Product management, diagnostic categories and script versioning | **Accepted by the owner** | Owner applied migration 005 to development, confirmed all 13 tables and completed browser acceptance. 449 distinct automated checks passed |
| 7. Stripe payment integration and payment lifecycle | **Accepted and merged** | Owner confirmed migrations through 007 and 532 distinct checks. Merged at `f99a52b` |
| 8. Customer dashboard, report history and fulfillment | **Accepted and merged** | 545 distinct checks passed. Merged at `11e577b` |
| 9. Local administration and view management | **Accepted and merged** | 557 distinct checks passed. Merged at `5297be6` |
| 10. Final integration, end-to-end testing and V2 completion | **Implementation complete** | Owner and technical architect release acceptance pending |

Preparation does not change milestone numbering. Stop after each scope for
owner and technical architect review. A completed dependency never grants
permission to start more work.

## Approved customer journey for the completed V2 application

The local demo keeps guest access to diagnostics through Milestone 4.
Milestone 5 introduces the verified access requirement in this journey.

1. Visit the site, browse categories and products, and select a diagnostic.
2. Register by email. Receive a six-digit code through Brevo and verify the
   address. After verification, transfer existing guest reports only when the
   browser presents the valid cookie for that guest session. Returning
   customers regain access by verifying their email without a conventional
   password. They keep the same account, ID and history.
3. Only a verified customer can download the selected diagnostic or upload
   results. Run the script locally and upload its diagnostic JSON.
4. The application processes the upload and displays the diagnostic preview.
   Purchase the repair script for that report through Stripe Checkout in test mode.
5. After server-side payment confirmation, access the purchased findings and
   files. Receive a receipt and the purchased repair script by email. Return
   to the account to review reports, payments and downloads.

## Decisions that span milestones

- **Guest ownership in Milestones 3 and 4.** A visitor can run the local demo
  without registering or verifying an email address. A temporary guest session
  owns multiple independent reports. The session and reports survive application
  restarts. Guest sessions never create permanent accounts or receive customer IDs.
- **Permanent identity from Milestone 5.** Each customer has a PostgreSQL record. Use
  `BIGINT GENERATED ALWAYS AS IDENTITY (START WITH 1001 INCREMENT BY 1) PRIMARY KEY`.
  IDs start at 1001 and advance by one. Normal sequence gaps after failed
  transactions are acceptable. Never randomize, renumber or use IDs as credentials.
- **Ownership transfer in Milestone 5.** Transfer reports only from a guest
  session the verified customer can prove they control. Associate new reports
  directly with that customer. Each report has one owner at a time.
  Check ownership and purchase rights for every report independently.
- **Local scope.** Default to loopback. Use Windows, Python 3.12, PostgreSQL
  18.7, Psycopg 3 and pytest. Keep diagnostic execution on the customer's
  computer. PostgreSQL stores application data independently of the database
  being diagnosed.

Every implementation milestone includes relevant unit, integration, regression,
negative, boundary, edge-case and security tests. Run the full suite and document
results and setup in README_V2.md. Use separate disposable file fixtures and an
isolated real PostgreSQL test database for persistence tests. External accounts
are required only as identified below, including reuse in subsequent milestones.

## Report retention and file cleanup

Milestone 3 introduces the following rules for guest reports. They continue
to apply when Milestone 5 transfers ownership to a verified customer.

| Data | Paid reports | Unpaid reports |
| --- | --- | --- |
| Complete database report record, metadata and ownership information | Retain indefinitely | Retain indefinitely |
| Complete diagnostic results | Retain indefinitely | Retain indefinitely |
| Payment history | Retain indefinitely | Retain any history indefinitely |
| Original uploaded JSON file and generated repair SQL file | Retain indefinitely | Delete only these two physical files after the unpaid file deadline |

The `reports.unpaid_expiry_seconds` setting in `config.json` controls only
the unpaid file deadline (default 60 seconds). From Milestone 7 this is the
deadline to start Checkout. A pending Stripe attempt protects both files
until the provider confirms a terminal outcome. Confirm payment and reservation
state before cleanup or retry. Track each file's cleanup state so a missing file or partial
failure never hides the report, deletes its results or affects another report.

Keep the report visible in customer history after file deletion. Read the
diagnostic results from PostgreSQL and apply the existing ownership and
payment rules. The owner of an unpaid report can still see its free preview.
Retention alone never unlocks paid-only findings or downloads.

## Guest session policy

Starting in Milestone 3, a guest session expires after **90 days of inactivity**.
The browser cookie has a matching 90-day lifetime. Only meaningful,
user-initiated actions in a valid session, such as submitting a diagnostic
upload, refresh the server's inactivity deadline and renew the cookie for
another 90 days. Expired sessions cannot be refreshed.

Automatic `/api/status` polling, static asset requests, automatic page
refreshes, health checks and background requests never extend either deadline.

The existing valid browser cookie is the only proof of guest ownership.
V2 provides no independent guest-token recovery. If the token is lost or
expires before registration, later email verification cannot restore access
to those guest reports.

Expiration revokes guest access. Neither expiration nor token loss deletes
reports, paid records, diagnostic results or associated files. The separate
unpaid file deadline remains in force regardless of guest activity,
inactivity or token loss.

## Preparation — Repository assessment and engineering harness setup

- **Business objective.** Give the owner and reviewer a reliable baseline before
  authorizing persistence work.
- **Technical objective.** Inspect history, code, files, current settings,
  lifecycle and test coverage without changing application behavior.
- **Dependencies.** Use the existing Milestone 3 working tree and local Python environment.
- **Deliverables.** Provide AGENTS.md, this roadmap, an updated V2 README,
  separate development requirements, minimal pytest configuration and a completion report.
- **Tests.** Run the original configuration command and discover both unittest
  modules. Compare with pytest discovery and results.
- **Security.** Preserve private settings and local changes. Avoid startup cleanup,
  database writes and provider calls.
- **Completion criteria.** Both runners pass the same 15 tests. The review
  identifies deletion risks, coverage gaps, service prerequisites and pending work.
- **Deferred.** Leave feature work, schema changes and PostgreSQL test infrastructure
  to the implementation milestones.

## Milestone 1 — V1 preservation and V2 preparation · Completed

- **Business objective.** Keep a working demo available while developing V2.
- **Technical objective.** Preserve the V1 baseline and separate local development
  files from tracked source.
- **Dependencies.** This milestone builds on the V1 demo tagged `v1.0.0`.
- **Deliverables.** The milestone added the initial README_V2.md, requirements
  file, environment template and ignore rules for private data, generated
  files and local tooling.
- **Tests.** Preserve the V1 manual flow for sample upload, preview, denied access,
  simulated purchase, retrieval and cleanup. V1 manual checks are recorded in
  [README.MD](README.MD). They are separate from the current automated suite.
- **Security.** Keep credentials and customer artifacts out of Git.
- **Completion criteria.** V1 remains identifiable and the V2 setup files are
  present. The milestone was merged into V2 development.
- **Deferred.** Later milestones cover centralized configuration, persistence,
  accounts and external services.

## Milestone 2 — Centralized application configuration · Completed

- **Business objective.** Let the owner tune demo behavior without editing Python.
- **Technical objective.** Load and validate settings at startup and support
  private environment variables.
- **Dependencies.** This milestone builds on Milestone 1 and uses python-dotenv.
- **Deliverables.** The milestone added `config.json`, validation and
  environment helpers. Settings control the upload limit, expiration,
  thresholds, deductions, server binding and UI timing.
- **Tests.** Thirteen unittest cases cover valid settings, missing keys and
  sections, invalid types, limits, threshold ordering, host, port and environment
  lookup. File-loading failures and full boundary coverage remain gaps.
- **Security.** Keep credentials separate from JSON and default to loopback.
- **Completion criteria.** Settings drive the demo and the 13 tests pass.
- **Deferred.** Replace the legacy paid timer and implement persistence in
  Milestone 3. The 300-second paid setting is obsolete for V2.

## Milestone 3 — PostgreSQL database architecture and integration · Completed

The owner and technical architect approved the implementation on
`milestone/03-postgresql`. The owner applied migrations 001 and 002 to
`paywall_demo` and completed manual browser acceptance. Commit `6a4581e`
merged into `development/v2` in `bb8cbd3`. V2 remains local to Windows with
loopback-only access.

**Implemented decisions**

- The local standard-library server uses Psycopg 3 and PostgreSQL 18.
  `DATABASE_URL` selects `paywall_demo`. Only `DATABASE_URL_TEST` selects
  `paywall_demo_test`. Each connection verifies both user identities,
  database and loopback endpoint. Tests create disposable schemas and
  temporary private file roots. Both databases use `paywall_app` for V2.
- The explicit migration runner uses an advisory transaction lock, ordered
  versions and a checksum ledger. Migration 002 adds payment chronology and
  nonblank diagnostic code checks. Startup requires both 001 and 002.
  No automatic migration or destructive development rollback is authorized.
- A guest owns multiple reports. The browser holds the credential and
  `guest_sessions` stores only its SHA-256 digest. The inactivity policy
  above applies. Selection is local to the page. New Diagnostic clears it.
- `reports` stores public UUIDs, immutable JSONB observations, recommendations,
  scoring configuration, versions, preview fields and the original deadline.
  `report_files` tracks staged publication, size, digest, availability and
  deletion for each upload and repair. Startup and bounded background passes
  reconcile tracked operations. Unknown files stay untouched.
- Upload retries require the same guest, key and content. Within the current
  size limit they reuse the original snapshot, files and deadline. Successful
  and failed purchases replay their original outcome for the same key and
  owned report. `payment_attempts` records simulated outcomes at
  USD 50.00. The report lock, a partial unique index and deferred consistency
  checks protect against duplicate purchases and contradictory payment states.
- Only an unpaid report with intact, published files and time remaining can
  be purchased. Cleanup commits its irreversible claim under the report lock
  before touching files. Each retry checks payment and authorization again.
  An expired or unavailable report requires another upload for a new purchase.
  Paid findings remain available if a paid file goes missing.

**Acceptance evidence.** The owner confirmed independent paid and unpaid
reports, unpaid file cleanup, paid file retention, restart persistence and
isolation between browsers. An interrupted upload produced exactly one
report on retry. Invalid JSON left the count unchanged. See the
[owner acceptance record](README_V2.md#owner-acceptance-record).

All 135 distinct automated checks passed. Pytest covered 67 offline and 61
real PostgreSQL cases, including the 16 overlapping unittest cases. The
technical architect independently reran the seven standalone frontend tests
successfully and verified both migration checksums.

**Deferred decisions.** Keep the guest workflow through Milestone 4. Milestone 5
must adapt guest-only ownership constraints for verified transfer and retain
the permanent ID rule above. Milestone 7 needs a separate policy for late
Stripe confirmations after physical cleanup. No customer tables, provider
integrations, administration or dashboard work belongs to Milestone 3.

## Milestone 4 — Brevo email infrastructure · Merged and functionally accepted

**Account preparation confirmed.** The owner authorized this milestone after
creating a free Brevo account, verifying the account email and sender,
generating a standard REST key and confirming Python can access
`BREVO_API_KEY`, `SENDER_EMAIL` and `ADMIN_EMAIL` from the private, ignored
`.env`. On `milestone/04-brevo` the owner applied migration 003 to development,
validated configuration and received the infrastructure test. Submission
showed `accepted` after one attempt. The mailbox showed a `brevosend.com`
sender and delivery refresh failed with a generic error.

**Approved design and implementation**

- Future application modules submit one rendered email for a server-controlled
  operation UUID. Separate modules handle configuration, templates, submission,
  persistence, fixed-origin HTTPS and owner commands. Both test and future
  verification templates have plain text and escaped HTML representations.
- Additive migration 003 creates `email_messages` and `email_delivery_attempts`.
  A unique operation key and row locks coordinate callers. Each attempt commits
  before network I/O. A second transaction records the outcome. Only proven
  pre-send failures or rate limits permit bounded retries in the originating
  process. No local body, verification secret or durable send queue is required.
- Acceptance and delivery are separate. Refresh requires the exact recipient
  and one consistent provider message ID across all rows. A known ID must
  match exactly. Without a stored ID, every row must carry the operation
  tag. A conflicting tag or ambiguous report blocks the entire update.
  Brevo sender rewrites never identify an operation or replace its saved
  sender. The owner command distinguishes lookup and validation failures.
  A stale claim becomes uncertain. Unresolved operations require operator review.
  Guest diagnostics, polling, payments and cleanup remain independent.
- The owner utility restricts a confirmed live test to `ADMIN_EMAIL`. There is
  no email HTTP route, webhook or automatic provider polling.

**Evidence.** Mocked events reproduced the rejection of
a rewritten sender. The original error did not identify the failing check.
The focused suite passed 185 cases, including upgrade and rollback, duplicate
races, interrupted commits, lost replies, sender rewrites, conflicting events
and guest isolation. All automated provider exchanges were simulated.
The full Windows run passed 294 pytest cases (200 offline and 94 on
disposable PostgreSQL schemas). The 16 overlapping unittest cases also
passed. Seven standalone frontend tests bring the total to 301 distinct checks.

Migration 003 and its checksum are unchanged. The owner subsequently verified
[live delivery and reconciliation](README_V2.md#owner-email-acceptance).
Commit `9091642` merged into `development/v2` in `c918834`. Comprehensive
independent source review is deferred until after the V2 demonstration.

**Deferred.** Milestone 5 adds registration, code generation and validation,
sign-in and ownership transfer. Milestone 8 adds purchase communications.

## Milestone 5 — Customer registration, email verification and authentication · Merged and functionally accepted

**Implementation on `milestone/05-customer-auth`.** The local server requires
a verified customer for every diagnostic, history, report, purchase and file
operation. Simulated payment still gates paid results and repair files.
The customer ID identifies the account. Only the authenticated cookie grants access.

- Migration 004 adds customers, verification challenges and customer sessions.
  The original guest links remain valid until a verified claim. A single-owner
  check and revised immutable report trigger allow one transfer, record its
  source and time and protect results, payment and cleanup decisions.
- One workflow serves new and returning customers. Lowercase the entire
  validated ASCII address, retaining dots and plus suffixes. Bind each code
  to its challenge and address with HMAC-SHA-256 using `APP_SECRET_KEY`.
  Browser and pre-authentication cookies must match persisted digests.
- The default code expires after 600 seconds or five mistakes. A new request
  supersedes the prior browser challenge. Enforce a 60-second per-address
  cooldown and rolling hourly limits of 5 per address, 10 per browser and
  60 across the application. The committed challenge reserves the request.
  EmailService submits outside the transaction. Its durable history determines
  eligibility, including uncertain submissions when the customer has the code.
- Consume the challenge, create or reuse the account, recheck the original
  guest cookie after locking reports, transfer ownership, revoke that guest
  and issue fresh session credentials in one transaction. Server inactivity
  expires after 24 hours by default. The absolute limit is seven days.
  Logout revokes one session. Polling never renews access.

**Test status.** All 355 pytest cases and 12 standalone frontend checks passed
on Windows. The 16 overlapping unittest cases also passed. All provider
exchanges were mocked. See [automated verification](README_V2.md#automated-verification).

**Acceptance evidence.** The owner confirmed migration 004 and all ten tables,
11/11 browser tests, real verification mail, sequential customer IDs, guest
transfer, account isolation, simulated purchases and restart persistence.
The 355 pytest cases and 12 frontend checks total 367 distinct checks. Work
in `1f883eb` merged into `development/v2` in `7114413`. Independent comprehensive
source review remains deferred until after the demonstration.

**Approved scope**

- **Business objective.** Let customers verify their email and return to their
  own purchases and history, including reports created as guests.
- **Technical objective.** Introduce permanent customer accounts and transfer
  existing guest reports to the verified owner. Require verified customer
  authentication for diagnostic downloads and uploads.
- **Dependencies.** This milestone requires persistent guest sessions, reports
  and retention from Milestone 3 and configured Brevo delivery from Milestone 4.
- **Deliverables.** Register customers by email with permanent sequential
  PostgreSQL IDs beginning at 1001. Implement six-digit verification through
  Brevo, code expiry, attempt limits, resend and single-use handling, returning
  access, authenticated sessions and logout. Returning customers can securely
  recover account access by verifying their email without a conventional
  password. This cannot recover a lost or expired guest session.
- **Schema change.** Use an explicit additive migration to revise guest-only
  ownership constraints and the `preserve_report` trigger. Permit only the
  verified transfer described below. Enforce a single owner throughout and
  keep the diagnostic snapshot immutable.
- **Ownership transfer.** After successful verification, require the existing
  valid browser cookie to transfer guest reports. Transfer all existing reports
  from that session in one transaction. Without proof of guest ownership,
  leave those reports intact and untransferred.
  Include reports whose files have already been deleted. Preserve report IDs,
  complete results, payment state, remaining files, cleanup state and unpaid
  file deadlines. Repeated verification must not duplicate or reassign reports.
  Associate future reports directly with the permanent customer.
- **Tests.** Verify IDs 1001 and 1002 on a fresh, isolated database with two
  successful registrations. Cover returning accounts, duplicate registration,
  invalid or replayed codes, expiry, attempt limits, logout and expired sessions.
  Test mixed paid and unpaid reports, transfer failure and retry, isolation
  between guests, and rejection of guest-only requests to both diagnostic routes.
  Confirm that a missing or expired guest cookie prevents transfer even after
  successful email verification.
- **Security.** Verify control of the source guest session before transfer.
  Never accept a report ID alone as proof of ownership. Store only cryptographic
  hashes of codes and tokens. Rotate sessions, restrict cookies, protect state
  changes and enforce access on the server.
- **Completion criteria.** Only authenticated, email-verified customers can
  download diagnostics or upload results. A guest token grants neither access
  to those routes nor access to transferred reports. Returning customers keep
  their ID and history, including transferred reports and new purchases.
  Other customers' records remain inaccessible.
- **Deferred.** Later milestones add catalog workflows, Stripe and the dashboard.

## Milestone 6 — Product management, diagnostic categories and script versioning · Accepted by the owner

**Implemented on `milestone/06-diagnostic-products`.** A public catalog precedes
verified access. A selection survives email verification. A signed-in customer
can switch products without changing saved reports.

**Owner acceptance.** The owner applied migration 005 to `paywall_demo` and
confirmed all 13 expected PostgreSQL tables. [Manual browser testing](README_V2.md#milestone-6-manual-acceptance)
verified scoring, repair generation and simulated purchases for both products.
The owner also confirmed unpaid file expiration, retention of historical
reports and persistence of authenticated access across server restarts.

- PostgreSQL stores ordered categories, priced products and versioned scripts.
  A partial unique index limits each product to one active version. Only
  published versions under active products and categories are eligible for
  new work. Application code verifies private
  version-specific artifacts against SHA-256 before use. It never executes SQL
  artifacts or uploaded diagnostics.
- Performance offers Index Fragmentation Analysis v2. Security offers Database
  Security Assessment v1. Both return fictional data with explicit identity
  and version. Only the original fragmentation workflow accepts legacy untagged
  samples. Both repairs start at USD 50.00.
- Migration 005 links earlier reports to fragmentation v1, preserves all original
  results and ownership data, and backfills the original name and price.
  Report contracts and completed transactions are immutable. Simulated attempts
  reference the report's exact USD price. Catalog changes leave previous
  purchases, previews, eligibility windows and file cleanup untouched.
- `catalog.py` supports creating and updating entries, adding private SQL drafts,
  publishing and activating reviewed versions and disabling products. Milestone 9
  will supply operator controls. A trusted operator must review SQL and its
  output against a supported evaluator. A new format or algorithm can require
  reviewed code and a migration. The demo has no arbitrary evaluator, admin
  routes, multiple currencies or late-payment handling.
- All 433 pytest cases and 16 standalone frontend tests passed, for 449
  distinct checks. Coverage includes a third category and product using an existing
  evaluator, concurrent deactivation, checksums, rejected contracts, mixed
  purchases, old prices, independent cleanup and recovery, and upgrades
  through 005. See [automated verification](README_V2.md#automated-verification).

**Deferred work.** Independent source-code review is deferred until after the
V2 demonstration. Milestone 8 resolves the initial diagnostic file status when no product is selected.

**Approved scope**

- **Business objective.** Let customers choose a diagnostic and let the owner
  expand the offering without hardcoded categories.
- **Technical objective.** Model categories, products and versioned diagnostic
  scripts as data, starting with Performance and Security.
- **Dependencies.** Milestone 5 provides permanent customer ownership and verified access.
- **Deliverables.** Implement browsing and selection, category and product management,
  script upload, product association, drafts, versioning, activation
  and deactivation. Preserve product selection through registration and
  verification. Record which version produced a report. Expose management
  controls in the Milestone 9 admin interface.
- **Tests.** Add another category without source changes. Exercise multiple
  products, version changes, draft and inactive access rejection, malformed files,
  unsafe paths and mismatched diagnostic output.
- **Security.** Validate files, store them privately and restrict management and
  download access. Never execute uploaded diagnostic scripts on the server.
- **Completion criteria.** A verified customer obtains the correct active version
  and can upload compatible output. Existing reports retain their version links.
- **Deferred.** Milestone 9 adds local management screens. Leave advanced
  sandboxing and production script integrity infrastructure to V3.

## Milestone 7 — Stripe payment integration and payment lifecycle · Accepted and merged

**Account preparation confirmed.** The owner authorized the sandbox on
`milestone/07-stripe-payments` at `c3b5841`, with Stripe CLI 1.57.0 and
private settings. Independent rotation of the CLI signing secret remains
unresolved. Keep forwarding local. See the [owner checklist](README_V2.md#milestone-7-owner-acceptance)
for development migration 007, listener verification and browser acceptance.
The owner confirmed acceptance and merge through migration 007. The original Windows regression
run passed 504 pytest cases and 22 standalone frontend cases, giving 526
distinct checks. The 16 unittest cases also passed and overlap with pytest.
Stripe and email provider calls were mocked.

**Manual acceptance finding.** The owner applied migration 006 and verified
sandbox connectivity. Checkout returned a cached HTTP 400 for the obsolete
payment method field. On SDK 16.1.0 and API `2026-10-28.endive`, the request
now filters to cards using `allowed_payment_method_types`. Follow-up migration
007 supports definitive creation rejection while protecting uncertain attempts.
Older unbound attempts use lookup only. The owner can record a verified
legacy rejection through the guarded [recovery procedure](README_V2.md#recover-the-rejected-checkout).
Do not reuse the rejected key or change a bound Session. This is Milestone 7
remediation.
The follow-up regression run passed 510 pytest and 22 Node cases, giving
532 distinct checks. All 16 overlapping unittest cases passed separately.

- Migration 006 extends payment attempts and adds a durable event ledger.
  Earlier simulated purchases retain their original access and provider.
  The old customer payment endpoint has been removed.
- One committed attempt reserves both files before any Stripe call. The
  original report deadline stays fixed. Session creation uses the saved USD
  price and one stable Stripe key. A separate worker reconciles overdue
  attempts, including after restarts. Uncertain outcomes retain both files.
- Only a retrieved, matching, paid and complete test Session can authorize a
  purchase. Report and payment commit together, even after the original
  deadline. Confirmed unpaid expiry permits cleanup after that deadline.
  A missing file is recorded separately from the payment.

- **Business objective.** Unlock only the repair and results purchased for a
  specific report.
- **Technical objective.** Replace simulated payment with Stripe Checkout and
  authoritative, signature-verified, idempotent webhook processing.
- **Dependencies.** Complete Milestones 3–6 and the Stripe setup above.
- **Deliverables.** Hosted card Checkout, customer and report linkage, status
  transitions, permanent payment and event history, failed payments, cancellation
  and duplicate handling. The authorized listener handles four Checkout
  events and failed PaymentIntents.
- **Tests.** Exercise mocked Checkout and local webhooks, forged signatures,
  redirects without confirmation, replay, out-of-order delivery, failures,
  unpaid file cleanup during checkout and references to
  the wrong customer or report. Verify a second unpaid report stays locked.
- **Security.** Verify the signature on the original request body. Validate
  payment details and ownership on the server. Never grant access from browser
  state or leave the demo unlock endpoint as a bypass.
- **Completion criteria.** A verified successful payment grants access exactly
  once for the correct purchase. Other events remain traceable without duplicate
  fulfillment or loss of retained records, results or paid files.
- **Deferred.** Refund and dispute access rules need an owner decision and
  separate authorization. Milestone 8 covers the dashboard, receipts,
  attachments, notifications and delivery tracking. Live charges are outside V2.

## Milestone 8 — Customer dashboard, report history and fulfillment · Accepted and merged

Migration 008 adds two durable obligations per newly confirmed Stripe payment.
The server uses the existing Brevo ledger and packages each original SQL file
in a ZIP for both recipients. Existing purchases receive no backfill. The owner
confirmed real Brevo delivery to both recipients, background fulfillment,
attachment integrity, restart persistence, duplicate prevention and customer
recovery. The follow-up removes the redundant dropdown from Report History.
See the [acceptance record](README_V2.md#milestone-8-owner-acceptance).
The owner confirmed acceptance and merge before Milestone 9.

- **Business objective.** Let customers return to review their account, findings,
  payments and purchased files.
- **Technical objective.** Present persistent customer-scoped history and enforce
  access on every retrieval.
- **Dependencies.** This milestone requires verified sessions, products, durable
  reports and Stripe test history. Require verified customer ownership and
  confirmed payment before fulfillment. Use Brevo for real transactional email.
- **Deliverables.** Show paid and unpaid reports in customer history even after
  file cleanup. Display authorized diagnostic results from the database, use
  cleanup state to identify unavailable downloads and preserve paid-only
  access checks. Include account details and payment history. Customers who
  return through verified email access can retrieve multiple prior purchases.
- **Fulfillment.** After confirmed payment, email the customer a purchase receipt
  and send the purchased repair script to their verified email address. Email
  a notification containing that customer's purchased repair script to the
  configured administrator address. Persist delivery status for each item
  and recipient. Retry failed deliveries without duplicating successful sends.
- **Tests.** Cover empty history, repeat visits after restart, multiple purchases,
  unpaid file cleanup beside paid reports, direct download requests and denied
  access to another account. Verify that a missing file leaves the report
  visible with the same authorized results and no new payment privileges.
  Verify receipt and attachment recipients, correct script selection, failed
  delivery recovery and duplicate suppression. Deny unconfirmed fulfillment.
- **Security.** Enforce ownership and purchase rights for every resource.
  Keep private file paths and credentials out of responses.
- **Completion criteria.** Customers can retrieve their own purchases after
  restart and see their unpaid reports and authorized results after file
  deletion. Other customers' records remain inaccessible.
- **Deferred.** Account deletion and its interaction with indefinite retention
  of all reports and results require an approved policy. Export scope also
  requires review.

## Milestone 9 — Local administration and view management · Accepted and merged

The local operator explicitly enables administration at startup with
`LOCAL_ADMIN_ENABLED`. Catalog changes use the existing transactional
operations and script storage. Validated application settings take effect
on restart. Presentation changes affect only the page. Migrations remain
at 008. See the [owner checklist](README_V2.md#milestone-9-owner-acceptance).
The owner confirmed functional acceptance before Milestone 10.

- **Business objective.** Let the owner manage diagnostic offerings locally.
- **Technical objective.** Provide a loopback-only administration interface
  for the management operations from Milestone 6.
- **Dependencies.** Complete Milestones 6–8 and review local access restrictions.
- **Deliverables.** Let the owner create, manage and activate diagnostic
  categories, products and script versions through the local interface without
  editing application source. Support uploads, associations, drafts and deactivation.
- **Local views.** Provide a demo toggle between a production-style customer
  view and the development/admin view. Hide backend visualization and the API
  inspector in the customer view. The toggle controls presentation only.
  Authentication and authorization remain independent of view selection.
- **Settings.** Configure non-secret application settings through the local
  administration interface. Validate settings before applying or persisting
  changes. Keep credentials and other secrets out of this interface.
- **Tests.** Create a third category and publish a version through the UI.
  Verify invalid upload rejection, version history, deactivation, network
  restrictions and protection against forged state-changing requests. Test
  view visibility, unchanged access checks and rejection of invalid settings
  without changing the running or persisted configuration.
- **Security.** Keep admin access local even if the application host setting
  changes. Never expose unauthenticated administration on a network. Validate
  file operations and keep customer and admin actions separate.
- **Completion criteria.** The owner can manage the catalog without code changes.
  Only active products and scripts are available to eligible customers.
- **Deferred.** Leave full administrator authentication, MFA and advanced
  role-based permissions to V3.

## Milestone 10 — Final integration, end-to-end testing and V2 completion · Implementation complete

The [release runbook](README_V2.md#v2-release-runbook) covers startup,
shutdown, sandbox forwarding, owner acceptance and troubleshooting.
The [optional reset procedure](DEMO_RESET.md) is owner-operated and has
not been run. No new migration or dependency is required. The new regression
follows a catalog change through sandbox checkout, duplicate webhook delivery,
restart, historical download and both receipts. See the
[verification record](README_V2.md#milestone-10-verification-record).

Owner and technical architect release acceptance remains pending. Independent
source review follows the demo. Keep the local Stripe CLI signing secret
rotation issue open and restrict operation to the trusted local machine.
No merge, live payments, public deployment or V3 work is authorized.

- **Business objective.** Demonstrate the full workflow on the owner's Windows
  machine and obtain local V2 acceptance.
- **Technical objective.** Verify the integrated application, setup, migrations,
  recovery steps and regression suite from a clean isolated environment.
- **Dependencies.** Complete Milestones 1–9. Use a configured Brevo account,
  Stripe in test mode, a separate PostgreSQL test database and disposable file storage.
- **Deliverables.** Provide reproducible setup and test instructions, acceptance evidence,
  resolved blockers, known limitations and a reviewed V3 backlog.
- **Tests.** Run the full suite and both new and returning customer journeys,
  from selection through verified upload, test payment, restart and download.
  Include the transition from stored guest reports to verified ownership,
  two customers, mixed payment states, history after unpaid file cleanup,
  provider failures, duplicate events, admin publishing and access denial.
- **Security.** Recheck loopback restrictions, isolation, secret handling,
  file safety, session revocation, webhook validation and test database safeguards.
- **Completion criteria.** All tests pass, approved journeys work locally,
  documentation reflects the running system, and the owner and reviewer sign off.
- **Deferred.** Public deployment and production operations remain outside V2.

## V3 and other boundaries

Defer public production deployment, operational monitoring, database backup
and disaster recovery infrastructure, full administrator authentication, MFA,
advanced role-based permissions, advanced script sandboxing, production-grade
script security and integrity infrastructure, and advanced privacy and compliance
controls to V3. These deferrals do not waive basic V2 security, customer
isolation, indefinite retention of all report records and diagnostic results,
or indefinite retention of paid files and payment history.
