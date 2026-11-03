-- SELECT only. Metadata/hashes/vectors belong to the safe RAG corpus, never Memory.
SELECT a.corpus_version, c.status AS lexical_status,
       d.space_id, d.input_set_hash, d.ready_at,
       s.dimension, s.encoding_config_hash, s.encoding_config
FROM rag.active_corpus a JOIN rag.corpora c USING (corpus_version)
LEFT JOIN rag.dense_corpora d USING (corpus_version)
LEFT JOIN rag.embedding_spaces s USING (space_id);

SELECT e.chunk_id, c.parent_chunk_id, c.source_path, c.source_hash,
       e.space_id, vector_dims(e.embedding) AS dimension,
       vector_norm(e.embedding) AS norm, e.embedding_input_hash,
       e.embedding_input_hash = c.content_hash AS input_hash_matches,
       c.token_count, c.source_spans
FROM rag.embeddings e JOIN rag.active_corpus a USING (corpus_version)
JOIN rag.chunks c USING (corpus_version, chunk_id)
ORDER BY e.chunk_id;

SELECT e.corpus_version, e.space_id, vector_dims(e.embedding) AS dimension,
       count(*) AS vectors, count(DISTINCT c.parent_chunk_id) AS parents,
       min(vector_norm(e.embedding)) AS min_norm,
       max(vector_norm(e.embedding)) AS max_norm
FROM rag.embeddings e JOIN rag.chunks c USING (corpus_version, chunk_id)
GROUP BY 1, 2, 3 ORDER BY 1, 2;

SELECT version, sha256 FROM memory.schema_migrations ORDER BY version;
