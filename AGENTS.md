# Engineering instructions for Database Paywall Demo V2

These instructions apply throughout the repository. Read [README_V2.md](README_V2.md)
for the running application and [PLANS.md](PLANS.md) for approved decisions and
milestone boundaries. Roadmap status alone never authorizes implementation.

## Before making changes

1. Confirm the task, authorized milestone, expected branch and scope with the
   owner's instructions. Inspect the actual branch, status, recent history,
   staged and unstaged diffs, and untracked files. Stop on a branch mismatch.
2. Read the affected code, tests, configuration and documentation. Preserve
   existing work, including untracked files. If work overlaps or requirements
   conflict, report the blocker and wait for a decision before overwriting anything.
3. Identify the behavior to preserve and run relevant baseline tests. Check
   for side effects first. The demo server can delete files on startup.
   Use disposable fixtures and isolated storage for lifecycle tests.
4. Implement only the authorized milestone. Report missing decisions, unsafe
   operations and scope changes for review. Never begin the next milestone
   automatically.

**Git belongs to the project owner.** The owner performs all changes through
GitHub Desktop. Codex may inspect Git information only. Never stage, unstage,
commit, push, pull, merge, rebase, create/delete/switch branches, reset, clean,
stash, restore, discard changes or modify Git configuration.

## Engineering practice

- Keep changes small and coherent. Preserve working behavior unless the owner
  has approved a change. Follow existing Python naming and style conventions.
- Write clear Python and separate HTTP handling, diagnostic rules, persistence,
  file operations and provider calls as those areas evolve. Avoid broad rewrites,
  speculative abstractions and unnecessary dependencies.
- Keep non-secret settings in validated `config.json` and secrets exclusively
  in the private, ignored `.env`. Keep `.env.example` free of values. Never
  hardcode, print, log, document, request in chat or commit secrets. Never
  commit `.env`, customer files or generated reports.
- Keep V2 local to Windows with loopback binding by default. Never expose an
  unauthenticated admin interface over a network. Respect the V3 deferrals
  in PLANS.md.

## Ownership and authentication by milestone

- **Milestones 3 and 4** preserve the local guest workflow. Allow diagnostic
  downloads and uploads without registration or email verification. Milestone 4
  adds Brevo delivery infrastructure only.
- **Milestone 3** introduces temporary guest ownership. Issue unpredictable
  session tokens and store only their cryptographic hashes in PostgreSQL.
  Persist each guest session and its multiple independent reports across
  application restarts. Guest sessions never create permanent customer
  accounts or receive customer IDs.
- **Beginning with Milestone 5**, require authenticated customers with verified
  email addresses for both diagnostic downloads and uploads. Enforce this on
  the server. A guest token alone must never authorize either operation.
  After verification, transfer guest reports only when the existing browser
  cookie proves control of the active guest session. Transfer only that
  session's reports, including those whose files have been removed. Preserve
  results, payment state, remaining files, cleanup state and unpaid file deadlines.
  Associate future reports directly with the permanent customer.
- For every report, payment and file operation, check the specific report
  against its current owner. A transferred report must no longer be accessible
  through the guest token. Customer IDs never authenticate a request.

## Guest session policy

- Starting in Milestone 3, expire a guest session after **90 days of inactivity**.
  Give the browser cookie a matching 90-day lifetime. Only meaningful,
  user-initiated actions in a valid session, such as submitting a diagnostic
  upload, refresh the inactivity deadline and renew the cookie for 90 days.
  Expired sessions cannot be refreshed.
- Automatic `/api/status` polling, static asset requests, automatic page
  refreshes, health checks and background requests must never extend the
  session or renew the cookie.
- The existing valid browser cookie is the sole proof of guest ownership.
  V2 provides no independent guest-token recovery. If the token is lost or
  expires before registration, the guest cannot recover access or claim
  those reports by registering later.
- Expiration revokes guest access. Neither expiration nor token loss may
  delete reports, paid records, diagnostic results or associated files.
  Guest activity and expiration must never change an unpaid file deadline.

## Report retention and file cleanup

- From Milestone 3, retain the complete database record, complete diagnostic
  results, metadata and ownership information for every paid and unpaid
  report indefinitely. Keep payment history indefinitely.
