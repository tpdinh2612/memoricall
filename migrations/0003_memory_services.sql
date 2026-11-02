CREATE TABLE memory.policy_receipts (
    namespace_id uuid NOT NULL,
    event_id text NOT NULL,
    payload_sha256 text NOT NULL,
    result jsonb NOT NULL,
    PRIMARY KEY(namespace_id,event_id),
    FOREIGN KEY(namespace_id,event_id) REFERENCES memory.event_receipts(namespace_id,event_id)
        ON DELETE CASCADE
);
-- Identity/CRM remain separate from deletable conversation memory.
CREATE TABLE memory.memory_deletions (
    namespace_id uuid NOT NULL REFERENCES memory.namespaces(namespace_id) ON DELETE CASCADE,
    request_id text NOT NULL,
    customer_id text NOT NULL,
    effective_at timestamptz NOT NULL,
    counts jsonb NOT NULL,
    PRIMARY KEY(namespace_id,request_id)
);
CREATE INDEX memory_deletion_barrier ON memory.memory_deletions
    (namespace_id,customer_id,effective_at DESC);
