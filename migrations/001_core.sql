CREATE TABLE schema_migrations (
    version integer PRIMARY KEY CHECK (version > 0),
    name text NOT NULL UNIQUE,
    checksum text NOT NULL CHECK (checksum ~ '^[0-9a-f]{64}$'),
    applied_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE guest_sessions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    token_hash bytea NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),
    created_at timestamptz NOT NULL,
    last_activity_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    revocation_reason text,
    CHECK (last_activity_at >= created_at AND expires_at > last_activity_at),
    CHECK (revoked_at IS NOT NULL OR revocation_reason IS NULL)
);

CREATE TABLE reports (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    public_id uuid NOT NULL UNIQUE CHECK (uuid_extract_version(public_id) IS NOT DISTINCT FROM 4),
    upload_key uuid NOT NULL UNIQUE,
    guest_session_id bigint NOT NULL REFERENCES guest_sessions,
    diagnostic_code text NOT NULL,
    diagnostic_version integer NOT NULL CHECK (diagnostic_version > 0),
    result_schema_version integer NOT NULL CHECK (result_schema_version > 0),
    result jsonb NOT NULL,
    health_score integer NOT NULL CHECK (health_score BETWEEN 0 AND 100),
    critical_issues integer NOT NULL CHECK (critical_issues >= 0),
    warnings integer NOT NULL CHECK (warnings >= 0),
    publication text NOT NULL DEFAULT 'staged' CHECK (publication IN ('staged','ready','failed')),
    paid_at timestamptz,
    unpaid_deadline timestamptz NOT NULL,
    cleanup_authorized_at timestamptz,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    published_at timestamptz,
    CHECK (unpaid_deadline > created_at),
    CHECK ((publication = 'ready') = (published_at IS NOT NULL)),
    CHECK (paid_at IS NULL OR (publication = 'ready' AND paid_at < unpaid_deadline
                               AND cleanup_authorized_at IS NULL)),
    CHECK (cleanup_authorized_at IS NULL OR cleanup_authorized_at >= unpaid_deadline),
    CHECK (result @> jsonb_build_object(
        'health_score', health_score, 'critical_issues', critical_issues, 'warnings', warnings,
        'diagnostic_code', diagnostic_code, 'diagnostic_version', diagnostic_version,
        'result_schema_version', result_schema_version)),
    CHECK ((jsonb_typeof(result->'observations') = 'array' AND
            jsonb_array_length(result->'issues') = critical_issues + warnings AND
            jsonb_array_length(result->'repair_commands') = critical_issues + warnings) IS TRUE)
);
CREATE INDEX report_history ON reports(guest_session_id, created_at DESC);
CREATE INDEX report_expiry ON reports(unpaid_deadline) WHERE paid_at IS NULL AND cleanup_authorized_at IS NULL;
CREATE INDEX unfinished_publication ON reports(updated_at) WHERE publication <> 'ready' AND cleanup_authorized_at IS NULL;

CREATE TABLE report_files (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    report_id bigint NOT NULL REFERENCES reports,
    kind text NOT NULL CHECK (kind IN ('upload','repair')),
    storage_key uuid NOT NULL UNIQUE CHECK (uuid_extract_version(storage_key) IS NOT DISTINCT FROM 4),
    state text NOT NULL DEFAULT 'staged'
        CHECK (state IN ('staged','available','missing','invalid','pending','deleted')),
    expected_size bigint NOT NULL CHECK (expected_size >= 0),
    sha256 bytea NOT NULL CHECK (octet_length(sha256) = 32),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    available_at timestamptz,
    cleanup_authorized_at timestamptz,
    cleanup_attempts integer NOT NULL DEFAULT 0 CHECK (cleanup_attempts >= 0),
    last_attempt_at timestamptz,
    next_attempt_at timestamptz,
    cleanup_error text CHECK (cleanup_error IN ('io_error','unsafe_path')),
    deleted_at timestamptz,
    missing_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (report_id, kind),
    CHECK ((state = 'deleted') = (deleted_at IS NOT NULL)),
    CHECK ((state IN ('pending','deleted')) = (cleanup_authorized_at IS NOT NULL)),
    CHECK (state <> 'available' OR available_at IS NOT NULL),
    CHECK (state <> 'missing' OR missing_at IS NOT NULL)
);
CREATE INDEX cleanup_due ON report_files(next_attempt_at, report_id) WHERE state = 'pending';