- **Paid reports.** Retain the original uploaded JSON and generated repair SQL
  files indefinitely. Never automatically delete paid data or files.
- **Unpaid reports.** The `reports.unpaid_expiry_seconds` setting in
  `config.json` (default 60 seconds) governs physical files only. At the
  deadline, verify that the report is still unpaid. Delete only its physical
  uploaded JSON and generated repair SQL files. Never delete its report
  record or diagnostic results. Record cleanup state for each file, handle
  missing files gracefully and recheck payment before any retry.
- Keep reports visible in the owner's history after cleanup. Serve authorized
  diagnostic results from the database even when the files are gone. Enforce
  existing payment checks for all paid-only findings and downloads. Retaining
  a result never grants access. Protect other reports during cleanup, reset,
  new uploads and restarts.

## Session and file safety

- Keep raw session tokens out of server storage, logs and diagnostic displays. Use
  HttpOnly cookies, appropriate same-site protections and request forgery
  defenses. Rotate and revoke sessions when access changes. From Milestone 5,
  store only cryptographic hashes of verification codes and enforce code
  expiration and attempt limits.
- Validate external inputs on the server, including sizes, types, ranges,
  filenames and paths. Use server-controlled names and private storage. Check
  containment and ownership before reading or deleting files. Never execute
  arbitrary uploaded scripts on the server. Customers run diagnostics locally.
- Use Stripe test mode only. Never trust browser success or a redirect. Verify
  webhook signatures, process events idempotently and match payment to the
  correct customer and report before granting access.

## PostgreSQL

- Use Psycopg 3 with parameterized queries. Use version-controlled migrations,
  document rollback and recovery steps, and obtain explicit authorization
  before any destructive database change.
- Preserve foreign keys and enforce appropriate unique constraints and indexes.
  Wrap multi-step database operations in transactions. Use UTC timestamps.
  Plan for filesystem failures separately from database rollback.
- Beginning with Milestone 5, assign permanent customer IDs with PostgreSQL
  `BIGINT GENERATED ALWAYS AS IDENTITY (START WITH 1001 INCREMENT BY 1) PRIMARY KEY`.
  Accept sequence gaps. Never randomize, renumber or recycle these IDs.

## External service gates

Before any milestone requiring an external account, stop and report its
prerequisites. Guide the owner through the relevant checklist in PLANS.md.
The owner and technical architect handle account setup and local configuration.
Wait for the owner's explicit readiness confirmation and authorization.

- **Milestone 4 requires Brevo** with a verified sender, transactional email
  enabled, API credentials and local environment settings.
- **Milestone 7 requires Stripe** with test mode, test credentials, webhook
  configuration, signing secret and local webhook testing.

Never invent credentials, use placeholders as working secrets or start integration
work while the account gate is pending.

## Tests and handoff

- Add appropriate automated tests for every feature and regression tests for fixes.
  Cover success, rejection, boundaries, edge cases, failure recovery, data isolation
  and security. Include unit and integration tests appropriate to each milestone.
  Never weaken, skip or delete tests to obtain a passing result.
- Prefer pytest. Keep working unittest cases compatible. Install development
  dependencies with `python -m pip install -r requirements-dev.txt` in the
  project virtual environment. Keep test-only packages out of `requirements.txt`.
- Require `DATABASE_URL_TEST` for real PostgreSQL integration tests, including
  every destructive test. Use only the isolated `paywall_demo_test` database.
  Never fall back to `DATABASE_URL`, which targets development (`paywall_demo`).
  Refuse to run if the setting or database is missing, the target is ambiguous,
  or it resolves to the development database. Verify the actual database identity
  before any test setup, writes or cleanup. Never print either connection string.
- Run targeted tests and the entire regression suite after changes. From the
  repository root run `python -m pytest -v` and, while unittest cases remain,
  `python -m unittest discover -v`. Report failures and unavailable checks.
  Do not declare completion with failing tests.
- At the end of **every implementation milestone**, update README_V2.md with
  behavior, dependencies, configuration, environment variable names only,
  migrations and rollback, test commands, limitations and deferred work.
  Keep PLANS.md status accurate.
- Report what changed, exact test commands and outcomes, limitations, blockers
  and decisions needed. Stop for review by the project owner and technical
  architect before proceeding.
