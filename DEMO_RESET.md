# Optional owner procedure for a clean development demo

For another presentation, sign out and use a fresh browser profile with a
different authorized test mailbox. This preserves access to all purchases.
**New Diagnostic** only clears the selection. Neither action needs a reset.

Use the procedure below only if an empty local customer and payment history
is required. It keeps the original database and its files together as a
permanent archive. Old purchases will be accessible only in that archive.
If they must stay accessible in the running application, stop here.
External Stripe sandbox history, Brevo logs and delivered mail are unaffected.
Never use this procedure on real customer data, a shared installation,
`paywall_demo_test` or a remote server. There is no HTTP reset capability
for stored data. This procedure has not been executed during release testing.

## 1. Confirm and freeze

1. Obtain explicit owner approval for this specific reset and archive.
   Record a unique timestamp in the form `YYYYMMDD_HHMMSS`. Use it in
   every archive name below. Never reuse an existing destination.
2. Finish or resolve all outstanding sandbox sessions and deliveries first.
   Resolve ambiguous events and mail with the providers. Stop new activity,
   close all demo tabs, stop the listener and server with Ctrl+C, and stop
   email and recovery tools. Do not restart until verification succeeds.
3. From the repository root, verify the existing development connection,
   migration checksums, required guards and every catalog script, read-only.
   Stop on any error. Use the same check after the reset.

```powershell
@'
from database import get_connection
from migrate import require_current
from storage_files import Storage, LIVE
with get_connection("development") as conn:
    conn.execute("SET TRANSACTION READ ONLY")
    require_current(conn)
    print("Database OID", conn.execute(
        "SELECT oid FROM pg_database WHERE datname = current_database()"
    ).fetchone()["oid"])
    if not all((LIVE / d).is_dir() for d in ("uploads", "repair_scripts", "diagnostic_scripts")):
        raise SystemExit("Missing storage directory")
    storage = Storage("development", LIVE)
    for row in conn.execute("SELECT * FROM diagnostic_script_versions"):
        storage.read_script(row)
    print(conn.execute("""
        SELECT (SELECT count(*) FROM public.diagnostic_categories) AS categories,
               (SELECT count(*) FROM public.diagnostic_products) AS products,
               (SELECT count(*) FROM public.diagnostic_script_versions) AS versions
    """).fetchone())
    print("Development checks passed")
'@ | .\.venv\Scripts\python.exe -
```

4. Record the original database OID and three counts. Back up the complete development database using
   pgAdmin's custom format with all data, schema, sequences and privileges.
   Copy the entire matching `storage` tree, including hidden files and drafts,
   and `config.json` into a private, encrypted, unsynced archive outside Git.
   Keep credentials separate. Verify a restorable backup and compare file
   counts and hashes. Stop for missing paid files, incomplete writes,
   unexpected files, links or failed checks. Retain the archive indefinitely.

## 2. Preserve the original and create a working copy

In pgAdmin on local PostgreSQL 18, verify the server address, port 5432,
database name `paywall_demo` and owner `paywall_app`. Close all connections
to it. Using the local database administrator connected to the maintenance
database `postgres`, rename **only** `paywall_demo` to
`paywall_demo_archive_YYYYMMDD_HHMMSS` in database properties.
Create a new database named exactly `paywall_demo`, owned by `paywall_app`,
choosing the just-renamed archive as **Template** on the Definition tab.
Use the original locale and encoding. Never use an empty template.
Stop on any error. Leave the archive untouched and disconnected.

In File Explorer, verify the repository's absolute path and show hidden
files. Move the contents of `storage/uploads` and `storage/repair_scripts`
except the two `.gitkeep` files to separately named folders in the same
private archive, keeping each folder distinct. Verify both live folders
are empty apart from those markers. Never move `diagnostic_scripts`, edit
`.env`, change configuration, or delete originals. Repeat the read-only
check. Require a different OID and identical catalog counts before continuing.

## 3. Clear only the development copy

Open a new pgAdmin Query Tool connection as **paywall_app** to the new
local **paywall_demo**. Close other clients. Review the complete block.
Replace the empty archive name with the exact timestamped name and the
zero in `original_oid` with the recorded **original** database OID. Only after
verifying the backups and receiving approval, type `RESET paywall_demo`
inside the empty confirmation quotes. Run the whole block together.
Never execute the TRUNCATE statement separately. Leave the transaction open.