CREATE TABLE payment_attempts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    report_id bigint NOT NULL REFERENCES reports,
    provider text NOT NULL DEFAULT 'simulated' CHECK (provider = 'simulated'),
    idempotency_key uuid NOT NULL UNIQUE,
    status text NOT NULL CHECK (status IN ('pending','succeeded','failed','cancelled')),
    amount_minor integer NOT NULL CHECK (amount_minor = 5000),
    currency text NOT NULL CHECK (currency = 'USD'),
    external_payment_id text,
    external_checkout_id text,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    completed_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    failure_code text CHECK (failure_code IN ('expired','unavailable','cleanup')),
    CHECK ((status = 'pending') = (completed_at IS NULL)),
    CHECK ((status = 'failed') = (failure_code IS NOT NULL))
);
CREATE INDEX attempt_history ON payment_attempts(report_id, created_at);
CREATE UNIQUE INDEX one_purchase ON payment_attempts(report_id) WHERE status = 'succeeded';

-- Freeze the accepted snapshot, the original deadline and irreversible decisions.
CREATE FUNCTION preserve_report() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (OLD.public_id, OLD.upload_key, OLD.guest_session_id, OLD.result, OLD.created_at, OLD.unpaid_deadline)
       IS DISTINCT FROM
       (NEW.public_id, NEW.upload_key, NEW.guest_session_id, NEW.result, NEW.created_at, NEW.unpaid_deadline)
       OR (OLD.cleanup_authorized_at IS NOT NULL AND NEW.cleanup_authorized_at IS DISTINCT FROM OLD.cleanup_authorized_at)
       OR (OLD.paid_at IS NOT NULL AND NEW.paid_at IS DISTINCT FROM OLD.paid_at) THEN
        RAISE EXCEPTION 'Immutable report data' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER immutable_report BEFORE UPDATE ON reports
    FOR EACH ROW EXECUTE FUNCTION preserve_report();

-- Check the final transaction state, including operations on child rows.
CREATE FUNCTION check_report() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    parent bigint;
    r reports%ROWTYPE;
    success_time timestamptz;
BEGIN
    IF TG_TABLE_NAME = 'reports' THEN
        parent := NEW.id;
    ELSIF TG_OP = 'DELETE' THEN
        parent := OLD.report_id;
    ELSE
        IF TG_OP = 'UPDATE' AND NEW.report_id <> OLD.report_id THEN
            RAISE EXCEPTION 'Cannot move report data' USING ERRCODE = '23514';
        END IF;
        parent := NEW.report_id;
    END IF;
    SELECT * INTO r FROM reports WHERE id = parent FOR UPDATE;
    SELECT completed_at INTO success_time FROM payment_attempts
        WHERE report_id = parent AND status = 'succeeded';
    IF r.paid_at IS DISTINCT FROM success_time
       OR (SELECT count(*) FROM report_files WHERE report_id = parent) <> 2
       OR EXISTS (SELECT FROM report_files WHERE report_id = parent AND
           (cleanup_authorized_at IS DISTINCT FROM r.cleanup_authorized_at
            OR (r.publication = 'ready' AND state = 'staged'))) THEN
        RAISE EXCEPTION 'Inconsistent report, files or payment' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER report_consistency AFTER INSERT OR UPDATE ON reports
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_report();
CREATE CONSTRAINT TRIGGER payment_consistency AFTER INSERT OR UPDATE OR DELETE ON payment_attempts
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_report();
CREATE CONSTRAINT TRIGGER file_consistency AFTER INSERT OR UPDATE OR DELETE ON report_files
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_report();
