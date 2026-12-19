-- One logical operation per UUID. Local timestamps record observations.
-- Provider event time belongs to a different clock.
CREATE TABLE email_messages (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operation_id uuid NOT NULL UNIQUE CHECK (uuid_extract_version(operation_id) IS NOT DISTINCT FROM 4),
    message_type text NOT NULL CHECK (message_type IN ('infrastructure_test', 'verification')),
    recipient text NOT NULL CHECK (recipient ~ '^[^[:space:]@[:cntrl:]]+@[^[:space:]@[:cntrl:]]+$'
                                   AND length(recipient) <= 254),
    sender text NOT NULL CHECK (sender ~ '^[^[:space:]@[:cntrl:]]+@[^[:space:]@[:cntrl:]]+$'
                                AND length(sender) <= 254),
    status text NOT NULL DEFAULT 'recorded' CHECK (status IN (
        'recorded', 'submitting', 'accepted', 'temporary_failure', 'permanent_failure',
        'uncertain', 'deferred', 'delivered', 'delivery_failed')),
    attempt_count smallint NOT NULL DEFAULT 0 CHECK (attempt_count BETWEEN 0 AND 5),
    provider_id text UNIQUE CHECK (provider_id ~ '^<[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+>$'
                                   AND length(provider_id) <= 255),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    accepted_at timestamptz,
    delivered_at timestamptz,
    provider_event_at timestamptz,
    CHECK ((status = 'recorded') = (attempt_count = 0)),
    CHECK ((status IN ('accepted', 'deferred', 'delivered', 'delivery_failed')) = (accepted_at IS NOT NULL)),
    -- A lost database commit reply can leave a known ID pending reconciliation.
    CHECK (status = 'uncertain' OR (provider_id IS NOT NULL) = (accepted_at IS NOT NULL)),
    CHECK ((status = 'delivered') = (delivered_at IS NOT NULL)),
    CHECK (provider_event_at IS NULL OR accepted_at IS NOT NULL),
    CHECK (status NOT IN ('deferred', 'delivered', 'delivery_failed') OR provider_event_at IS NOT NULL),
    CHECK (updated_at >= created_at AND isfinite(created_at) AND isfinite(updated_at)),
    CHECK (accepted_at BETWEEN created_at AND updated_at),
    CHECK (delivered_at BETWEEN accepted_at AND updated_at),
    CHECK (isfinite(provider_event_at))
);

CREATE TABLE email_delivery_attempts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    message_id bigint NOT NULL REFERENCES email_messages,
    attempt_number smallint NOT NULL CHECK (attempt_number BETWEEN 1 AND 5),
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    completed_at timestamptz,
    outcome text NOT NULL DEFAULT 'submitting' CHECK (outcome IN (
        'submitting', 'accepted', 'temporary_failure', 'permanent_failure', 'uncertain')),
    error_category text CHECK (error_category IN (
        'connect', 'tls', 'timeout', 'transport', 'rate_limit', 'authentication',
        'rejected', 'duplicate', 'provider_error', 'unexpected_status', 'invalid_response',
        'interrupted', 'finalization')),
    http_status smallint CHECK (http_status BETWEEN 100 AND 599),
    retry_delay_seconds smallint CHECK (retry_delay_seconds BETWEEN 1 AND 300),
    UNIQUE (message_id, attempt_number),
    CHECK (isfinite(started_at) AND completed_at >= started_at AND isfinite(completed_at)),
    CHECK ((outcome = 'submitting') = (completed_at IS NULL)),
    CHECK ((outcome IN ('submitting', 'accepted')) = (error_category IS NULL)),
    CHECK (outcome <> 'submitting' OR http_status IS NULL),
    CHECK (outcome <> 'accepted' OR http_status IS NOT DISTINCT FROM 201),
    CHECK (retry_delay_seconds IS NULL OR (outcome = 'temporary_failure' AND attempt_number < 5))
);
CREATE UNIQUE INDEX one_active_email_attempt ON email_delivery_attempts(message_id)
    WHERE outcome = 'submitting';

-- Validate the committed parent/child pair. A reconciled message may still
-- have an uncertain final attempt because the original response was lost.
CREATE FUNCTION check_email_history() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    parent bigint;
    m email_messages%ROWTYPE;
    a email_delivery_attempts%ROWTYPE;
    previous_end timestamptz;
    n integer := 0;
BEGIN
    IF TG_TABLE_NAME = 'email_messages' THEN
        parent := NEW.id;
    ELSIF TG_OP = 'DELETE' THEN
        parent := OLD.message_id;
    ELSE
        IF TG_OP = 'UPDATE' AND NEW.message_id <> OLD.message_id THEN
            RAISE EXCEPTION 'Cannot move email attempts' USING ERRCODE = '23514';
        END IF;
        parent := NEW.message_id;
    END IF;
    SELECT * INTO m FROM email_messages WHERE id = parent FOR UPDATE;
    previous_end := m.created_at;
    FOR a IN SELECT * FROM email_delivery_attempts WHERE message_id = parent ORDER BY attempt_number LOOP
        n := n + 1;
        IF a.attempt_number <> n OR a.started_at < previous_end
           OR coalesce(a.completed_at, a.started_at) > coalesce(m.accepted_at, m.updated_at)
           OR (n < m.attempt_count AND a.retry_delay_seconds IS NULL)
           OR (n = m.attempt_count AND CASE WHEN m.accepted_at IS NULL
               THEN a.outcome <> m.status ELSE a.outcome NOT IN ('accepted','uncertain') END) THEN
            RAISE EXCEPTION 'Inconsistent email history' USING ERRCODE = '23514';
        END IF;
        previous_end := a.completed_at;
    END LOOP;
    IF n <> m.attempt_count THEN
        RAISE EXCEPTION 'Incorrect email attempt count' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER email_consistency AFTER INSERT OR UPDATE ON email_messages
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_email_history();
CREATE CONSTRAINT TRIGGER attempt_consistency AFTER INSERT OR UPDATE OR DELETE ON email_delivery_attempts
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_email_history();
