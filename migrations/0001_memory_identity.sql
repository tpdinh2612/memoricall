CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS memory;

CREATE TABLE IF NOT EXISTS memory.namespaces (
    namespace_id uuid PRIMARY KEY,
    run_id text NOT NULL,
    config text NOT NULL CHECK (config IN ('full', 'baseline_no_memory')),
    scenario_id text NOT NULL,
    UNIQUE (run_id, config, scenario_id)
);
CREATE TABLE IF NOT EXISTS memory.customers (
    namespace_id uuid NOT NULL REFERENCES memory.namespaces,
    customer_id text NOT NULL CHECK (customer_id <> ''),
    name text,
    honorific text,
    region text CHECK (region IN ('bac', 'trung', 'nam')),
    source jsonb NOT NULL,
    PRIMARY KEY (namespace_id, customer_id)
);
CREATE TABLE IF NOT EXISTS memory.customer_identities (
    namespace_id uuid NOT NULL,
    identity_id text NOT NULL,
    customer_id text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('phone', 'zalo_id', 'fb_id')),
    value text NOT NULL CHECK (value <> ''),
    verification text NOT NULL CHECK (verification IN ('seed_asserted', 'confirmed')),
    source jsonb NOT NULL,
    PRIMARY KEY (namespace_id, identity_id),
    FOREIGN KEY (namespace_id, customer_id) REFERENCES memory.customers,
    UNIQUE (namespace_id, customer_id, kind, value),
    CHECK (kind <> 'phone' OR value ~ '^0[0-9]{9}$')
);
CREATE INDEX IF NOT EXISTS identities_lookup
    ON memory.customer_identities(namespace_id, kind, value);

CREATE TABLE IF NOT EXISTS memory.sessions (
    namespace_id uuid NOT NULL REFERENCES memory.namespaces,
    session_id text NOT NULL,
    customer_id text,
    need_id text,
    channel text NOT NULL CHECK (channel IN
        ('hotline', 'chat_fanpage', 'zalo_oa', 'web_chat', 'other')),
    call_date date NOT NULL,
    started_at timestamptz,
    ended_at timestamptz,
    status text NOT NULL CHECK (status IN ('open', 'closed', 'handed_off')),
    summary text,
    outcome text CHECK (outcome IN ('hen_goi_lai', 'chot_don', 'tu_choi', 'chuyen_may', 'khac')),
    source jsonb NOT NULL,
    PRIMARY KEY (namespace_id, session_id),
    FOREIGN KEY (namespace_id, customer_id) REFERENCES memory.customers,
    CHECK (ended_at IS NULL OR started_at IS NULL OR ended_at >= started_at)
);
CREATE INDEX IF NOT EXISTS sessions_customer
    ON memory.sessions(namespace_id, customer_id, call_date DESC);

CREATE TABLE IF NOT EXISTS memory.facts (
    namespace_id uuid NOT NULL,
    fact_id text NOT NULL,
    customer_id text NOT NULL,
    scope_id text NOT NULL CHECK (scope_id ~ '^(customer|need:[^[:space:]]+|order:[^[:space:]]+)$'),
    subject text NOT NULL CHECK (subject IN ('self', 'household', 'third_party')),
    key text NOT NULL CHECK (key IN ('room_area_m2', 'budget_vnd', 'has_children', 'size',
        'color', 'blocker', 'selected_product', 'order_id', 'payment')),
    value jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('active', 'pending', 'superseded', 'stale', 'retracted')),
    observed_at timestamptz NOT NULL,
    valid_from timestamptz NOT NULL,
    valid_to timestamptz,
    supersedes text,
    source jsonb NOT NULL,
    PRIMARY KEY (namespace_id, fact_id),
    FOREIGN KEY (namespace_id, customer_id) REFERENCES memory.customers,
    UNIQUE (namespace_id, fact_id, customer_id, scope_id, subject, key),
    FOREIGN KEY (namespace_id, supersedes, customer_id, scope_id, subject, key)
        REFERENCES memory.facts(namespace_id, fact_id, customer_id, scope_id, subject, key),
    CHECK (supersedes IS NULL OR supersedes <> fact_id),
    CHECK (valid_to IS NULL OR valid_to >= valid_from),
    CHECK (key NOT IN ('room_area_m2', 'budget_vnd', 'selected_product') OR scope_id LIKE 'need:%'),
    CHECK (key <> 'order_id' OR source->>'kind' IN ('seed', 'tool')),
    CHECK (CASE key
        WHEN 'budget_vnd' THEN jsonb_typeof(value) = 'number'
            AND value::text ~ '^[0-9]+$'
        WHEN 'room_area_m2' THEN CASE WHEN jsonb_typeof(value) = 'number'
            THEN (value::text)::numeric > 0 ELSE false END
        WHEN 'has_children' THEN jsonb_typeof(value) = 'boolean'
        ELSE jsonb_typeof(value) = 'string' AND length(btrim(value #>> '{}')) > 0 END)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_scalar_fact
    ON memory.facts(namespace_id, customer_id, scope_id, subject, key) WHERE status = 'active';

CREATE TABLE IF NOT EXISTS memory.seed_imports (
    namespace_id uuid PRIMARY KEY REFERENCES memory.namespaces,
    sha256 text NOT NULL,
    schema_version text NOT NULL,
    imported_at timestamptz NOT NULL DEFAULT now(),
    counts jsonb NOT NULL
);
