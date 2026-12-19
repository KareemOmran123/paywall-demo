ALTER TABLE reports
    ADD CONSTRAINT reports_paid_at_not_before_creation
        CHECK (paid_at IS NULL OR paid_at >= created_at),
    ADD CONSTRAINT reports_diagnostic_code_nonblank
        CHECK (diagnostic_code ~ '[^[:space:]]');

ALTER TABLE payment_attempts
    ADD CONSTRAINT payment_attempts_completed_at_not_before_creation
        CHECK (completed_at IS NULL OR completed_at >= created_at);
