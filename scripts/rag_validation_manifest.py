"""Evaluator-only split; no answer/relevant IDs are copied into the manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "rag/qa_labeled.json"
MANIFEST = ROOT / "docs/rag/validation_manifest.json"
SEED = 20261103
VALIDATION_COUNTS = {
    "single": 8,
    "multi_hop": 4,
    "version_conflict": 2,
    "unanswerable": 3,
    "restricted": 2,
    "numeric": 1,
}


def build_manifest(source: Path = SOURCE) -> dict:
    raw = source.read_bytes()
    questions = json.loads(raw)["questions"]
    ids = [q["qid"] for q in questions]
    if len(ids) != 60 or len(set(ids)) != 60 or set(ids) != {f"Q{i:02}" for i in range(1, 61)}:
        raise ValueError("QA_COVERAGE_CHANGED_REVIEW_SPLIT")
    counts = Counter(q["type"] for q in questions)
    expected = dict(
        single=25, multi_hop=12, version_conflict=6, unanswerable=8, restricted=5, numeric=4
    )
    if counts != expected:
        raise ValueError("QA_STRATA_CHANGED_REVIEW_SPLIT")
    strata, dev, validation = {}, [], []
    for group, count in VALIDATION_COUNTS.items():
        candidates = sorted(
            (q["qid"] for q in questions if q["type"] == group),
            key=lambda qid: hashlib.sha256(f"{SEED}:{group}:{qid}".encode()).hexdigest(),
        )
        valid = sorted(candidates[:count])
        development = sorted(candidates[count:])
        strata[group] = {"development": development, "validation": valid}
        dev.extend(development)
        validation.extend(valid)
    return {
        "schema_version": "rag-validation/1.0",
        "seed": SEED,
        "algorithm": "sha256(seed:type:qid) ascending; validation first quota per stratum",
        "allocation": "largest remainder of group_size/3; fixed quotas reviewed at R0",
        "source": "rag/qa_labeled.json",
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "public_labeled_qa": True,
        "independent_hidden_test": False,
        "development": sorted(dev),
        "validation": sorted(validation),
        "strata": strata,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write frozen evaluator-only manifest")
    args = parser.parse_args()
    manifest = build_manifest()
    if args.write:
        MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    elif not MANIFEST.exists() or json.loads(MANIFEST.read_text("utf-8")) != manifest:
        print("manifest mismatch: review source drift; do not silently reshuffle validation")
        return 1
    print("manifest verified: development=40 validation=20, six strata, public labeled QA")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
