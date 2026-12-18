-- Stable codes double as public identifiers. The active version is the
-- single published child selected by the partial unique index below.
CREATE TABLE diagnostic_categories (
    code text COLLATE "C" PRIMARY KEY CHECK (code ~ '^[a-z][a-z0-9-]{0,47}$'),
    name text NOT NULL UNIQUE CHECK (length(btrim(name)) BETWEEN 1 AND 100),
    description text NOT NULL DEFAULT '' CHECK (length(description) <= 500),
    display_order integer NOT NULL CHECK (display_order >= 0),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE diagnostic_products (
    code text COLLATE "C" PRIMARY KEY CHECK (code ~ '^[a-z][a-z0-9-]{0,47}$'),
    category_code text NOT NULL REFERENCES diagnostic_categories,
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
    description text NOT NULL CHECK (length(btrim(description)) BETWEEN 1 AND 500),
    price_minor integer NOT NULL CHECK (price_minor > 0),
    currency text NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    active boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (category_code, name)
);

CREATE TABLE diagnostic_script_versions (
    product_code text COLLATE "C" REFERENCES diagnostic_products,
    version integer CHECK (version > 0),
    artifact_name text NOT NULL UNIQUE,
    artifact_sha256 bytea NOT NULL CHECK (octet_length(artifact_sha256) = 32),
    evaluator text NOT NULL,
    processing jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    published_at timestamptz,
    activated_at timestamptz,
    active boolean NOT NULL DEFAULT false,
    PRIMARY KEY (product_code, version),
    CHECK (artifact_name = product_code || '-v' || version || '.sql'),
    CHECK (published_at >= created_at AND activated_at >= published_at),
    CHECK (activated_at IS NULL OR published_at IS NOT NULL),
    CHECK (NOT active OR activated_at IS NOT NULL),
    CHECK ((
        (evaluator = 'fragmentation-v1' AND processing = '{"source":"diagnostics"}') OR
        (evaluator = 'security-v1'
         AND processing - 'critical_score_deduction' - 'warning_score_deduction' = '{}'
         AND jsonb_typeof(processing->'critical_score_deduction') = 'number'
         AND jsonb_typeof(processing->'warning_score_deduction') = 'number'
         AND processing->>'critical_score_deduction' ~ '^([0-9]{1,2}|100)$'
         AND processing->>'warning_score_deduction' ~ '^([0-9]{1,2}|100)$')
    ) IS TRUE)
);
CREATE UNIQUE INDEX one_active_diagnostic ON diagnostic_script_versions(product_code) WHERE active;

CREATE FUNCTION preserve_published_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.published_at IS NOT NULL AND (TG_OP = 'DELETE' OR
        (to_jsonb(NEW) - 'active' - 'activated_at') IS DISTINCT FROM
        (to_jsonb(OLD) - 'active' - 'activated_at')) THEN
        RAISE EXCEPTION 'Immutable published script' USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER immutable_script BEFORE UPDATE OR DELETE ON diagnostic_script_versions
    FOR EACH ROW EXECUTE FUNCTION preserve_published_version();

INSERT INTO diagnostic_categories(code, name, display_order)
VALUES ('performance', 'Performance', 10), ('security', 'Security', 20);

INSERT INTO diagnostic_products(code, category_code, name, description, price_minor, active)
VALUES ('fragmentation', 'performance', 'Index Fragmentation Analysis',
        'Review fictional fragmentation levels and see which indexes need attention.', 5000, true),
       ('security', 'security', 'Database Security Assessment',
        'Review fictional permissions, privileged roles and database settings.', 5000, true);

INSERT INTO diagnostic_script_versions
    (product_code, version, artifact_name, artifact_sha256, evaluator, processing,
     created_at, published_at, activated_at, active)
VALUES
    ('fragmentation', 1, 'fragmentation-v1.sql',
     decode('aeb19266de8c8058c43ffdd72bded9cb5244b51cdf70c0f09b2c0b5939b8ba15', 'hex'),
     'fragmentation-v1', '{"source":"diagnostics"}', now(), now(), NULL, false),
    ('fragmentation', 2, 'fragmentation-v2.sql',
     decode('3f88b787556b17134860acff75c1fa6b420eb10de180852d84cb6ee45ae96313', 'hex'),
     'fragmentation-v1', '{"source":"diagnostics"}', now(), now(), now(), true),
    ('security', 1, 'security-v1.sql',
     decode('cd79a034e77fb8bf3bbd332a8296d67e7110985f35736ddb0fd999ecc4046028', 'hex'),
     'security-v1', '{"critical_score_deduction":25,"warning_score_deduction":10}',
     now(), now(), now(), true);

-- 001-004 only issued fragmentation v1. Never relabel an unknown snapshot.
DO $$
BEGIN
    IF EXISTS (SELECT FROM reports WHERE (diagnostic_code, diagnostic_version)
               IS DISTINCT FROM ('fragmentation'::text, 1)) THEN
        RAISE EXCEPTION 'Unknown legacy diagnostic' USING ERRCODE = '23514';
    END IF;
END $$;

-- Constant defaults backfill old rows without any UPDATE or trigger suspension.
ALTER TABLE reports
    ADD COLUMN product_name text NOT NULL DEFAULT 'Index Fragmentation Analysis'
        CHECK (length(btrim(product_name)) BETWEEN 1 AND 120),
    ADD COLUMN price_minor integer NOT NULL DEFAULT 5000 CHECK (price_minor > 0),
    ADD COLUMN currency text NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    ADD FOREIGN KEY (diagnostic_code, diagnostic_version)
        REFERENCES diagnostic_script_versions(product_code, version),
    ADD UNIQUE (id, price_minor, currency);
ALTER TABLE reports
    ALTER COLUMN product_name DROP DEFAULT,
    ALTER COLUMN price_minor DROP DEFAULT,
    ALTER COLUMN currency DROP DEFAULT;
CREATE INDEX reports_by_version ON reports(diagnostic_code, diagnostic_version);

-- Leave 004 ownership and snapshot protection intact.
CREATE FUNCTION preserve_contract() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NOT EXISTS (
            SELECT FROM diagnostic_products p JOIN diagnostic_script_versions v ON v.product_code=p.code
            WHERE p.code=NEW.diagnostic_code AND v.version=NEW.diagnostic_version
              AND v.published_at IS NOT NULL AND p.name=NEW.product_name
              AND p.price_minor=NEW.price_minor AND p.currency=NEW.currency
            FOR SHARE OF p, v
        ) THEN
            RAISE EXCEPTION 'Invalid report contract' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF (OLD.diagnostic_code, OLD.diagnostic_version, OLD.result_schema_version,
        OLD.product_name, OLD.price_minor, OLD.currency) IS DISTINCT FROM
       (NEW.diagnostic_code, NEW.diagnostic_version, NEW.result_schema_version,
        NEW.product_name, NEW.price_minor, NEW.currency) THEN
        RAISE EXCEPTION 'Immutable report contract' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER verify_contract AFTER INSERT ON reports
    FOR EACH ROW EXECUTE FUNCTION preserve_contract();
CREATE TRIGGER immutable_contract BEFORE UPDATE ON reports
    FOR EACH ROW EXECUTE FUNCTION preserve_contract();

-- Both successful and failed attempts must match the frozen report price.
ALTER TABLE payment_attempts
    DROP CONSTRAINT payment_attempts_amount_minor_check,
    ADD FOREIGN KEY (report_id, amount_minor, currency) REFERENCES reports(id, price_minor, currency);

CREATE FUNCTION preserve_payment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' OR OLD.status <> 'pending' OR
       (OLD.id, OLD.report_id, OLD.idempotency_key, OLD.amount_minor, OLD.currency, OLD.created_at)
       IS DISTINCT FROM
       (NEW.id, NEW.report_id, NEW.idempotency_key, NEW.amount_minor, NEW.currency, NEW.created_at) THEN
        RAISE EXCEPTION 'Immutable payment history' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER immutable_payment BEFORE UPDATE OR DELETE ON payment_attempts
    FOR EACH ROW EXECUTE FUNCTION preserve_payment();
