-- Additive exact-cosine storage; lexical snapshots and Memory rows are unchanged.
CREATE TABLE rag.embedding_spaces (
    space_id text PRIMARY KEY CHECK (space_id ~ '^[0-9a-f]{64}$'),
    dimension integer NOT NULL CHECK (dimension BETWEEN 1 AND 16000),
    encoding_config jsonb NOT NULL,
    encoding_config_hash text NOT NULL CHECK (encoding_config_hash ~ '^[0-9a-f]{64}$'),
    CHECK ((encoding_config->'embedding'->>'dimension')::integer = dimension),
    UNIQUE (space_id, dimension)
);

ALTER TABLE rag.chunks ADD UNIQUE (corpus_version, chunk_id, content_hash);
CREATE TABLE rag.embeddings (
    corpus_version text NOT NULL,
    chunk_id text NOT NULL,
    space_id text NOT NULL,
    dimension integer NOT NULL,
    embedding_input_hash text NOT NULL,
    embedding vector NOT NULL,
    PRIMARY KEY (corpus_version, space_id, chunk_id),
    FOREIGN KEY (corpus_version, chunk_id, embedding_input_hash)
        REFERENCES rag.chunks (corpus_version, chunk_id, content_hash),
    FOREIGN KEY (space_id, dimension) REFERENCES rag.embedding_spaces (space_id, dimension),
    CHECK (vector_dims(embedding) = dimension),
    -- pgvector rejects NaN/Infinity components itself. Also reject zero/non-unit vectors.
    CHECK (abs(vector_norm(embedding) - 1.0) < 0.0001)
);

CREATE TABLE rag.dense_corpora (
    corpus_version text NOT NULL REFERENCES rag.corpora,
    space_id text NOT NULL REFERENCES rag.embedding_spaces,
    input_set_hash text NOT NULL CHECK (input_set_hash ~ '^[0-9a-f]{64}$'),
    ready_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (corpus_version, space_id)
);

CREATE FUNCTION rag.check_embedding_space() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM rag.corpora WHERE corpus_version = NEW.corpus_version
        AND manifest->>'space_id' = NEW.space_id) THEN
        RAISE EXCEPTION 'RAG_EMBEDDING_SPACE_MISMATCH';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER rag_embedding_space BEFORE INSERT OR UPDATE ON rag.embeddings
    FOR EACH ROW EXECUTE FUNCTION rag.check_embedding_space();

CREATE FUNCTION rag.check_dense_ready() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM rag.corpora WHERE corpus_version = NEW.corpus_version
        AND manifest->>'space_id' = NEW.space_id) THEN
        RAISE EXCEPTION 'RAG_EMBEDDING_SPACE_MISMATCH';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM rag.chunks WHERE corpus_version = NEW.corpus_version)
        OR EXISTS (SELECT 1 FROM rag.chunks c WHERE c.corpus_version = NEW.corpus_version
            AND NOT EXISTS (SELECT 1 FROM rag.embeddings e
                WHERE e.corpus_version = c.corpus_version AND e.chunk_id = c.chunk_id
                AND e.space_id = NEW.space_id AND e.embedding_input_hash = c.content_hash)) THEN
        RAISE EXCEPTION 'RAG_INCOMPLETE_EMBEDDINGS';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER rag_dense_ready BEFORE INSERT OR UPDATE ON rag.dense_corpora
    FOR EACH ROW EXECUTE FUNCTION rag.check_dense_ready();
