"""Read-only counts for the BTC demo corpus and live Memory namespace."""

import json
import os
import hashlib
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from src.agent.live_memory import LIVE_NAMESPACE


def main():
    load_dotenv()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        def count(query, *args):
            return conn.execute(query, args).fetchone()[0]

        version = conn.execute("SELECT corpus_version FROM rag.active_corpus").fetchone()[0]
        documents = conn.execute("SELECT source_path,source_hash FROM rag.documents WHERE corpus_version=%s",
                                 (version,)).fetchall()
        root = Path(__file__).resolve().parents[1]
        source_paths = {path for path, _ in documents}
        all_policy_paths = {p.relative_to(root).as_posix() for p in (root / "policy").glob("*.md")}
        matches = source_paths == all_policy_paths and all(
            (root / path).is_file() and
            hashlib.sha256((root / path).read_bytes()).hexdigest() == digest
            for path, digest in documents)
        print(json.dumps({
            "policy_active_documents": len(documents),
            "policy_active_chunks": count("SELECT count(*) FROM rag.chunks WHERE corpus_version=%s", version),
            "policy_active_vectors": count("SELECT count(*) FROM rag.embeddings WHERE corpus_version=%s", version),
            "policy_current_sources_match": matches,
            "catalog_files": count("SELECT count(*) FROM live_catalog_sources"),
            "catalog_products_and_variants": count("SELECT count(*) FROM live_products"),
            "import_customers": count("SELECT count(*) FROM live_import_customers"),
            "fixture_calls": count("SELECT count(*) FROM live_calls WHERE import_customer_id IS NOT NULL"),
            "fixture_turns": count("SELECT count(*) FROM live_turns WHERE model_provider='btc_fixture'"),
            "memory_customers": count("SELECT count(*) FROM memory.customers WHERE namespace_id=%s",
                                      LIVE_NAMESPACE.namespace_id),
            "memory_episodes": count("SELECT count(*) FROM memory.episodes WHERE namespace_id=%s",
                                     LIVE_NAMESPACE.namespace_id),
            "working_states": count("SELECT count(*) FROM memory.working_states WHERE namespace_id=%s",
                                    LIVE_NAMESPACE.namespace_id),
        }, ensure_ascii=False))


if __name__ == "__main__":
    main()
