"""Safe R0 source inventory and reference-data issue reproduction, outside runtime."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.rag.config import digest, load_config  # noqa: E402
from src.rag.preflight import cache_root  # noqa: E402


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def hashes(paths) -> dict:
    return {p.relative_to(ROOT).as_posix(): file_sha256(p) for p in sorted(paths) if p.is_file()}


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def reference_issues() -> dict:
    # Separate module state per invocation; only pricing (no order creation) is called.
    from src.contracts.btc import BTCMockTools

    mock = BTCMockTools().module
    skus = ["SKU-AP-PRO", "SKU-AP-X"]
    quotes = [
        mock.pricing_get_quote(
            sku, on=mock.REF, basket_skus=[other for other in skus if other != sku]
        )
        for sku in skus
    ]
    # Allowlist the public part of the reference result. Never export internal floor.
    public_keys = {
        "sku",
        "list_price_vnd",
        "final_price_vnd",
        "applied_promos",
        "not_applied_exclusive",
        "ineligible_promos",
    }
    safe_quotes = [{k: v for k, v in quote.items() if k in public_keys} for quote in quotes]
    tree = ast.parse((ROOT / "eval/mock_tools.py").read_text("utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "order_create")
    cod = next(
        n for n in ast.walk(fn) if isinstance(n, ast.If) and "10000000" in ast.unparse(n.test)
    )
    return {
        "reference_date": mock.REF,
        "Q57": {
            "status": "open",
            "owner": "Minh Anh + Phung; BTC clarification",
            "on": mock.REF,
            "basket": skus,
            "quotes_public_projection": safe_quotes,
            "actual_sum_vnd": sum(q["final_price_vnd"] for q in quotes),
            "reference_expected_vnd": 10435000,
            "finding": "Per-SKU quote applies AIR-OCT to PRO and AIR-2ND-50 to X; "
            "basket-wide promotion exclusivity remains unconfirmed",
        },
        "Q43": {
            "status": "open",
            "owner": "Minh Anh + Phung; BTC clarification",
            "order_created_on": "2026-09-28",
            "call_date_from_question": "2026-10-09",
            "received_on": None,
            "finding": "Old policy version is selected by order date; "
            "return eligibility still needs receipt date and item conditions",
        },
        "COD_boundary": {
            "status": "open",
            "owner": "Minh Anh + Phung; BTC clarification",
            "evidence_kind": "static reference-code inspection; no order created",
            "mock_rejection_condition": ast.unparse(cod.test),
            "finding": "At exactly 10000000 the > limit check does not reject; "
            "shipping policy says below 10000000, COD workflow says above is excluded",
        },
    }


def snapshot() -> dict:
    cfg = load_config()
    corpus = hashes((ROOT / "policy").glob("*.md"))
    contracts = hashes([*(ROOT / "src/contracts").glob("*.py"), *(ROOT / "schemas").glob("*.json")])
    code = hashes(
        [
            *(ROOT / "src/rag").glob("*.py"),
            *(ROOT / "scripts").glob("rag_*.py"),
            *(ROOT / "tests/rag").glob("*.py"),
            ROOT / "config/rag.toml",
            ROOT / "pyproject.toml",
            ROOT / "uv.lock",
            ROOT / "requirements/rag-win-py312.lock",
            ROOT / "docs/rag/validation_manifest.json",
            ROOT / "docs/rag/acceptance.toml",
        ]
    )
    model_path = (
        cache_root(cfg)
        / "models--intfloat--multilingual-e5-small"
        / "snapshots"
        / cfg.embedding.revision
    )
    model_files = {p.name: file_sha256(p) for p in sorted(model_path.glob("*")) if p.is_file()}
    # Inventory only, not the metadata parser/chunker planned for R1.
    parent_ids = [
        item
        for path in (ROOT / "policy").glob("*.md")
        for item in re.findall(
            r"^##\s+\[([A-Z]+(?:-[A-Z]+)*-[0-9]{2})\]", path.read_text("utf-8"), re.MULTILINE
        )
    ]
    qa = json.loads((ROOT / "rag/qa_labeled.json").read_text("utf-8"))["questions"]
    unknown = sorted({cid for q in qa for cid in q["relevant_chunk_ids"]} - set(parent_ids))
    return {
        "stage": "R0",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "branch": git("branch", "--show-current"),
        "head_commit": git("rev-parse", "HEAD"),
        "base_commit": "8fe93f6b3c785fcd776034e68fbbbb0ca716d061",
        "config_hash": cfg.config_hash,
        "embedding_space_id": cfg.embedding.space_id,
        "model_files_sha256": model_files,
        "corpus_files": corpus,
        "corpus_files_manifest_hash": digest(corpus),
        "corpus_version": "not_built_R1_not_started",
        "inventory": {
            "markdown_files": len(corpus),
            "parent_headings": len(parent_ids),
            "unique_parent_ids": len(set(parent_ids)),
            "qa_count": len(qa),
            "qa_strata": dict(Counter(q["type"] for q in qa)),
            "qa_with_retrieval_labels": sum(bool(q["relevant_chunk_ids"]) for q in qa),
            "unknown_relevant_ids": unknown,
        },
        "contract_files": contracts,
        "contracts_manifest_hash": digest(contracts),
        "r0_files": code,
        "r0_files_manifest_hash": digest(code),
        "migration_files": hashes((ROOT / "migrations").glob("*.sql")),
        "source_btc_diff_from_head": git(
            "diff",
            "HEAD",
            "--stat",
            "--",
            "policy",
            "rag",
            "catalog",
            "data/btc",
            "eval/mock_tools.py",
        ),
        "issues": reference_issues(),
        "quality_evaluation": "not_run; no retrieval, generation or agent implementation in R0",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="explicitly write a safe baseline artifact")
    args = parser.parse_args()
    result = snapshot()
    content = json.dumps(result, indent=2, ensure_ascii=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
        print(f"R0 snapshot saved: {args.output}")
    else:
        print(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
