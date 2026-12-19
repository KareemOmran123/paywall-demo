-- NULL identifies pre-007 attempts. Never send a changed request with their keys.
ALTER TABLE payment_attempts
    ADD COLUMN create_calls integer CHECK (create_calls >= 0),
    ADD COLUMN rejection_request_id text CHECK (rejection_request_id ~ '^req_[a-zA-Z0-9]{1,100}$'),
    DROP CONSTRAINT payment_attempts_failure_code_check,
    ADD CHECK (failure_code IN ('expired','unavailable','cleanup','stripe_rejected')),
    ADD CHECK (failure_code IS DISTINCT FROM 'stripe_rejected' OR
               (provider='stripe' AND external_checkout_id IS NULL AND external_payment_id IS NULL
                AND NOT processing AND cancel_requested_at IS NULL AND reconciled_at IS NULL));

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
       OR (OLD.provider='stripe' AND OLD.status='pending' AND NEW.status='failed'
           AND (NEW.failure_code IS DISTINCT FROM 'stripe_rejected' OR OLD.external_checkout_id IS NOT NULL
                OR OLD.external_payment_id IS NOT NULL OR OLD.checkout_created_at IS NOT NULL
                OR OLD.reconciled_at IS NOT NULL OR OLD.processing OR OLD.cancel_requested_at IS NOT NULL)) THEN
        RAISE EXCEPTION 'Immutable payment history' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
