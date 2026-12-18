-- All timestamps are UTC instants. Only verified identities have accounts.
CREATE TABLE customers (
    id BIGINT GENERATED ALWAYS AS IDENTITY (START WITH 1001 INCREMENT BY 1) PRIMARY KEY,
    email text COLLATE "C" NOT NULL UNIQUE,
    created_at timestamptz NOT NULL,
    verified_at timestamptz NOT NULL,
    CHECK (email = lower(email) AND email ~ '^[!-~]+@[!-~]+$' AND length(email) <= 254),
    CHECK (isfinite(created_at) AND isfinite(verified_at) AND verified_at >= created_at)
);

CREATE TABLE customer_sessions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id bigint NOT NULL REFERENCES customers,
    token_hash bytea NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),
    created_at timestamptz NOT NULL,
    last_activity_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    absolute_expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    CHECK (isfinite(created_at) AND created_at <= last_activity_at
           AND last_activity_at < expires_at AND expires_at <= absolute_expires_at
           AND isfinite(absolute_expires_at))
);
CREATE INDEX sessions_by_customer ON customer_sessions(customer_id);

-- Reserve operation_id before EmailService creates the message. The matching
-- email_messages row is authoritative for submission and recovery after a crash.
CREATE TABLE verification_challenges (
    id uuid PRIMARY KEY,
    operation_id uuid NOT NULL UNIQUE,
    email text COLLATE "C" NOT NULL,
    browser_hash bytea NOT NULL CHECK (octet_length(browser_hash) = 32),
    binding_hash bytea NOT NULL CHECK (octet_length(binding_hash) = 32),
    guest_session_id bigint REFERENCES guest_sessions,
    code_digest bytea NOT NULL CHECK (octet_length(code_digest) = 32),
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    attempt_limit smallint NOT NULL CHECK (attempt_limit BETWEEN 1 AND 10),
    failed_attempts smallint NOT NULL DEFAULT 0 CHECK (failed_attempts BETWEEN 0 AND attempt_limit),
    consumed_at timestamptz,
    invalidated_at timestamptz,
    CHECK (email = lower(email) AND email ~ '^[!-~]+@[!-~]+$' AND length(email) <= 254),
    CHECK (isfinite(created_at) AND expires_at > created_at AND isfinite(expires_at)),
    CHECK (consumed_at IS NULL OR (invalidated_at IS NULL AND failed_attempts < attempt_limit
           AND consumed_at >= created_at AND consumed_at < expires_at)),
    CHECK (failed_attempts < attempt_limit OR invalidated_at IS NOT NULL)
);
CREATE INDEX request_window ON verification_challenges(created_at);
CREATE INDEX email_requests ON verification_challenges(email, created_at);
CREATE INDEX browser_requests ON verification_challenges(browser_hash, created_at);
CREATE UNIQUE INDEX one_pending_challenge ON verification_challenges(browser_hash)
    WHERE consumed_at IS NULL AND invalidated_at IS NULL;

ALTER TABLE reports
    ALTER COLUMN guest_session_id DROP NOT NULL,
    ADD COLUMN customer_id bigint REFERENCES customers,
    ADD COLUMN original_guest_id bigint REFERENCES guest_sessions,
    ADD COLUMN transferred_at timestamptz,
    ADD CONSTRAINT exactly_one_owner CHECK (num_nonnulls(guest_session_id, customer_id) = 1),
    ADD CONSTRAINT transfer_provenance CHECK (
        (original_guest_id IS NULL AND transferred_at IS NULL) OR
        (customer_id IS NOT NULL AND original_guest_id IS NOT NULL AND transferred_at IS NOT NULL
         AND isfinite(transferred_at) AND transferred_at >= created_at));
CREATE INDEX customer_history ON reports(customer_id, created_at DESC) WHERE customer_id IS NOT NULL;

-- Keep the existing immutable_report trigger and all its original protections.
CREATE OR REPLACE FUNCTION preserve_report() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (OLD.id, OLD.public_id, OLD.upload_key, OLD.result, OLD.created_at, OLD.unpaid_deadline)
       IS DISTINCT FROM
       (NEW.id, NEW.public_id, NEW.upload_key, NEW.result, NEW.created_at, NEW.unpaid_deadline)
       OR (OLD.cleanup_authorized_at IS NOT NULL AND NEW.cleanup_authorized_at IS DISTINCT FROM OLD.cleanup_authorized_at)
       OR (OLD.paid_at IS NOT NULL AND NEW.paid_at IS DISTINCT FROM OLD.paid_at) THEN
        RAISE EXCEPTION 'Immutable report data' USING ERRCODE = '23514';
    END IF;
    IF (OLD.guest_session_id, OLD.customer_id, OLD.original_guest_id, OLD.transferred_at)
       IS DISTINCT FROM (NEW.guest_session_id, NEW.customer_id, NEW.original_guest_id, NEW.transferred_at)
       AND NOT (OLD.guest_session_id IS NOT NULL AND NEW.guest_session_id IS NULL
                AND NEW.customer_id IS NOT NULL AND NEW.original_guest_id IS NOT DISTINCT FROM OLD.guest_session_id
                AND NEW.transferred_at IS NOT NULL
                AND EXISTS (SELECT FROM guest_sessions WHERE id = OLD.guest_session_id
                            AND revoked_at = NEW.transferred_at AND revocation_reason = 'verified transfer'
                            AND expires_at > NEW.transferred_at)) THEN
        RAISE EXCEPTION 'Invalid ownership transition' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