```sql
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL search_path = pg_catalog, public;
DO $reset$
DECLARE
    archive_name text := '';
    original_oid oid := 0;
    confirmation text := '';
BEGIN
    IF confirmation <> 'RESET paywall_demo'
       OR current_database() <> 'paywall_demo'
       OR session_user <> 'paywall_app' OR current_user <> 'paywall_app'
       OR coalesce(host(inet_server_addr()), '') NOT IN ('127.0.0.1', '::1')
       OR coalesce(host(inet_client_addr()), '') NOT IN ('127.0.0.1', '::1')
       OR inet_server_port() IS DISTINCT FROM 5432
       OR archive_name !~ '^paywall_demo_archive_[0-9]{8}_[0-9]{6}$'
       OR NOT EXISTS (SELECT FROM pg_database WHERE datname = archive_name AND oid = original_oid
                      AND datdba = 'paywall_app'::regrole)
       OR EXISTS (SELECT FROM pg_stat_activity WHERE datname = current_database()
                  AND pid <> pg_backend_pid() AND backend_type = 'client backend')
    THEN RAISE EXCEPTION 'Stop. Confirmation, archive or local identity check failed';
    END IF;
    IF (SELECT array_agg(version ORDER BY version) FROM public.schema_migrations)
          IS DISTINCT FROM ARRAY[1,2,3,4,5,6,7,8]
       OR EXISTS (SELECT FROM public.payment_attempts WHERE status = 'pending' OR livemode)
       OR EXISTS (SELECT FROM public.payment_events WHERE status IN ('received','retry'))
       OR EXISTS (SELECT FROM public.report_files WHERE state IN ('staged','pending','invalid','missing'))
       OR EXISTS (SELECT FROM public.email_messages
                  WHERE status IN ('recorded','submitting','temporary_failure','uncertain','deferred'))
       OR EXISTS (SELECT FROM public.purchase_fulfillment q
                  LEFT JOIN public.email_messages m USING (operation_id)
                  WHERE m.id IS NULL OR m.status NOT IN ('accepted','delivered'))
    THEN RAISE EXCEPTION 'Stop. Resolve schema, payment, file or delivery issues';
    END IF;
    TRUNCATE TABLE public.purchase_fulfillment, public.payment_events,
        public.payment_attempts, public.report_files, public.reports,
        public.verification_challenges, public.customer_sessions, public.customers,
        public.guest_sessions, public.email_delivery_attempts, public.email_messages
        CONTINUE IDENTITY RESTRICT;
END;
$reset$;
SELECT (SELECT count(*) FROM public.customers) AS customers,
       (SELECT count(*) FROM public.reports) AS reports,
       (SELECT count(*) FROM public.payment_attempts) AS attempts,
       (SELECT count(*) FROM public.diagnostic_categories) AS categories,
       (SELECT count(*) FROM public.diagnostic_products) AS products,
       (SELECT count(*) FROM public.diagnostic_script_versions) AS versions;
```

Expect three zeros followed by the original catalog counts. On any failure
or doubt run `ROLLBACK;` in the same session. Only if all checks passed,
run `COMMIT;` separately in that session. Identity counters continue.
No migration, schema change, catalog reseed or sequence reset is needed.
Close the query connection. Repeat the read-only verification. Open a
fresh browser profile after [startup](README_V2.md#v2-release-runbook).
Verify the catalog and an empty history with an authorized new sign-in.

## Recovery

Keep the application offline for any interrupted step. A database rollback
cannot undo file moves. If commit status is unknown, inspect the counts
again from a fresh connection before doing anything else. Never retry blindly.
Before any new activity, the owner can quarantine the working copy under a
fresh name, rename the untouched original back to `paywall_demo` and restore
its paired files to the original paths without overwriting other data.
Verify hashes, counts and catalog again before startup. If either database
has received new writes, preserve both sets and reconcile identities,
payments and deliveries with the technical architect before recovery.
Never replay receipts or reuse issued customer IDs.
