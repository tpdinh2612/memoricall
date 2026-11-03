-- Chỉ đọc ID/hash/vị trí; không SELECT nguồn raw nội bộ hoặc dữ liệu khách.
SELECT corpus_version, status, lexical_config_hash, created_at
FROM rag.corpora ORDER BY created_at;

SELECT d.source_path, d.source_hash, d.corpus_version
FROM rag.documents d JOIN rag.active_corpus a USING (corpus_version)
ORDER BY d.source_path;

SELECT c.chunk_id, c.parent_chunk_id, c.source_path, c.token_count,
       c.metadata->>'disclosure' AS disclosure, c.content_hash,
       c.source_spans
FROM rag.chunks c JOIN rag.active_corpus a USING (corpus_version)
ORDER BY c.chunk_id;

SELECT c.corpus_version, count(*) AS retrieval_chunks,
       count(DISTINCT c.parent_chunk_id) AS projected_parents
FROM rag.chunks c JOIN rag.active_corpus a USING (corpus_version)
GROUP BY c.corpus_version;
