-- Additive store, preserving 0001 and the namespace UUID algorithm.
CREATE TABLE memory.working_states (
    namespace_id uuid NOT NULL,
    session_id text NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    payload jsonb NOT NULL,
    PRIMARY KEY(namespace_id, session_id),
    FOREIGN KEY(namespace_id, session_id) REFERENCES memory.sessions(namespace_id, session_id)
        ON DELETE CASCADE,
    CHECK (payload->>'session_id' = session_id),
    CHECK ((payload->>'revision')::integer = revision)
);
CREATE TABLE memory.episodes (
    namespace_id uuid NOT NULL,
    session_id text NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY(namespace_id, session_id),
    FOREIGN KEY(namespace_id, session_id) REFERENCES memory.sessions(namespace_id, session_id)
        ON DELETE CASCADE,
    CHECK (payload->>'session_id' = session_id)
);
CREATE TABLE memory.event_receipts (
    namespace_id uuid NOT NULL REFERENCES memory.namespaces(namespace_id) ON DELETE CASCADE,
    event_id text NOT NULL,
    payload_sha256 text NOT NULL,
    ack jsonb NOT NULL,
    PRIMARY KEY(namespace_id, event_id)
);
CREATE TABLE memory.write_audit (
    namespace_id uuid NOT NULL,
    event_id text NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY(namespace_id, event_id),
    FOREIGN KEY(namespace_id, event_id) REFERENCES memory.event_receipts(namespace_id, event_id)
        ON DELETE CASCADE
);
-- Date-only seed histories are episodes, never inferred profile facts.
INSERT INTO memory.episodes
SELECT namespace_id, session_id, jsonb_build_object(
    'schema_version','1.0', 'record_type','episode', 'session_id',session_id,
    'customer_id',customer_id, 'need_id',need_id, 'call_date',call_date::text,
    'revision',1, 'summary',COALESCE(summary,''), 'outcome',outcome,
    'fact_ids','[]'::jsonb, 'advice','[]'::jsonb, 'open_items','[]'::jsonb, 'source',source)
FROM memory.sessions WHERE source->>'kind'='seed'
ON CONFLICT DO NOTHING;
