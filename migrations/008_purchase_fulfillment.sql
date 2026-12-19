-- Only new successful Stripe transitions enqueue work. No historical backfill.
CREATE TABLE purchase_fulfillment (
    payment_id bigint NOT NULL REFERENCES payment_attempts,
    audience text NOT NULL CHECK (audience IN ('customer', 'administrator')),
    operation_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    check_after timestamptz NOT NULL DEFAULT clock_timestamp(),
    blocked_by text CHECK (blocked_by IN ('configuration', 'repair')),
    PRIMARY KEY (payment_id, audience)
);
CREATE INDEX fulfillment_due ON purchase_fulfillment(check_after);

-- Extend the existing ledger's allowed message types in the same transaction.
ALTER TABLE email_messages
    DROP CONSTRAINT email_messages_message_type_check,
    ADD CONSTRAINT email_messages_message_type_check CHECK (
        message_type IN ('infrastructure_test', 'verification', 'purchase_customer', 'purchase_administrator'));
