-- Additive lexical storage. Raw internal source text is deliberately not persisted.
CREATE SCHEMA rag;

CREATE TABLE rag.corpora (
    corpus_version text PRIMARY KEY CHECK (corpus_version ~ '^[0-9a-f]{64}$'),
    manifest_hash text NOT NULL CHECK (manifest_hash = corpus_version),
    manifest jsonb NOT NULL,
    lexical_config jsonb NOT NULL,
    lexical_config_hash text NOT NULL,
    status text NOT NULL CHECK (status IN ('staging', 'lexical_ready')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE rag.documents (
    corpus_version text NOT NULL REFERENCES rag.corpora,
    source_path text NOT NULL CHECK (source_path LIKE 'policy/%.md'),
    source_hash text NOT NULL CHECK (source_hash ~ '^[0-9a-f]{64}$'),
    PRIMARY KEY (corpus_version, source_path),
    UNIQUE (corpus_version, source_path, source_hash)
);

CREATE TABLE rag.chunks (
    corpus_version text NOT NULL,
    chunk_id text NOT NULL,
    parent_chunk_id text NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal >= 0),
    source_path text NOT NULL,
    source_hash text NOT NULL,
    retrieval_text text NOT NULL CHECK (length(retrieval_text) > 0),
    content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    projection_hash text NOT NULL CHECK (projection_hash ~ '^[0-9a-f]{64}$'),
    token_count integer NOT NULL CHECK (token_count BETWEEN 1 AND 512),
    metadata jsonb NOT NULL CHECK (metadata->>'disclosure' IN
        ('public', 'restock_projection', 'policy_projection')),
    source_spans jsonb NOT NULL,
    PRIMARY KEY (corpus_version, chunk_id),
    UNIQUE (corpus_version, parent_chunk_id, ordinal),
    FOREIGN KEY (corpus_version, source_path, source_hash)
        REFERENCES rag.documents (corpus_version, source_path, source_hash)
);

CREATE TABLE rag.active_corpus (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    corpus_version text NOT NULL REFERENCES rag.corpora
);

-- The application serializes writers and verifies full readback before activation.
-- Also prevent an accidental pointer to an unvalidated staging corpus in SQL.
CREATE FUNCTION rag.check_active_ready() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM rag.corpora
        WHERE corpus_version = NEW.corpus_version AND status = 'lexical_ready') THEN
        RAISE EXCEPTION 'RAG_CORPUS_NOT_LEXICAL_READY';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER rag_active_ready BEFORE INSERT OR UPDATE ON rag.active_corpus
    FOR EACH ROW EXECUTE FUNCTION rag.check_active_ready();
