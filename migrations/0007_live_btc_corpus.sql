-- Preserve complete BTC source snapshots and fixture identity without changing old migrations.
CREATE TABLE IF NOT EXISTS live_catalog_sources (
    source_path text PRIMARY KEY,
    sha256 text NOT NULL,
    content bytea NOT NULL,
    imported_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS live_import_customers (
    customer_id text PRIMARY KEY,
    phone text NOT NULL,
    source_path text NOT NULL,
    source_sha256 text NOT NULL
);
ALTER TABLE live_calls ADD COLUMN IF NOT EXISTS import_customer_id text;
CREATE INDEX IF NOT EXISTS live_calls_import_customer_idx
    ON live_calls(import_customer_id, started_at DESC);
