-- Retain the existing price FK, one_purchase and deferred timestamp checks.
-- A late confirmation must belong to a Stripe reservation made before expiry.
ALTER TABLE reports
    DROP CONSTRAINT reports_check2,
    ADD CHECK (paid_at IS NULL OR (publication = 'ready' AND cleanup_authorized_at IS NULL)),
    ADD UNIQUE (id, customer_id);

ALTER TABLE payment_attempts
    DROP CONSTRAINT payment_attempts_provider_check,
    DROP CONSTRAINT payment_attempts_status_check,
    ADD CHECK (provider IN ('simulated','stripe')),
    ADD CHECK (status IN ('pending','succeeded','failed','cancelled','expired')),
    ADD COLUMN customer_id bigint,
    ADD FOREIGN KEY (report_id, customer_id) REFERENCES reports(id, customer_id),
    ADD COLUMN stripe_key uuid UNIQUE,
    ADD COLUMN livemode boolean,
    ADD COLUMN return_origin text,
    ADD COLUMN checkout_created_at timestamptz,
    ADD COLUMN checkout_expires_at timestamptz,
    ADD COLUMN cancel_requested_at timestamptz,
    ADD COLUMN reconciled_at timestamptz,
    ADD COLUMN next_check_at timestamptz,
    ADD COLUMN retry_count integer CHECK (retry_count >= 0),
    ADD COLUMN issue text CHECK (issue IN ('uncertain','mismatch','file_unavailable','card_failed')),
    ADD COLUMN processing boolean,
    ADD CONSTRAINT stripe_terms CHECK (provider <> 'stripe' OR (
        customer_id IS NOT NULL AND stripe_key IS NOT NULL AND livemode IS FALSE
        AND return_origin IS NOT NULL AND return_origin ~ '^http://127[.]0[.]0[.]1:[0-9]{1,5}$'
        AND checkout_expires_at IS NOT NULL AND checkout_expires_at > created_at
        AND retry_count IS NOT NULL AND processing IS NOT NULL
        AND (next_check_at IS NOT NULL) = (status = 'pending')
        AND (external_checkout_id IS NULL) = (checkout_created_at IS NULL)
        AND (external_checkout_id IS NULL OR external_checkout_id ~ '^cs_test_[a-zA-Z0-9_]+$')
        AND (external_payment_id IS NULL OR external_payment_id ~ '^pi_[a-zA-Z0-9_]+$')
        AND (status IN ('pending','failed') OR
             (external_checkout_id IS NOT NULL AND reconciled_at IS NOT NULL))
        AND (status <> 'succeeded' OR external_payment_id IS NOT NULL)
    ));

CREATE UNIQUE INDEX stripe_session ON payment_attempts(external_checkout_id) WHERE provider='stripe';
CREATE UNIQUE INDEX stripe_intent ON payment_attempts(external_payment_id) WHERE provider='stripe';
CREATE UNIQUE INDEX stripe_reservation ON payment_attempts(report_id)
    WHERE provider='stripe' AND status='pending';
CREATE INDEX stripe_due ON payment_attempts(next_check_at) WHERE next_check_at IS NOT NULL;

CREATE OR REPLACE FUNCTION preserve_payment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' OR OLD.status <> 'pending' OR
       (OLD.id, OLD.report_id, OLD.idempotency_key, OLD.amount_minor, OLD.currency, OLD.created_at,
        OLD.provider, OLD.customer_id, OLD.stripe_key, OLD.return_origin, OLD.checkout_expires_at, OLD.livemode)
       IS DISTINCT FROM
       (NEW.id, NEW.report_id, NEW.idempotency_key, NEW.amount_minor, NEW.currency, NEW.created_at,
        NEW.provider, NEW.customer_id, NEW.stripe_key, NEW.return_origin, NEW.checkout_expires_at, NEW.livemode)
       OR (OLD.external_checkout_id IS NOT NULL AND OLD.external_checkout_id IS DISTINCT FROM NEW.external_checkout_id)
       OR (OLD.external_payment_id IS NOT NULL AND OLD.external_payment_id IS DISTINCT FROM NEW.external_payment_id)
       OR (OLD.cancel_requested_at IS NOT NULL AND OLD.cancel_requested_at IS DISTINCT FROM NEW.cancel_requested_at)
       OR (OLD.provider='stripe' AND OLD.status='pending' AND NEW.status='failed') THEN
        RAISE EXCEPTION 'Immutable payment history' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION check_reservation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    r reports%ROWTYPE;
    parent bigint;
BEGIN
    IF TG_TABLE_NAME = 'reports' THEN parent := NEW.id;
    ELSE parent := NEW.report_id;
    END IF;
    SELECT * INTO r FROM reports WHERE id=parent FOR UPDATE;
    IF EXISTS (SELECT FROM payment_attempts p WHERE p.report_id=parent AND (
        (p.provider='stripe' AND p.status IN ('pending','succeeded') AND
            (p.created_at < r.created_at OR p.created_at >= r.unpaid_deadline OR
             r.publication <> 'ready' OR r.cleanup_authorized_at IS NOT NULL OR
             (p.status='pending' AND r.paid_at IS NOT NULL))) OR
        (p.provider='simulated' AND p.status='succeeded' AND p.completed_at >= r.unpaid_deadline)
    )) THEN
        RAISE EXCEPTION 'Inconsistent checkout reservation' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER report_reservation AFTER INSERT OR UPDATE ON reports
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_reservation();
CREATE CONSTRAINT TRIGGER payment_reservation AFTER INSERT OR UPDATE ON payment_attempts
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_reservation();

CREATE TABLE payment_events (
    event_id text PRIMARY KEY CHECK (length(event_id) BETWEEN 5 AND 255),
    provider text NOT NULL DEFAULT 'stripe' CHECK (provider='stripe'),
    event_type text NOT NULL CHECK (length(event_type) BETWEEN 1 AND 128),
    object_id text NOT NULL CHECK (length(object_id) BETWEEN 1 AND 255),
    attempt_id bigint REFERENCES payment_attempts,
    received_at timestamptz NOT NULL,
    processed_at timestamptz,
    status text NOT NULL CHECK (status IN ('received','retry','processed','ignored')),
    reason text CHECK (reason IN ('unrelated','mismatch','uncertain')),
    CHECK ((processed_at IS NOT NULL) = (status IN ('processed','ignored'))),
    CHECK (status <> 'processed' OR attempt_id IS NOT NULL)
);
CREATE INDEX events_by_attempt ON payment_events(attempt_id, received_at);
